"""Persist goals, persona revisions, and unfinished room activity timing."""

from alembic import op

revision = "0023_life_motivation"
down_revision = "0022_room_details"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("ALTER TABLE social_agenda ADD COLUMN persona_revision bigint")
    op.execute("""
        CREATE TABLE life_motivation (
            character_id text PRIMARY KEY REFERENCES characters(character_id) ON DELETE CASCADE,
            state jsonb NOT NULL CHECK (jsonb_typeof(state) = 'object')
        )
    """)
    op.execute("""
        ALTER TABLE room_activities
            ADD COLUMN goal_id text,
            ADD COLUMN paused_at timestamptz,
            ADD COLUMN remaining_seconds double precision
                CHECK (remaining_seconds >= 0)
    """)


def downgrade() -> None:
    op.execute("""
        ALTER TABLE room_activities DROP COLUMN remaining_seconds,
            DROP COLUMN paused_at, DROP COLUMN goal_id
    """)
    op.execute("DROP TABLE life_motivation")
    op.execute("ALTER TABLE social_agenda DROP COLUMN persona_revision")
