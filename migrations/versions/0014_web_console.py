"""Store owner sessions and the portable settings of the built-in console plugins."""

from alembic import op

revision = "0014_web_console"
down_revision = "0013_presentation_installation"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        CREATE TABLE console_sessions (
            session_hash bytea PRIMARY KEY,
            character_id text NOT NULL REFERENCES characters(character_id) ON DELETE CASCADE,
            subject_id text NOT NULL,
            credential_hash bytea NOT NULL,
            expires_at timestamptz NOT NULL
        );
        CREATE INDEX ix_console_sessions_expiry ON console_sessions(expires_at);
        CREATE TABLE console_runtime_limits (
            character_id text PRIMARY KEY REFERENCES characters(character_id) ON DELETE CASCADE,
            max_calls_per_round integer NOT NULL CHECK(max_calls_per_round BETWEEN 1 AND 32),
            revision integer NOT NULL DEFAULT 1 CHECK(revision >= 1)
        );
        CREATE TABLE console_skills (
            character_id text NOT NULL REFERENCES characters(character_id) ON DELETE CASCADE,
            skill_id text NOT NULL,
            name text NOT NULL,
            description text NOT NULL,
            triggers text[] NOT NULL,
            instructions text NOT NULL,
            enabled boolean NOT NULL DEFAULT true,
            revision integer NOT NULL DEFAULT 1 CHECK(revision >= 1),
            PRIMARY KEY(character_id, skill_id)
        );
        CREATE TABLE console_channel_accounts (
            character_id text NOT NULL REFERENCES characters(character_id) ON DELETE CASCADE,
            platform text NOT NULL CHECK(platform IN ('telegram', 'onebot')),
            account_id text NOT NULL,
            display_name text NOT NULL,
            credential bytea NOT NULL,
            enabled boolean NOT NULL DEFAULT true,
            revision integer NOT NULL DEFAULT 1 CHECK(revision >= 1),
            PRIMARY KEY(character_id, platform)
        )
    """)


def downgrade() -> None:
    op.execute("""
        DO $$
        BEGIN
            IF EXISTS (SELECT 1 FROM console_runtime_limits)
               OR EXISTS (SELECT 1 FROM console_skills)
               OR EXISTS (SELECT 1 FROM console_channel_accounts) THEN
                RAISE EXCEPTION 'Console settings exist; restore an isolated backup to downgrade';
            END IF;
        END $$;
        DROP TABLE console_channel_accounts, console_skills, console_runtime_limits, console_sessions
    """)
