"""场景物品、识图缓存和活动发生地。"""

from alembic import op

revision = "0016_scene_activities"
down_revision = "0015_scene_packages"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        INSERT INTO presentation_plugins(character_id, plugin_id, enabled)
        SELECT character_id, 'builtin.life-scenes', false
        FROM presentation_plugins WHERE plugin_id='builtin.desktop-pet' AND enabled
        ON CONFLICT(character_id, plugin_id) DO UPDATE
        SET enabled=false, connection_revision=presentation_plugins.connection_revision+1,
            changed_at=CURRENT_TIMESTAMP
        WHERE presentation_plugins.enabled;
        CREATE UNIQUE INDEX uq_active_life_space ON presentation_plugins(character_id)
            WHERE enabled AND plugin_id IN ('builtin.desktop-pet', 'builtin.life-scenes');

        ALTER TABLE scene_imports ADD COLUMN objects text[] NOT NULL DEFAULT '{}',
            ADD COLUMN recognition text NOT NULL DEFAULT 'unscanned'
                CHECK(recognition IN ('unscanned','recognizing','vision','manual','unavailable','budget','failed'));
        ALTER TABLE room_activities ADD COLUMN location_id text;
        CREATE TABLE scene_image_scans (
            character_id text NOT NULL REFERENCES characters(character_id) ON DELETE CASCADE,
            digest text NOT NULL CHECK (digest ~ '^[a-f0-9]{64}$'),
            scan_id text NOT NULL,
            started_at timestamptz NOT NULL,
            objects text[],
            PRIMARY KEY(character_id,digest)
        );
    """)


def downgrade() -> None:
    op.execute("""
        DO $$ BEGIN
            IF EXISTS (SELECT 1 FROM scene_imports WHERE recognition <> 'unscanned')
                OR EXISTS (SELECT 1 FROM room_activities WHERE location_id IS NOT NULL) THEN
                RAISE EXCEPTION 'Use an isolated backup to downgrade scene activity history';
            END IF;
        END $$;
        DROP TABLE scene_image_scans;
        ALTER TABLE room_activities DROP COLUMN location_id;
        ALTER TABLE scene_imports DROP COLUMN objects, DROP COLUMN recognition;
        DROP INDEX uq_active_life_space;
    """)
