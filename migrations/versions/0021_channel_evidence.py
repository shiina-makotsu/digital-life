"""Keep connector evidence and the exact versions used for delivery."""

from alembic import op

revision = "0021_channel_evidence"
down_revision = "0020_project_review"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        ALTER TABLE channel_accounts ADD COLUMN allow_diagnostics boolean NOT NULL DEFAULT false
    """)
    op.execute("""
        CREATE TABLE channel_observations (
            character_id text,
            channel_id text,
            operation_id text,
            kind text NOT NULL CHECK (kind IN ('check', 'reconnect')),
            code text NOT NULL,
            observed_at timestamptz NOT NULL,
            PRIMARY KEY (character_id, channel_id, operation_id),
            FOREIGN KEY (character_id, channel_id)
                REFERENCES channel_accounts (character_id, channel_id) ON DELETE CASCADE
        )
    """)
    op.execute("""
        CREATE TABLE channel_connection_states (
            character_id text,
            channel_id text,
            version bigint NOT NULL CHECK (version > 0),
            code text NOT NULL,
            episode_id text,
            since timestamptz NOT NULL,
            last_ready_at timestamptz,
            check_id text NOT NULL,
            checked_at timestamptz NOT NULL,
            reconnect_id text,
            reconnected_at timestamptz,
            PRIMARY KEY (character_id, channel_id),
            FOREIGN KEY (character_id, channel_id)
                REFERENCES channel_accounts (character_id, channel_id) ON DELETE CASCADE
        )
    """)
    op.execute("""
        CREATE INDEX ix_channel_observations_latest ON channel_observations
            (character_id, channel_id, observed_at DESC, operation_id DESC)
    """)
    op.execute("""
        CREATE TABLE channel_evidence_deliveries (
            character_id text,
            delivery_id text,
            evidence_channel_id text,
            evidence_version bigint NOT NULL,
            fresh_until timestamptz,
            bound_sequence bigint NOT NULL,
            reported_at timestamptz,
            PRIMARY KEY (character_id, delivery_id),
            FOREIGN KEY (character_id, delivery_id)
                REFERENCES deliveries (character_id, delivery_id) ON DELETE CASCADE
        )
    """)
    op.execute("""
        CREATE INDEX ix_channel_evidence_deliveries_reported
        ON channel_evidence_deliveries (character_id, evidence_channel_id, evidence_version, reported_at)
    """)
    op.execute("""
        CREATE TABLE workspace_exports (
            character_id text REFERENCES characters(character_id),
            action_id text,
            revision integer NOT NULL CHECK (revision > 0),
            grant_revision integer NOT NULL,
            result text NOT NULL CHECK (result IN ('written', 'name_conflict', 'storage_unavailable')),
            digest text,
            receipt_id text NOT NULL,
            PRIMARY KEY (character_id, action_id),
            CHECK ((result = 'written') = (digest IS NOT NULL))
        )
    """)


def downgrade() -> None:
    op.execute("DROP TABLE workspace_exports")
    op.execute("DROP TABLE channel_evidence_deliveries")
    op.execute("DROP TABLE channel_connection_states")
    op.execute("DROP TABLE channel_observations")
    op.execute("ALTER TABLE channel_accounts DROP COLUMN allow_diagnostics")
