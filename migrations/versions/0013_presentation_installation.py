"""Track installation separately from presentation connection state."""

import sqlalchemy as sa
from alembic import op

revision = "0013_presentation_installation"
down_revision = "0012_social_agenda"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "presentation_plugins",
        sa.Column("installed", sa.Boolean(), nullable=False, server_default=sa.true()),
    )
    op.create_check_constraint(
        "ck_presentation_plugins_installation", "presentation_plugins", "installed OR NOT enabled"
    )


def downgrade() -> None:
    op.execute("""
        DO $$
        BEGIN
            IF EXISTS (SELECT 1 FROM presentation_plugins WHERE NOT installed
                       OR plugin_id = 'builtin.desktop-host') THEN
                RAISE EXCEPTION 'Desktop installation settings exist; use an isolated backup for rollback';
            END IF;
        END $$
    """)
    op.drop_constraint(
        "ck_presentation_plugins_installation", "presentation_plugins", type_="check"
    )
    op.drop_column("presentation_plugins", "installed")
