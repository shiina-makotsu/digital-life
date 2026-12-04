"""按角色和立绘内容保存动作及帧序列。"""

from alembic import op

revision = "0018_portrait_actions"
down_revision = "0017_character_personas"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        CREATE TABLE character_portrait_actions (
            character_id text NOT NULL REFERENCES characters(character_id) ON DELETE CASCADE,
            portrait_key text NOT NULL,
            action_id text NOT NULL,
            name text NOT NULL,
            frames bytea[] NOT NULL CHECK (cardinality(frames) BETWEEN 1 AND 96),
            durations integer[] NOT NULL CHECK (cardinality(durations) = cardinality(frames)),
            preview bytea NOT NULL,
            hidden boolean NOT NULL DEFAULT false,
            revision integer NOT NULL CHECK (revision > 0),
            PRIMARY KEY(character_id, portrait_key, action_id)
        )
    """)


def downgrade() -> None:
    op.execute("DROP TABLE character_portrait_actions")
