import json
import shutil
from pathlib import Path
from uuid import uuid4

import pytest
from psycopg import sql
from sqlalchemy import text

from digital_life.adapters.storage.presentation import set_connection
from digital_life.config import FIXTURE_CHARACTER
from digital_life.ops.backup import (
    BackupError,
    connection_url,
    create_backup,
    inspect_archive,
    manifest_path,
    restore_isolated,
)
from digital_life.ops.backup import database as open_database
from digital_life.plugins.presentation import PRESENTATION_PLUGINS


def test_w7_verified_restore_quarantines_delivery_and_old_worker(database, tmp_path):
    admin, source, _, settings = database
    if not all(shutil.which(tool) for tool in ("pg_dump", "pg_restore", "psql")):
        pytest.skip("PostgreSQL 16 backup tools unavailable")
    target = "dl_restore_" + uuid4().hex
    admin_url = admin.url.set(database=target).render_as_string(hide_password=False)
    target_url = connection_url(admin_url)
    archive = tmp_path / "verified.dump"
    with admin.connect().execution_options(isolation_level="AUTOCOMMIT") as connection:
        connection.connection.driver_connection.execute(
            sql.SQL("CREATE DATABASE {}").format(sql.Identifier(target))
        )
    with source.begin() as connection:
        for plugin in PRESENTATION_PLUGINS:
            set_connection(
                connection,
                FIXTURE_CHARACTER,
                plugin,
                enabled=True,
                if_revision=1,
                now=connection.execute(text("SELECT current_timestamp")).scalar_one(),
            )
        connection.execute(
            text("""
            UPDATE characters SET runtime_epoch = 9, runtime_owner = 'old-worker',
                runtime_status = 'running', runtime_lease_until = current_timestamp + interval '10 minutes'
            """)
        )
        connection.execute(
            text("""
            INSERT INTO deliveries (
                character_id, delivery_id, channel_id, conversation_id, idempotency_key, content,
                created_at, updated_at, expires_at
            )
            VALUES (:character, 'synthetic', 'sim-chat-account', 'sim-group', 'send-once',
                '{"text":"synthetic","media_refs":[]}'::jsonb,
                current_timestamp, current_timestamp, current_timestamp + interval '1 hour')
            """),
            {"character": FIXTURE_CHARACTER},
        )
        connection.execute(
            text("""
            INSERT INTO wake_alarms (character_id, alarm_id, wake_at, status)
            VALUES (:character, 'old-wake', current_timestamp + interval '1 hour', 'armed')
            """),
            {"character": FIXTURE_CHARACTER},
        )
    try:
        manifest = create_backup(settings.database_url, archive)
        assert manifest["row_counts"]["deliveries"] == 1
        assert manifest["row_counts"]["presentation_plugins"] == 3
        assert inspect_archive(archive) == manifest
        with pytest.raises(BackupError, match="new path"):
            create_backup(settings.database_url, archive)
        with pytest.raises(BackupError, match="confirm its exact name"):
            restore_isolated(settings.database_url, target, archive)
        sidecar = manifest_path(archive)
        verified = sidecar.read_bytes()
        mismatch = json.loads(verified)
        mismatch["row_counts"]["deliveries"] += 1
        sidecar.write_text(json.dumps(mismatch), encoding="utf-8")
        with pytest.raises(BackupError, match="psql failed"):
            restore_isolated(admin_url, target, archive)
        with open_database(target_url) as connection:
            assert (
                connection.execute(text("SELECT to_regclass('public.deliveries')")).scalar_one()
                is None
            )
        sidecar.write_bytes(verified)
        result = restore_isolated(admin_url, target, archive)
        assert result["isolated"]
        with open_database(target_url) as connection:
            state = connection.execute(
                text(
                    "SELECT runtime_status, runtime_epoch, runtime_owner, sleep_cause FROM characters"
                )
            ).one()
            assert tuple(state) == ("offline", 10, None, "manual")
            delivery = connection.execute(
                text("SELECT status, reconciliation_status, active_lease_id FROM deliveries")
            ).one()
            assert tuple(delivery) == ("unknown", "operator_review", None)
            assert not connection.execute(
                text("SELECT bool_or(enabled) FROM delivery_channels")
            ).scalar_one()
            assert connection.execute(
                text(
                    "SELECT bool_and(NOT enabled AND connection_revision = 3) FROM presentation_plugins"
                )
            ).scalar_one()
            assert (
                connection.execute(text("SELECT status FROM wake_alarms")).scalar_one()
                == "cancelled"
            )
            assert (
                connection.execute(text("SELECT type FROM events")).scalar_one()
                == "runtime.restored"
            )
        with pytest.raises(BackupError, match="must be empty"):
            restore_isolated(admin_url, target, archive)
        with source.connect() as connection:
            assert (
                connection.execute(text("SELECT status FROM deliveries")).scalar_one() == "queued"
            )
        Path(archive).write_bytes(Path(archive).read_bytes() + b"tampered")
        with pytest.raises(BackupError, match="checksum"):
            inspect_archive(archive)
    finally:
        with admin.connect().execution_options(isolation_level="AUTOCOMMIT") as connection:
            connection.connection.driver_connection.execute(
                sql.SQL("DROP DATABASE {} WITH (FORCE)").format(sql.Identifier(target))
            )
