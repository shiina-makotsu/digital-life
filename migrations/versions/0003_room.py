"""Persist the room, local activity history, and exclusive resource claims."""

from alembic import op

revision = "0003_room"
down_revision = "0002_runtime"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        CREATE TABLE room_states (
            character_id text PRIMARY KEY REFERENCES characters (character_id),
            room_id text NOT NULL UNIQUE,
            inventory jsonb NOT NULL,
            body jsonb NOT NULL,
            project jsonb NOT NULL,
            objects jsonb NOT NULL,
            last_meter_at timestamptz NOT NULL
        )
    """)
    op.execute("""
        CREATE TABLE room_activities (
            character_id text NOT NULL REFERENCES room_states (character_id),
            activity_id text NOT NULL,
            action_key text NOT NULL,
            kind text NOT NULL,
            lane text NOT NULL CHECK (lane IN ('primary', 'background')),
            status text NOT NULL CHECK (status IN ('running', 'paused', 'completed')),
            started_at timestamptz NOT NULL,
            due_at timestamptz NOT NULL,
            completed_at timestamptz,
            result_summary text,
            CHECK ((status = 'completed') = (completed_at IS NOT NULL)),
            PRIMARY KEY (character_id, activity_id),
            UNIQUE (character_id, action_key)
        )
    """)
    op.execute("""
        CREATE UNIQUE INDEX uq_room_running_primary
            ON room_activities (character_id) WHERE lane = 'primary' AND status = 'running'
    """)
    op.execute("""
        CREATE TABLE room_resource_claims (
            character_id text NOT NULL,
            resource text NOT NULL,
            activity_id text NOT NULL,
            PRIMARY KEY (character_id, resource),
            FOREIGN KEY (character_id, activity_id)
                REFERENCES room_activities (character_id, activity_id)
        )
    """)


def downgrade() -> None:
    op.execute("""
        DO $$
        BEGIN
            IF EXISTS (SELECT 1 FROM room_states) THEN
                RAISE EXCEPTION 'W3 contains room data; use an isolated backup for rollback';
            END IF;
        END $$
    """)
    op.drop_table("room_resource_claims")
    op.drop_table("room_activities")
    op.drop_table("room_states")
