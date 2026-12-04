"""保存模型供应商、角色绑定及聊天会话目录。"""

from alembic import op

revision = "0010_connection_settings"
down_revision = "0009_dialogue_cursor"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        CREATE TABLE model_providers (
            character_id text NOT NULL REFERENCES characters(character_id),
            provider_id text NOT NULL,
            name text NOT NULL,
            preset text NOT NULL,
            base_url text NOT NULL,
            key_ciphertext bytea NOT NULL,
            revision integer NOT NULL DEFAULT 1,
            PRIMARY KEY (character_id, provider_id)
        );
        CREATE TABLE provider_models (
            character_id text NOT NULL,
            provider_id text NOT NULL,
            model_id text NOT NULL,
            label text NOT NULL,
            probes jsonb NOT NULL DEFAULT '{}',
            PRIMARY KEY (character_id, provider_id, model_id),
            FOREIGN KEY (character_id, provider_id) REFERENCES model_providers ON DELETE CASCADE
        );
        CREATE TABLE model_bindings (
            character_id text NOT NULL,
            role text NOT NULL,
            provider_id text NOT NULL,
            model_id text NOT NULL,
            PRIMARY KEY (character_id, role),
            FOREIGN KEY (character_id, provider_id, model_id) REFERENCES provider_models
        );
        CREATE TABLE channel_accounts (
            character_id text NOT NULL REFERENCES characters(character_id),
            channel_id text NOT NULL,
            connector_subject text NOT NULL,
            platform text NOT NULL,
            account_id text NOT NULL,
            access_mode text NOT NULL DEFAULT 'closed'
                CHECK (access_mode IN ('closed', 'all', 'selected')),
            allow_proactive boolean NOT NULL DEFAULT false,
            revision integer NOT NULL DEFAULT 1,
            PRIMARY KEY (character_id, channel_id),
            UNIQUE (character_id, platform, account_id)
        );
        CREATE TABLE channel_conversations (
            character_id text NOT NULL,
            channel_id text NOT NULL,
            conversation_id text NOT NULL,
            kind text NOT NULL CHECK (kind IN ('private', 'group', 'channel')),
            platform_chat_id text NOT NULL,
            topic_id text,
            title text NOT NULL,
            selected boolean NOT NULL DEFAULT false,
            PRIMARY KEY (character_id, channel_id, conversation_id),
            UNIQUE NULLS NOT DISTINCT (character_id, channel_id, kind, platform_chat_id, topic_id),
            FOREIGN KEY (character_id, channel_id) REFERENCES channel_accounts ON DELETE CASCADE
        );
        CREATE TABLE delivery_reasoning (
            character_id text NOT NULL,
            delivery_id text NOT NULL,
            kind text NOT NULL CHECK (kind IN ('reasoning', 'summary')),
            content text NOT NULL CHECK (length(content) BETWEEN 1 AND 16000),
            PRIMARY KEY (character_id, delivery_id),
            FOREIGN KEY (character_id, delivery_id) REFERENCES deliveries ON DELETE CASCADE
        );
        CREATE INDEX ix_deliveries_reasoning_source
        ON deliveries (character_id, (memory_binding #>> '{cue,event_id}'))
        WHERE memory_binding #>> '{cue,event_id}' IS NOT NULL
    """)


def downgrade() -> None:
    # 配置凭证和白名单需要可恢复，降级前使用独立备份。
    op.execute("""
        DO $$
        BEGIN
          IF EXISTS (SELECT 1 FROM model_providers) OR EXISTS (SELECT 1 FROM channel_accounts)
              OR EXISTS (SELECT 1 FROM delivery_reasoning) THEN
            RAISE EXCEPTION 'Connection settings exist; restore an isolated backup for downgrade';
          END IF;
        END $$;
        DROP INDEX ix_deliveries_reasoning_source;
        DROP TABLE delivery_reasoning, channel_conversations, channel_accounts,
            model_bindings, provider_models, model_providers
    """)
