"""持久化已授权的项目文档、待执行检查和实际结果。"""

from alembic import op

revision = "0020_project_review"
down_revision = "0019_room_decisions"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        CREATE TABLE project_documents (
            character_id text NOT NULL REFERENCES characters(character_id) ON DELETE CASCADE,
            project_key text NOT NULL,
            version integer NOT NULL CHECK(version > 0),
            title text NOT NULL,
            markdown text NOT NULL,
            revision integer NOT NULL,
            authorized boolean NOT NULL,
            PRIMARY KEY (character_id, project_key, version)
        )
    """)
    op.execute("""
        CREATE TABLE project_reviews (
            character_id text NOT NULL,
            event_id text NOT NULL,
            project_key text NOT NULL,
            version integer NOT NULL,
            document_revision integer NOT NULL,
            action text NOT NULL CHECK(action IN ('footnotes', 'outline')),
            memory_binding jsonb NOT NULL,
            reply_to text NOT NULL,
            due_at timestamptz NOT NULL,
            status text NOT NULL DEFAULT 'pending' CHECK(status IN ('pending', 'completed', 'cancelled')),
            decision_id text,
            result jsonb,
            PRIMARY KEY (character_id, event_id),
            FOREIGN KEY (character_id, project_key, version)
                REFERENCES project_documents(character_id, project_key, version),
            FOREIGN KEY (character_id, decision_id)
                REFERENCES cognition_decisions(character_id, decision_id)
        )
    """)
    op.execute("""
        CREATE INDEX ix_project_review_due ON project_reviews(character_id, due_at)
        WHERE status='pending'
    """)


def downgrade() -> None:
    op.execute("DROP TABLE project_reviews")
    op.execute("DROP TABLE project_documents")
