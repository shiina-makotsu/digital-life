"""Persist idempotent model authorizations and their usage receipts."""

from alembic import op

revision = "0006_budget"
down_revision = "0005_delivery"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        CREATE TABLE model_budget_requests (
            character_id text NOT NULL REFERENCES characters(character_id),
            request_id text NOT NULL,
            round_id text NOT NULL,
            lane text NOT NULL CHECK (lane IN ('background', 'human')),
            mode text NOT NULL CHECK (mode IN ('brain_only', 'on_demand', 'normal', 'eco')),
            capability text NOT NULL,
            scene text NOT NULL,
            model_id text NOT NULL,
            rate_version text NOT NULL,
            rates jsonb NOT NULL,
            reserved_at timestamptz NOT NULL,
            dispatch_by timestamptz NOT NULL CHECK (dispatch_by > reserved_at),
            started_at timestamptz,
            estimated_tokens bigint NOT NULL CHECK (estimated_tokens >= 0),
            estimated_cost bigint NOT NULL CHECK (estimated_cost >= 0),
            status text NOT NULL CHECK (status IN (
                'reserved', 'started', 'unknown', 'settled', 'cancelled'
            )),
            receipt_id text,
            input_tokens bigint CHECK (input_tokens >= 0),
            output_tokens bigint CHECK (output_tokens >= 0),
            cached_input_tokens bigint CHECK (
                cached_input_tokens >= 0 AND cached_input_tokens <= input_tokens
            ),
            separate_reasoning_tokens bigint CHECK (separate_reasoning_tokens >= 0),
            latency_ms bigint CHECK (latency_ms >= 0),
            actual_tokens bigint CHECK (actual_tokens >= 0),
            actual_cost bigint CHECK (actual_cost >= 0),
            PRIMARY KEY (character_id, request_id),
            UNIQUE (character_id, receipt_id),
            CHECK ((status IN ('started', 'unknown', 'settled')) = (started_at IS NOT NULL)),
            CHECK ((status = 'settled') = (receipt_id IS NOT NULL)),
            CHECK (status <> 'settled' OR (
                input_tokens IS NOT NULL AND output_tokens IS NOT NULL
                AND cached_input_tokens IS NOT NULL AND separate_reasoning_tokens IS NOT NULL
                AND latency_ms IS NOT NULL AND actual_tokens IS NOT NULL AND actual_cost IS NOT NULL
            ))
        )
    """)
    op.execute("""
        CREATE INDEX ix_model_budget_window
        ON model_budget_requests (character_id, reserved_at)
        WHERE status <> 'cancelled'
    """)
    op.execute("""
        CREATE INDEX ix_model_budget_round ON model_budget_requests (character_id, round_id)
        WHERE status <> 'cancelled'
    """)
    op.execute("""
        CREATE INDEX ix_model_budget_usage ON model_budget_requests (character_id, started_at)
        WHERE started_at IS NOT NULL
    """)


def downgrade() -> None:
    op.execute("""
        DO $$
        BEGIN
            IF EXISTS (SELECT 1 FROM model_budget_requests) THEN
                RAISE EXCEPTION 'Budget records exist; use a verified isolated backup to roll back';
            END IF;
        END $$
    """)
    op.drop_table("model_budget_requests")
