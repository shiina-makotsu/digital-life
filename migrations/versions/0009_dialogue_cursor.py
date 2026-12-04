"""持久化认知已处理的会话事件位置。"""

from alembic import op

revision = "0009_dialogue_cursor"
down_revision = "0008_presentation"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        ALTER TABLE cognition_state ADD COLUMN last_dialogue_sequence bigint NOT NULL DEFAULT 0
        CHECK (last_dialogue_sequence >= 0)
    """)


def downgrade() -> None:
    op.drop_column("cognition_state", "last_dialogue_sequence")
