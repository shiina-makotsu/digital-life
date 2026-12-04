"""为有来源的对话记忆与行为偏好保存主体、状态及授权边界。"""

from alembic import op

revision = "0011_memory_learning"
down_revision = "0010_connection_settings"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        ALTER TABLE memory_sources ADD COLUMN learning_status text
          CHECK (learning_status IN ('learned','candidate','ignored'));
        ALTER TABLE memory_sources ADD COLUMN learning_note text;
        ALTER TABLE memory_sources ADD COLUMN learning_anchor jsonb;
        ALTER TABLE memory_records ADD COLUMN person_id text;
        ALTER TABLE memory_records ADD COLUMN category text
          CHECK (category IN ('project','preference','behavior'));
        ALTER TABLE memory_records ADD COLUMN memory_value text;
        ALTER TABLE memory_records ADD COLUMN plan_state text NOT NULL DEFAULT 'active'
          CHECK (plan_state IN ('active','paused','cancelled'));
        ALTER TABLE memory_records ADD COLUMN resume_at timestamptz;
        ALTER TABLE memory_records ADD COLUMN effective_until timestamptz;
        ALTER TABLE memory_records ADD COLUMN evidence_at timestamptz;
        ALTER TABLE memory_records ADD COLUMN discarded boolean NOT NULL DEFAULT false;
        CREATE INDEX ix_memory_learned_lookup
          ON memory_records (character_id,channel_id,conversation_id,person_id,category,fact_key,revision DESC)
          WHERE category IS NOT NULL;
        CREATE INDEX ix_memory_dialogue_recent
          ON events (character_id,recorded_at,sequence) WHERE type='message.received';
        CREATE INDEX ix_memory_behavior_expiry
          ON memory_records (character_id,effective_until)
          WHERE category='behavior' AND valid_until IS NULL AND deleted_at IS NULL;
        CREATE TABLE memory_behavior_sources (
            character_id text NOT NULL REFERENCES characters(character_id),
            channel_id text NOT NULL,
            conversation_id text NOT NULL,
            person_id text NOT NULL,
            source_id text NOT NULL,
            enabled boolean NOT NULL,
            start_sequence bigint NOT NULL CHECK (start_sequence >= 0),
            PRIMARY KEY (character_id,channel_id,conversation_id,person_id,source_id),
            FOREIGN KEY (character_id,source_id) REFERENCES actor_grants(character_id,subject_id)
        );
        CREATE TABLE memory_behavior_observations (
            event_id text PRIMARY KEY REFERENCES events(event_id),
            character_id text NOT NULL,
            channel_id text NOT NULL,
            conversation_id text NOT NULL,
            person_id text NOT NULL,
            source_id text NOT NULL,
            action_id text NOT NULL,
            dimension text NOT NULL,
            choice text NOT NULL,
            occurred_at timestamptz NOT NULL,
            local_day date NOT NULL,
            UNIQUE (character_id,source_id,action_id),
            FOREIGN KEY (character_id,channel_id,conversation_id,person_id,source_id)
              REFERENCES memory_behavior_sources
        );
        CREATE INDEX ix_memory_behavior_cohort ON memory_behavior_observations
          (character_id,channel_id,conversation_id,person_id,dimension,occurred_at DESC)
    """)


def downgrade() -> None:
    op.execute("""
        DO $$
        BEGIN
          IF EXISTS (SELECT 1 FROM memory_records WHERE category IS NOT NULL)
            OR EXISTS (SELECT 1 FROM memory_behavior_sources) THEN
            RAISE EXCEPTION 'Memory learning records exist; restore an isolated backup for downgrade';
          END IF;
        END $$;
        DROP TABLE memory_behavior_observations, memory_behavior_sources;
        DROP INDEX ix_memory_learned_lookup;
        DROP INDEX ix_memory_dialogue_recent, ix_memory_behavior_expiry;
        ALTER TABLE memory_sources DROP COLUMN learning_status, DROP COLUMN learning_note, DROP COLUMN learning_anchor;
        ALTER TABLE memory_records DROP COLUMN person_id, DROP COLUMN category, DROP COLUMN memory_value,
          DROP COLUMN plan_state, DROP COLUMN resume_at, DROP COLUMN effective_until,
          DROP COLUMN evidence_at, DROP COLUMN discarded
    """)
