"""让活动与选择它的认知决策使用同一个可查询身份。"""

from alembic import op

revision = "0019_room_decisions"
down_revision = "0018_portrait_actions"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        ALTER TABLE room_activities ADD COLUMN decision_id text,
        ADD CONSTRAINT room_activity_decision
        FOREIGN KEY (character_id, decision_id)
        REFERENCES cognition_decisions (character_id, decision_id)
    """)
    op.execute("ALTER TABLE cognition_state ADD COLUMN last_room_receipt bigint NOT NULL DEFAULT 0")
    op.execute("""
        CREATE INDEX ix_events_completed_room_action ON events(character_id, sequence)
        WHERE type='room.action_result' AND source='runtime' AND data->>'result'='completed'
    """)


def downgrade() -> None:
    op.execute("DROP INDEX ix_events_completed_room_action")
    op.execute("ALTER TABLE cognition_state DROP COLUMN last_room_receipt")
    op.execute("ALTER TABLE room_activities DROP COLUMN decision_id")
