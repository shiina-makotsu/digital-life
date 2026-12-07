"""Consistent PostgreSQL backups and isolated, fenced restoration."""

import hashlib
import json
import os
import re
import shutil
import subprocess
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path
from tempfile import TemporaryDirectory

from sqlalchemy import create_engine, text
from sqlalchemy.engine import URL, Connection, make_url
from sqlalchemy.exc import ArgumentError
from sqlalchemy.pool import NullPool

from digital_life.adapters.storage.database import SCHEMA_REVISION

TABLES = (
    "characters",
    "character_streams",
    "actor_grants",
    "events",
    "inbox",
    "commands",
    "wake_alarms",
    "sleep_settlements",
    "room_states",
    "room_activities",
    "room_weather",
    "room_resource_claims",
    "memory_sources",
    "memory_records",
    "memory_evidence",
    "memory_behavior_sources",
    "memory_behavior_observations",
    "cognition_state",
    "cognition_decisions",
    "project_documents",
    "project_reviews",
    "delivery_channels",
    "deliveries",
    "social_agenda",
    "delivery_attempts",
    "delivery_receipts",
    "delivery_evidence",
    "delivery_reviews",
    "model_budget_requests",
    "observations",
    "presentation_plugins",
    "console_sessions",
    "console_runtime_limits",
    "console_skills",
    "console_channel_accounts",
    "body_conditions",
    "scene_preferences",
    "scene_imports",
    "scene_image_scans",
)
FORMAT_VERSION = 1
TLS_OPTIONS = {
    "sslmode": "PGSSLMODE",
    "sslrootcert": "PGSSLROOTCERT",
    "sslcert": "PGSSLCERT",
    "sslkey": "PGSSLKEY",
}
TARGET = re.compile(r"dl_restore_[a-z0-9][a-z0-9_]{0,39}\Z")
EMPTY_TARGET_SQL = """
    SELECT EXISTS (
        SELECT 1 FROM pg_namespace
        WHERE nspname NOT IN ('public', 'information_schema') AND nspname !~ '^pg_'
    ) OR EXISTS (
        SELECT 1 FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
        WHERE n.nspname = 'public'
    ) OR EXISTS (
        SELECT 1 FROM pg_proc p JOIN pg_namespace n ON n.oid = p.pronamespace
        WHERE n.nspname = 'public'
    ) OR EXISTS (
        SELECT 1 FROM pg_type t JOIN pg_namespace n ON n.oid = t.typnamespace
        WHERE n.nspname = 'public'
    ) OR EXISTS (
        SELECT 1 FROM pg_extension WHERE extname <> 'plpgsql'
    ) OR EXISTS (
        SELECT 1 FROM pg_stat_activity WHERE datname = current_database()
          AND backend_type = 'client backend' AND pid <> pg_backend_pid()
    )
"""


class BackupError(RuntimeError):
    """The archive, database or tooling cannot satisfy the recovery procedure."""


def connection_url(raw: str) -> URL:
    try:
        url = make_url(raw)
        if (
            url.drivername != "postgresql+psycopg"
            or not url.host
            or not url.database
            or not url.username
            or not set(url.query) <= TLS_OPTIONS.keys()
            or any(not isinstance(option, str) for option in url.query.values())
        ):
            raise BackupError("Use an explicit PostgreSQL host, user and database URL.")
        return url
    except ArgumentError:
        raise BackupError("Use a valid PostgreSQL database URL.") from None


def tool_environment(url: URL | None = None) -> dict[str, str]:
    # Do not inherit a service, options, role, host, or password from libpq.
    env = {key: value for key, value in os.environ.items() if not key.upper().startswith("PG")}
    if url is not None:
        env.update(
            PGHOST=url.host,
            PGPORT=str(url.port or 5432),
            PGDATABASE=url.database,
            PGUSER=url.username,
            PGCONNECT_TIMEOUT="5",
        )
        if url.password is not None:
            env["PGPASSWORD"] = url.password
        for option, value in url.query.items():
            env[TLS_OPTIONS[option]] = value
    return env


def run_tool(name: str, *args: str, url: URL | None = None) -> str:
    try:
        result = subprocess.run(
            [name, *args],
            env=tool_environment(url),
            check=True,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            encoding="utf-8",
            errors="replace",
        )
    except FileNotFoundError:
        raise BackupError(f"Install PostgreSQL 16 client tools and put {name} on PATH.") from None
    except subprocess.CalledProcessError as error:
        # COPY failures can include raw messages or other confidential table contents.
        raise BackupError(f"{name} failed (exit {error.returncode}).") from None
    return result.stdout


def check_client_version(name: str) -> None:
    if re.search(r"\(PostgreSQL\) 16(?:\.|\s|$)", run_tool(name, "--version")) is None:
        raise BackupError(f"{name} must be a PostgreSQL 16 client.")


@contextmanager
def database(url: URL, *, snapshot: bool = False):
    engine = create_engine(
        url,
        poolclass=NullPool,
        hide_parameters=True,
        connect_args={"connect_timeout": 5},
    )
    try:
        with engine.connect() as connection:
            if snapshot:
                connection = connection.execution_options(
                    isolation_level="REPEATABLE READ", postgresql_readonly=True
                )
            with connection.begin():
                version = int(connection.execute(text("SHOW server_version_num")).scalar_one())
                if not 160000 <= version < 170000:
                    raise BackupError("The database server must run PostgreSQL 16.")
                yield connection
    finally:
        engine.dispose()


def manifest_path(archive: Path) -> Path:
    return archive.with_name(archive.name + ".json")


def checksum(path: Path) -> str:
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def table_counts(connection: Connection) -> dict[str, int]:
    return {
        table: connection.execute(text(f"SELECT count(*) FROM public.{table}")).scalar_one()
        for table in TABLES
    }


def save_new(current: Path, target: Path) -> None:
    # Create the destination exclusively, including when the file system has no hard links.
    with current.open("rb") as source, open(target, "xb", opener=private_open) as output:
        shutil.copyfileobj(source, output)


def private_open(path: str, flags: int) -> int:
    return os.open(path, flags, 0o600)


def create_backup(database_dsn: str, archive: Path) -> dict:
    url = connection_url(database_dsn)
    archive = archive.resolve(strict=False)
    metadata = manifest_path(archive)
    if archive.exists() or metadata.exists():
        raise BackupError("Choose a new path for the archive and its manifest.")
    check_client_version("pg_dump")
    with TemporaryDirectory(prefix=".dl-backup-", dir=archive.parent) as folder:
        temporary = Path(folder) / "database.dump"
        with database(url, snapshot=True) as connection:
            heads = (
                connection.execute(text("SELECT version_num FROM public.alembic_version"))
                .scalars()
                .all()
            )
            if heads != [SCHEMA_REVISION]:
                raise BackupError("The source must be at the running application schema head.")
            source_database = connection.execute(text("SELECT current_database()")).scalar_one()
            snapshot = connection.execute(text("SELECT pg_export_snapshot()")).scalar_one()
            counts = table_counts(connection)
            run_tool(
                "pg_dump",
                "--no-password",
                "--format=custom",
                "--schema=public",
                "--strict-names",
                "--snapshot",
                snapshot,
                "--file",
                str(temporary),
                url=url,
            )
        manifest = {
            "format_version": FORMAT_VERSION,
            "schema_revision": SCHEMA_REVISION,
            "created_at": datetime.now(UTC).isoformat(),
            "source_database": source_database,
            "sha256": checksum(temporary),
            "bytes": temporary.stat().st_size,
            "row_counts": counts,
        }
        temporary_metadata = Path(folder) / "manifest.json"
        temporary_metadata.write_text(
            json.dumps(manifest, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
        )
        save_new(temporary, archive)
        save_new(temporary_metadata, metadata)
    return manifest


def load_manifest(archive: Path) -> dict:
    try:
        manifest = json.loads(manifest_path(archive).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        raise BackupError("The archive manifest is unavailable or invalid.") from None
    if not isinstance(manifest, dict):
        raise BackupError("The archive manifest must be an object.")
    counts = manifest.get("row_counts")
    source = manifest.get("source_database")
    if (
        manifest.get("format_version") != FORMAT_VERSION
        or manifest.get("schema_revision") != SCHEMA_REVISION
        or not isinstance(source, str)
        or not source
        or not isinstance(counts, dict)
        or counts.keys() != set(TABLES)
        or any(type(count) is not int or count < 0 for count in counts.values())
    ):
        raise BackupError("The archive manifest does not match this application version.")
    return manifest


def verify_archive(archive: Path, manifest: dict) -> str:
    if archive.stat().st_size != manifest.get("bytes") or checksum(archive) != manifest.get(
        "sha256"
    ):
        raise BackupError("The archive does not match the manifest checksum or size.")
    check_client_version("pg_restore")
    return run_tool("pg_restore", "--list", str(archive))


def inspect_archive(archive: Path) -> dict:
    archive = archive.resolve()
    manifest = load_manifest(archive)
    verify_archive(archive, manifest)
    return manifest


def _target_guard() -> str:
    return f"""
SELECT pg_advisory_xact_lock(460748292, 7);
SELECT set_config('digital_life.restore_target', :'restore_target', true);
DO $$
BEGIN
    IF current_database() <> current_setting('digital_life.restore_target') THEN
        RAISE EXCEPTION 'unexpected database';
    END IF;
    IF ({EMPTY_TARGET_SQL}) THEN
        RAISE EXCEPTION 'target is not isolated and empty';
    END IF;
END $$;
"""


def _verify_restored_counts(expected: dict[str, int]) -> str:
    conditions = "\n".join(
        f"    IF (SELECT count(*) FROM public.{table}) <> {expected[table]} THEN\n"
        f"        RAISE EXCEPTION 'backup count mismatch for {table}';\n"
        "    END IF;"
        for table in TABLES
    )
    return f"""
DO $$
BEGIN
    IF ARRAY (SELECT version_num::text FROM public.alembic_version) <> ARRAY ['{SCHEMA_REVISION}']
    THEN
        RAISE EXCEPTION 'unexpected restored migration';
    END IF;
{conditions}
END $$;
"""


def restore_isolated(database_dsn: str, target: str, archive: Path) -> dict:
    url = connection_url(database_dsn)
    archive = archive.resolve()
    manifest = load_manifest(archive)
    if (
        not TARGET.fullmatch(target)
        or url.database != target
        or target == manifest["source_database"]
    ):
        raise BackupError("Use a new dl_restore_* database and confirm its exact name.")
    check_client_version("psql")
    with database(url) as connection:
        if connection.execute(text(EMPTY_TARGET_SQL)).scalar_one():
            raise BackupError("The restore target must be empty and have no other client sessions.")
    with TemporaryDirectory(prefix="dl-restore-") as folder:
        stage = Path(folder)
        snapshot, sql, entries, guard, fence = (
            stage / name
            for name in ("archive.dump", "archive.sql", "archive.list", "guard.sql", "fence.sql")
        )
        # Work against an isolated copy after digest verification, even if the input is mounted.
        shutil.copyfile(archive, snapshot)
        catalog = verify_archive(snapshot, manifest)
        # A new database already owns its default public schema.
        entries.write_text(
            "".join(
                line
                for line in catalog.splitlines(keepends=True)
                if re.match(r"^\d+; \d+ \d+ SCHEMA - public ", line) is None
            ),
            encoding="utf-8",
        )
        run_tool(
            "pg_restore",
            "--no-owner",
            "--no-privileges",
            "--use-list",
            str(entries),
            "--file",
            str(sql),
            str(snapshot),
        )
        guard.write_text(_target_guard(), encoding="utf-8")
        fence_sql = Path(__file__).with_name("restore_fence.sql").read_text(encoding="utf-8")
        fence.write_text(
            _verify_restored_counts(manifest["row_counts"]) + fence_sql, encoding="utf-8"
        )
        run_tool(
            "psql",
            "--no-psqlrc",
            "--no-password",
            "--quiet",
            "--single-transaction",
            "--set",
            "ON_ERROR_STOP=1",
            "--set",
            f"restore_target={target}",
            "--file",
            str(guard),
            "--file",
            str(sql),
            "--file",
            str(fence),
            url=url,
        )
    return {"target_database": target, "schema_revision": SCHEMA_REVISION, "isolated": True}
