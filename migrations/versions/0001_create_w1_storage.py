"""Create the W1 role, event stream, actor grants, inbox and operation queue."""

from alembic import op

revision = "0001_w1"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        CREATE TABLE characters (
            character_id text PRIMARY KEY,
            state_revision bigint NOT NULL CHECK (state_revision >= 1),
            mode text NOT NULL,
            runtime_status text NOT NULL,
            world_anchor timestamptz NOT NULL,
            world_timezone text NOT NULL,
            sleep_since timestamptz NOT NULL,
            last_state_at timestamptz NOT NULL
        )
    """)
    op.execute("""
        CREATE TABLE character_streams (
            character_id text PRIMARY KEY REFERENCES characters (character_id),
            high_water bigint NOT NULL DEFAULT 0,
            retained_through bigint NOT NULL DEFAULT 0,
            CHECK (0 <= retained_through AND retained_through <= high_water)
        )
    """)
    op.execute("""
        CREATE TABLE actor_grants (
            character_id text REFERENCES characters (character_id),
            subject_id text,
            scope_revision bigint NOT NULL DEFAULT 1 CHECK (scope_revision >= 1),
            capabilities text[] NOT NULL,
            read_all boolean NOT NULL DEFAULT false,
            channel_id text,
            conversation_ids text[] NOT NULL,
            PRIMARY KEY (character_id, subject_id)
        )
    """)
    op.execute("""
        CREATE TABLE events (
            character_id text REFERENCES characters (character_id),
            sequence bigint CHECK (sequence > 0),
            event_id text UNIQUE NOT NULL,
            type text NOT NULL,
            source text NOT NULL,
            occurred_at timestamptz NOT NULL,
            recorded_at timestamptz NOT NULL,
            channel_id text,
            conversation_id text,
            data jsonb NOT NULL,
            CHECK ((channel_id IS NULL) = (conversation_id IS NULL)),
            PRIMARY KEY (character_id, sequence)
        )
    """)
    op.execute("""
        CREATE TABLE inbox (
            character_id text REFERENCES characters (character_id),
            channel_id text,
            source_event_id text,
            event_id text UNIQUE NOT NULL REFERENCES events (event_id),
            payload jsonb NOT NULL,
            PRIMARY KEY (character_id, channel_id, source_event_id)
        )
    """)
    op.execute("""
        CREATE TABLE commands (
            character_id text REFERENCES characters (character_id),
            submitter_id text,
            idempotency_key text,
            operation_id text UNIQUE NOT NULL,
            payload jsonb NOT NULL,
            queued_at timestamptz NOT NULL,
            status text NOT NULL DEFAULT 'queued' CHECK (status = 'queued'),
            PRIMARY KEY (character_id, submitter_id, idempotency_key)
        )
    """)


def downgrade() -> None:
    for table in ("commands", "inbox", "events", "actor_grants", "character_streams", "characters"):
        op.drop_table(table)
