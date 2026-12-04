"""分开保存赛博身体状态和可替换的场景资源。"""

from alembic import op

revision = "0015_scene_packages"
down_revision = "0014_web_console"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        CREATE TABLE body_conditions (
            character_id text PRIMARY KEY REFERENCES characters(character_id) ON DELETE CASCADE,
            temperature_tenths integer NOT NULL CHECK (temperature_tenths BETWEEN 340 AND 420),
            unwell boolean NOT NULL
        );
        CREATE TABLE scene_preferences (
            character_id text PRIMARY KEY REFERENCES characters(character_id) ON DELETE CASCADE,
            selection text NOT NULL DEFAULT 'auto' CHECK (selection ~ '^[a-z0-9][a-z0-9-]{0,39}$'),
            revision integer NOT NULL DEFAULT 1 CHECK (revision > 0)
        );
        CREATE TABLE scene_imports (
            character_id text NOT NULL REFERENCES characters(character_id) ON DELETE CASCADE,
            scene_id text NOT NULL CHECK (scene_id ~ '^[a-z0-9][a-z0-9-]{0,39}$' AND scene_id NOT IN ('auto', 'selection')),
            name text NOT NULL,
            digest text NOT NULL CHECK (digest ~ '^[a-f0-9]{64}$'),
            width integer NOT NULL CHECK (width BETWEEN 1 AND 2560),
            height integer NOT NULL CHECK (height BETWEEN 1 AND 2560),
            image bytea NOT NULL CHECK (octet_length(image) BETWEEN 1 AND 8388608),
            anchors jsonb NOT NULL,
            sprite_scale integer NOT NULL CHECK (sprite_scale BETWEEN 10 AND 60),
            PRIMARY KEY (character_id, scene_id)
        );
        CREATE INDEX ix_scene_imports_digest ON scene_imports(character_id, digest);
    """)


def downgrade() -> None:
    op.execute("""
        DO $$
        BEGIN
            IF EXISTS (SELECT 1 FROM scene_preferences) OR EXISTS (SELECT 1 FROM scene_imports)
                OR EXISTS (SELECT 1 FROM body_conditions) THEN
                RAISE EXCEPTION 'Use an isolated backup to downgrade saved scenes or body conditions';
            END IF;
        END $$;
        DROP TABLE scene_imports, scene_preferences, body_conditions;
    """)
