"""Store activity contents and the character's local forecast."""

from alembic import op

revision = "0022_room_details"
down_revision = "0021_channel_evidence"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("ALTER TABLE room_activities ADD COLUMN content jsonb")
    op.execute("""
        CREATE INDEX ix_room_activities_recent ON room_activities
            (character_id, started_at DESC, activity_id DESC)
    """)
    op.execute("""
        CREATE INDEX ix_room_operation_activity ON events
            (character_id, (data->>'activity_id'), sequence)
            WHERE type = 'room.operation_recorded' AND channel_id IS NULL
    """)
    op.execute("""
        CREATE TABLE room_weather (
            character_id text PRIMARY KEY REFERENCES characters(character_id) ON DELETE CASCADE,
            mode text NOT NULL CHECK (mode IN ('device', 'address')),
            location jsonb,
            forecast jsonb,
            updated_at timestamptz,
            next_refresh_at timestamptz
        )
    """)


def downgrade() -> None:
    op.execute("DROP TABLE room_weather")
    op.execute("DROP INDEX ix_room_operation_activity")
    op.execute("DROP INDEX ix_room_activities_recent")
    op.execute("ALTER TABLE room_activities DROP COLUMN content")
