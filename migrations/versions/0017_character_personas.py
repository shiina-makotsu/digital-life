"""为每个角色保存独立的结构化人设及立绘。"""

from alembic import op

revision = "0017_character_personas"
down_revision = "0016_scene_activities"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        CREATE TABLE character_persona_presets (
            character_id text NOT NULL REFERENCES characters(character_id) ON DELETE CASCADE,
            preset_id text NOT NULL,
            fields jsonb NOT NULL CHECK (jsonb_typeof(fields) = 'object'),
            portrait bytea,
            revision integer NOT NULL CHECK (revision >= 1),
            updated_at timestamptz NOT NULL,
            PRIMARY KEY(character_id, preset_id)
        )
    """)
    op.execute("""
        CREATE TABLE character_persona_portrait_variants (
            character_id text NOT NULL,
            preset_id text NOT NULL,
            portrait_id text NOT NULL,
            position integer NOT NULL CHECK (position > 0),
            portrait bytea,
            PRIMARY KEY(character_id, preset_id, portrait_id),
            UNIQUE(character_id, preset_id, position),
            FOREIGN KEY(character_id, preset_id)
                REFERENCES character_persona_presets(character_id, preset_id) ON DELETE CASCADE
        )
    """)
    op.execute("""
        CREATE TABLE character_personas (
            character_id text PRIMARY KEY REFERENCES characters(character_id) ON DELETE CASCADE,
            preset_id text NOT NULL,
            revision integer NOT NULL CHECK (revision >= 1),
            FOREIGN KEY(character_id, preset_id)
                REFERENCES character_persona_presets(character_id, preset_id) ON DELETE CASCADE
        )
    """)


def downgrade() -> None:
    op.execute("DROP TABLE character_personas")
    op.execute("DROP TABLE character_persona_portrait_variants")
    op.execute("DROP TABLE character_persona_presets")
