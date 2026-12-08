"""Keep a character's diary pages and the revisions they wrote."""

from alembic import op

revision = "0024_life_diary"
down_revision = "0023_life_motivation"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        CREATE TABLE life_diary_revisions (
            character_id text NOT NULL REFERENCES characters(character_id) ON DELETE CASCADE,
            entry_day date NOT NULL,
            revision integer NOT NULL CHECK (revision > 0),
            finalized boolean NOT NULL,
            recorded_at timestamptz NOT NULL,
            topics text[] NOT NULL,
            content jsonb NOT NULL CHECK (jsonb_typeof(content) = 'object'),
            PRIMARY KEY (character_id, entry_day, revision),
            UNIQUE (character_id, entry_day, finalized)
        )
    """)
    op.execute("CREATE INDEX ix_life_diary_topics ON life_diary_revisions USING gin (topics)")
    op.execute("""
        CREATE INDEX ix_life_diary_receipts ON events (character_id, occurred_at DESC, sequence DESC)
        WHERE type='room.action_result' AND source='runtime' AND channel_id IS NULL
            AND data->>'result'='completed'
    """)


def downgrade() -> None:
    op.execute("""
        DO $$
        BEGIN
            IF EXISTS (SELECT 1 FROM life_diary_revisions) THEN
                RAISE EXCEPTION 'The diary contains entries; use an isolated backup for rollback';
            END IF;
        END $$
    """)
    op.execute("DROP INDEX ix_life_diary_receipts")
    op.drop_table("life_diary_revisions")
