"""Persist worker ownership, control results and wake alarms."""

from alembic import op

revision = "0002_runtime"
down_revision = "0001_w1"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        ALTER TABLE characters
            ADD COLUMN sleep_phase text NOT NULL DEFAULT 'forced_sleep',
            ADD COLUMN sleep_cause text DEFAULT 'manual',
            ADD COLUMN sleep_cycle text DEFAULT 'initial',
            ADD COLUMN settled_at timestamptz,
            ADD COLUMN runtime_epoch bigint NOT NULL DEFAULT 0 CHECK (runtime_epoch >= 0),
            ADD COLUMN runtime_owner text,
            ADD COLUMN runtime_lease_until timestamptz,
            ADD COLUMN launch_after timestamptz,
            ADD COLUMN wake_pending boolean NOT NULL DEFAULT false,
            ADD COLUMN activity jsonb,
            ALTER COLUMN sleep_since DROP NOT NULL,
            ADD CHECK ((runtime_owner IS NULL) = (runtime_lease_until IS NULL))
    """)
    op.execute("""
        ALTER TABLE commands
            DROP CONSTRAINT commands_status_check,
            ADD COLUMN command_order bigint GENERATED ALWAYS AS IDENTITY,
            ADD COLUMN result jsonb,
            ADD COLUMN error jsonb,
            ADD CONSTRAINT commands_status_check CHECK (
                (status IN ('queued', 'running') AND result IS NULL AND error IS NULL) OR
                (status = 'succeeded' AND result IS NOT NULL AND error IS NULL) OR
                (status = 'failed' AND result IS NULL AND error IS NOT NULL)
            )
    """)
    op.execute("""
        CREATE INDEX ix_commands_queued ON commands (character_id, command_order)
            WHERE status = 'queued'
    """)
    op.execute("ALTER TABLE events ADD COLUMN state_revision bigint")
    op.execute("""
        CREATE TABLE wake_alarms (
            character_id text NOT NULL REFERENCES characters (character_id),
            alarm_id text NOT NULL,
            alarm_order bigint GENERATED ALWAYS AS IDENTITY,
            wake_at timestamptz NOT NULL,
            status text NOT NULL CHECK (status IN ('armed', 'fired', 'cancelled', 'missed')),
            resolved_at timestamptz,
            CHECK ((status = 'armed') = (resolved_at IS NULL)),
            PRIMARY KEY (character_id, alarm_id)
        )
    """)
    op.execute("""
        CREATE UNIQUE INDEX uq_wake_alarms_armed ON wake_alarms (character_id)
            WHERE status = 'armed'
    """)
    op.execute("""
        CREATE TABLE sleep_settlements (
            character_id text NOT NULL REFERENCES characters (character_id),
            cycle_id text NOT NULL,
            started_at timestamptz NOT NULL,
            ended_at timestamptz NOT NULL CHECK (ended_at >= started_at),
            PRIMARY KEY (character_id, cycle_id)
        )
    """)


def downgrade() -> None:
    op.execute("""
        DO $$
        BEGIN
            IF EXISTS (SELECT 1 FROM commands WHERE status <> 'queued')
                OR EXISTS (SELECT 1 FROM wake_alarms)
                OR EXISTS (SELECT 1 FROM sleep_settlements)
                OR EXISTS (SELECT 1 FROM characters WHERE runtime_epoch <> 0) THEN
                RAISE EXCEPTION 'W2 contains runtime data; use an isolated backup for rollback';
            END IF;
        END $$
    """)
    op.drop_table("sleep_settlements")
    op.drop_table("wake_alarms")
    op.execute("ALTER TABLE events DROP COLUMN state_revision")
    op.execute("DROP INDEX ix_commands_queued")
    op.execute("""
        ALTER TABLE commands DROP CONSTRAINT commands_status_check,
            DROP COLUMN command_order, DROP COLUMN result, DROP COLUMN error,
            ADD CONSTRAINT commands_status_check CHECK (status = 'queued')
    """)
    op.execute("""
        ALTER TABLE characters
            DROP COLUMN sleep_phase, DROP COLUMN sleep_cause, DROP COLUMN sleep_cycle,
            DROP COLUMN settled_at, DROP COLUMN runtime_epoch, DROP COLUMN runtime_owner,
            DROP COLUMN runtime_lease_until, DROP COLUMN launch_after, DROP COLUMN wake_pending,
            DROP COLUMN activity, ALTER COLUMN sleep_since SET NOT NULL
    """)
