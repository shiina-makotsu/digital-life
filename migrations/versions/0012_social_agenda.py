"""保存主动发言的理由、时间和同一条递送记录。"""

from alembic import op

revision = "0012_social_agenda"
down_revision = "0011_memory_learning"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        CREATE TABLE social_agenda (
            character_id text NOT NULL REFERENCES characters(character_id),
            agenda_id text NOT NULL,
            topic_key text NOT NULL,
            channel_id text NOT NULL,
            conversation_id text NOT NULL,
            kind text NOT NULL CHECK (kind IN ('agreement','activity','relationship')),
            evidence_event_id text REFERENCES events(event_id),
            contact_event_id text NOT NULL REFERENCES events(event_id),
            memory_record_id text REFERENCES memory_records(record_id),
            memory_revision bigint,
            status text NOT NULL CHECK (status IN ('waiting','deferred','queued','cancelled','expired')),
            reason text NOT NULL,
            revision bigint NOT NULL DEFAULT 1,
            ready_at timestamptz NOT NULL,
            expires_at timestamptz NOT NULL,
            created_at timestamptz NOT NULL,
            changed_at timestamptz NOT NULL,
            delivery_id text,
            selected_sequence bigint,
            permission_revision bigint NOT NULL CHECK (permission_revision > 0),
            PRIMARY KEY (character_id, agenda_id),
            UNIQUE (character_id, topic_key),
            UNIQUE (character_id, delivery_id),
            FOREIGN KEY (character_id, delivery_id) REFERENCES deliveries(character_id, delivery_id),
            CHECK (ready_at < expires_at),
            CHECK ((kind='activity') = (evidence_event_id IS NOT NULL)),
            CHECK ((kind='agreement') = (memory_record_id IS NOT NULL)),
            CHECK ((memory_record_id IS NULL) = (memory_revision IS NULL)),
            CHECK ((status='queued') = (delivery_id IS NOT NULL)),
            CHECK ((delivery_id IS NULL) = (selected_sequence IS NULL))
        );
        CREATE INDEX ix_social_agenda_due ON social_agenda(character_id,ready_at)
          WHERE status IN ('waiting','deferred')
    """)


def downgrade() -> None:
    op.execute("""
        DO $$
        BEGIN
          IF EXISTS (SELECT 1 FROM social_agenda) THEN
            RAISE EXCEPTION 'Social agenda has records; restore an isolated backup for downgrade';
          END IF;
        END $$;
        DROP TABLE social_agenda
    """)
