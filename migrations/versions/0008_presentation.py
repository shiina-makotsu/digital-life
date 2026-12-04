"""Persist independent connection switches for bundled presentation plugins."""

from alembic import op

revision = "0008_presentation"
down_revision = "0007_observations"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        CREATE TABLE presentation_plugins (
            character_id text REFERENCES characters (character_id),
            plugin_id text,
            enabled boolean NOT NULL DEFAULT false,
            connection_revision bigint NOT NULL DEFAULT 1 CHECK (connection_revision >= 1),
            changed_at timestamptz,
            PRIMARY KEY (character_id, plugin_id)
        )
    """)
    op.execute("""
        CREATE INDEX ix_events_life_timeline ON events (character_id, sequence)
        WHERE channel_id IS NULL AND type IN ('activity.changed', 'room.background_changed',
            'sleep.changed', 'runtime.status_changed', 'runtime.restored')
    """)


def downgrade() -> None:
    op.execute("""
        DO $$
        BEGIN
            IF EXISTS (SELECT 1 FROM presentation_plugins WHERE connection_revision > 1) THEN
                RAISE EXCEPTION 'Presentation settings exist; use an isolated backup for rollback';
            END IF;
        END $$
    """)
    op.drop_index("ix_events_life_timeline", table_name="events")
    op.drop_table("presentation_plugins")
