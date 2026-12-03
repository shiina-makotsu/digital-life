"""Persist scoped memory, source versions and local cognition state."""

from alembic import op

revision = "0004_cognition"
down_revision = "0003_room"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        ALTER TABLE inbox ADD COLUMN payload_fingerprint text NULL
    """)
    op.execute("""
        UPDATE inbox SET payload_fingerprint =
            encode(sha256(convert_to(payload::text, 'UTF8')), 'hex')
    """)
    op.execute("ALTER TABLE inbox ALTER COLUMN payload_fingerprint SET NOT NULL")
    op.execute("""
        CREATE FUNCTION fingerprint_inbox_payload() RETURNS trigger
        LANGUAGE plpgsql AS $$
        BEGIN
            NEW.payload_fingerprint :=
                encode(sha256(convert_to(NEW.payload::text, 'UTF8')), 'hex');
            RETURN NEW;
        END;
        $$
    """)
    op.execute("""
        CREATE TRIGGER fingerprint_inbox_insert BEFORE INSERT ON inbox
        FOR EACH ROW EXECUTE FUNCTION fingerprint_inbox_payload()
    """)
    op.execute("""
        CREATE TABLE memory_sources (
            event_id text PRIMARY KEY REFERENCES events (event_id),
            character_id text NOT NULL REFERENCES characters (character_id),
            source_revision bigint NOT NULL DEFAULT 1 CHECK (source_revision > 0),
            raw_expires_at timestamptz,
            raw_pruned_at timestamptz,
            deleted_at timestamptz
        )
    """)
    op.execute("""
        CREATE INDEX ix_memory_sources_expiry
        ON memory_sources (character_id, raw_expires_at)
        WHERE raw_pruned_at IS NULL AND deleted_at IS NULL
    """)
    op.execute("""
        CREATE TABLE memory_records (
            record_id text PRIMARY KEY,
            character_id text NOT NULL REFERENCES characters (character_id),
            channel_id text NOT NULL,
            conversation_id text NOT NULL,
            project_id text,
            project_label text,
            project_version bigint CHECK (project_version > 0),
            kind text NOT NULL CHECK (kind IN ('episode', 'fact', 'trigger')),
            evidence_kind text NOT NULL CHECK (evidence_kind IN ('observed', 'confirmed', 'hypothesis')),
            fact_key text,
            summary text,
            next_step text,
            revision bigint NOT NULL CHECK (revision > 0),
            valid_from timestamptz NOT NULL,
            valid_until timestamptz,
            deleted_at timestamptz,
            supersedes_id text REFERENCES memory_records (record_id),
            summarizer_version text NOT NULL,
            fingerprint text NOT NULL,
            CHECK ((project_id IS NULL) = (project_version IS NULL)),
            CHECK (valid_until IS NULL OR valid_until >= valid_from),
            CHECK (deleted_at IS NOT NULL OR summary IS NOT NULL),
            UNIQUE (character_id, fingerprint)
        )
    """)
    op.execute("""
        CREATE INDEX ix_memory_records_scope
        ON memory_records (character_id, channel_id, conversation_id, project_id, project_version, valid_from DESC)
        WHERE deleted_at IS NULL
    """)
    op.execute("""
        CREATE UNIQUE INDEX uq_memory_current_fact
        ON memory_records (character_id, channel_id, conversation_id, project_id, project_version, fact_key)
        WHERE kind = 'fact' AND valid_until IS NULL AND deleted_at IS NULL
    """)
    op.execute("""
        CREATE TABLE memory_evidence (
            record_id text NOT NULL REFERENCES memory_records (record_id),
            event_id text NOT NULL REFERENCES memory_sources (event_id),
            source_revision bigint NOT NULL CHECK (source_revision > 0),
            PRIMARY KEY (record_id, event_id)
        )
    """)
    op.execute("CREATE INDEX ix_memory_evidence_source ON memory_evidence (event_id)")
    op.execute("""
        CREATE TABLE cognition_state (
            character_id text PRIMARY KEY REFERENCES characters (character_id),
            state jsonb NOT NULL,
            updated_at timestamptz NOT NULL,
            last_activity_marker text
        )
    """)
    op.execute("""
        CREATE TABLE cognition_decisions (
            character_id text NOT NULL REFERENCES characters (character_id),
            decision_id text NOT NULL,
            kind text NOT NULL,
            reason text NOT NULL,
            policy_version text NOT NULL,
            input jsonb NOT NULL,
            decided_at timestamptz NOT NULL,
            PRIMARY KEY (character_id, decision_id)
        )
    """)


def downgrade() -> None:
    op.execute("""
        DO $$
        BEGIN
            IF EXISTS (SELECT 1 FROM memory_sources)
                OR EXISTS (SELECT 1 FROM cognition_state)
                OR EXISTS (SELECT 1 FROM cognition_decisions) THEN
                RAISE EXCEPTION 'W4 has stored memories or cognition; restore an isolated backup for rollback';
            END IF;
        END
        $$
    """)
    op.drop_table("cognition_decisions")
    op.drop_table("cognition_state")
    op.drop_table("memory_evidence")
    op.drop_table("memory_records")
    op.drop_table("memory_sources")
    op.execute("DROP TRIGGER fingerprint_inbox_insert ON inbox")
    op.execute("DROP FUNCTION fingerprint_inbox_payload()")
    op.execute("ALTER TABLE inbox DROP COLUMN payload_fingerprint")
