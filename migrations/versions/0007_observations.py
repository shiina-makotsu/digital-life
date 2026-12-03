"""Persist structured observations with stable source identifiers."""

from alembic import op

revision = "0007_observations"
down_revision = "0006_budget"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        "ALTER TABLE inbox ADD COLUMN platform_message_key text, ADD COLUMN update_kind text"
    )
    op.execute("""
        UPDATE inbox SET platform_message_key = encode(
            sha256(convert_to(payload->>'platform_message_id', 'UTF8')), 'hex'
        ), update_kind = payload->>'kind'
        WHERE payload ? 'platform_message_id'
    """)
    op.execute("""
        CREATE INDEX ix_inbox_platform_update ON inbox (character_id, channel_id, platform_message_key)
    """)
    op.execute("""
        CREATE TABLE observations (
            character_id text REFERENCES characters (character_id),
            source_id text,
            source_event_id text,
            observation_revision bigint NOT NULL CHECK (observation_revision >= 1),
            event_id text UNIQUE NOT NULL REFERENCES events (event_id),
            payload jsonb NOT NULL,
            PRIMARY KEY (character_id, source_id, source_event_id),
            UNIQUE (character_id, source_id, observation_revision)
        )
    """)


def downgrade() -> None:
    op.execute("""
        DO $$
        BEGIN
            IF EXISTS (SELECT 1 FROM observations) THEN
                RAISE EXCEPTION 'Observations exist; restore an isolated backup for rollback';
            END IF;
        END $$
    """)
    op.drop_table("observations")
    op.execute("DROP INDEX ix_inbox_platform_update")
    op.execute("ALTER TABLE inbox DROP COLUMN update_kind, DROP COLUMN platform_message_key")
