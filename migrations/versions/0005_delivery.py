"""Durable outbound deliveries, attempts and reconciliation evidence."""

from alembic import op

revision = "0005_delivery"
down_revision = "0004_cognition"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("ALTER TABLE characters ADD COLUMN dispatch_generation bigint NOT NULL DEFAULT 0")
    op.execute("""
        CREATE FUNCTION fence_role_delivery() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
            IF NEW.sleep_phase IS DISTINCT FROM OLD.sleep_phase
                OR NEW.runtime_status IS DISTINCT FROM OLD.runtime_status
                OR NEW.runtime_epoch IS DISTINCT FROM OLD.runtime_epoch THEN
                NEW.dispatch_generation = OLD.dispatch_generation + 1;
            END IF;
            RETURN NEW;
        END
        $$
    """)
    op.execute("""
        CREATE TRIGGER fence_role_delivery
        BEFORE UPDATE OF sleep_phase, runtime_status, runtime_epoch ON characters
        FOR EACH ROW EXECUTE FUNCTION fence_role_delivery()
    """)
    op.execute("""
        CREATE TABLE delivery_channels (
            character_id text REFERENCES characters (character_id),
            channel_id text,
            enabled boolean NOT NULL,
            generation bigint NOT NULL,
            PRIMARY KEY (character_id, channel_id)
        )
    """)
    op.execute("""
        CREATE TABLE deliveries (
            character_id text REFERENCES characters (character_id),
            delivery_id text,
            delivery_order bigint GENERATED ALWAYS AS IDENTITY,
            channel_id text NOT NULL,
            conversation_id text NOT NULL,
            idempotency_key text NOT NULL,
            content jsonb NOT NULL,
            reply_to_platform_message_id text,
            memory_binding jsonb,
            status text NOT NULL DEFAULT 'queued' CHECK (
                status IN ('queued','leased','in_flight','submitted','delivered',
                           'failed','unknown','revoked','expired')
            ),
            reconciliation_status text NOT NULL DEFAULT 'none' CHECK (
                reconciliation_status IN ('none','pending','operator_review')
            ),
            delivery_revision bigint NOT NULL DEFAULT 1 CHECK (delivery_revision >= 1),
            active_lease_id text,
            accepted_platform_message_id text,
            review_at timestamptz,
            created_at timestamptz NOT NULL,
            updated_at timestamptz NOT NULL,
            expires_at timestamptz NOT NULL CHECK (expires_at > created_at),
            PRIMARY KEY (character_id, delivery_id),
            UNIQUE (character_id, idempotency_key)
        )
    """)
    op.execute("""
        CREATE INDEX ix_deliveries_scope ON deliveries
            (character_id, channel_id, conversation_id, delivery_order)
    """)
    op.execute("""
        CREATE INDEX ix_deliveries_active ON deliveries (character_id, delivery_order)
            WHERE status IN ('queued', 'leased', 'in_flight') OR reconciliation_status = 'pending'
    """)
    op.execute("""
        CREATE TABLE delivery_attempts (
            character_id text,
            delivery_id text,
            lease_id text,
            subject_id text NOT NULL,
            scope_revision bigint NOT NULL,
            dispatch_generation bigint NOT NULL,
            channel_generation bigint NOT NULL,
            lease_until timestamptz NOT NULL,
            began_at timestamptz,
            dispatch_by_at timestamptz,
            CHECK ((began_at IS NULL) = (dispatch_by_at IS NULL)),
            PRIMARY KEY (character_id, delivery_id, lease_id),
            FOREIGN KEY (character_id, delivery_id)
                REFERENCES deliveries (character_id, delivery_id)
        )
    """)
    op.execute("""
        ALTER TABLE deliveries ADD CONSTRAINT deliveries_active_attempt_fkey FOREIGN KEY (character_id, delivery_id, active_lease_id)
            REFERENCES delivery_attempts (character_id, delivery_id, lease_id)
    """)
    op.execute("""
        CREATE TABLE delivery_receipts (
            character_id text,
            delivery_id text,
            channel_id text,
            receipt_id text,
            lease_id text NOT NULL,
            payload jsonb NOT NULL,
            recorded_at timestamptz NOT NULL,
            PRIMARY KEY (character_id, delivery_id, channel_id, receipt_id),
            FOREIGN KEY (character_id, delivery_id, lease_id)
                REFERENCES delivery_attempts (character_id, delivery_id, lease_id)
        )
    """)
    op.execute("""
        CREATE TABLE delivery_evidence (
            character_id text,
            delivery_id text,
            evidence_ref text,
            lease_id text NOT NULL,
            kind text NOT NULL CHECK (kind IN ('local_preflight_rejection', 'platform_rejection')),
            provenance text NOT NULL,
            verified_at timestamptz NOT NULL,
            PRIMARY KEY (character_id, delivery_id, evidence_ref),
            FOREIGN KEY (character_id, delivery_id, lease_id)
                REFERENCES delivery_attempts (character_id, delivery_id, lease_id)
        )
    """)
    op.execute("""
        CREATE TABLE delivery_reviews (
            character_id text,
            subject_id text,
            idempotency_key text,
            delivery_id text NOT NULL,
            payload jsonb NOT NULL,
            result jsonb NOT NULL,
            PRIMARY KEY (character_id, subject_id, idempotency_key),
            FOREIGN KEY (character_id, delivery_id)
                REFERENCES deliveries (character_id, delivery_id)
        )
    """)


def downgrade() -> None:
    op.execute("""
        DO $$
        BEGIN
            IF EXISTS (SELECT 1 FROM deliveries) THEN
                RAISE EXCEPTION 'Delivery history exists; restore an isolated backup to roll back';
            END IF;
        END
        $$
    """)
    for table in ("delivery_reviews", "delivery_evidence", "delivery_receipts"):
        op.drop_table(table)
    op.execute("ALTER TABLE deliveries DROP CONSTRAINT deliveries_active_attempt_fkey")
    for table in ("delivery_attempts", "deliveries", "delivery_channels"):
        op.drop_table(table)
    op.execute("DROP TRIGGER fence_role_delivery ON characters")
    op.execute("DROP FUNCTION fence_role_delivery()")
    op.execute("ALTER TABLE characters DROP COLUMN dispatch_generation")
