"""meeting requests from the client panel

Revision ID: c0004
Revises: c0003
Create Date: 2026-11-02
"""

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB

from alembic import op

revision = "c0004"
down_revision = "c0003"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "meeting_requests",
        sa.Column("id", sa.UUID(), primary_key=True),
        sa.Column("client_id", sa.UUID(), sa.ForeignKey("clients.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("user_id", sa.UUID(), sa.ForeignKey("client_users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("service_id", sa.UUID(), sa.ForeignKey("services.id", ondelete="SET NULL"), nullable=True),
        sa.Column("motivo", sa.Text(), nullable=False),
        sa.Column("modalidad", sa.String(20), nullable=False),
        sa.Column("horarios", JSONB(), nullable=False),
        sa.Column("estado", sa.String(20), server_default="solicitada", nullable=False),
        sa.Column("creado_en", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.CheckConstraint("modalidad IN ('videollamada','llamada','presencial')", name="ck_meeting_modalidad"),
        sa.CheckConstraint("estado IN ('solicitada','confirmada','cancelada')", name="ck_meeting_estado"),
    )
    op.execute("ALTER TABLE meeting_requests ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE meeting_requests FORCE ROW LEVEL SECURITY")
    op.execute(
        """
        CREATE POLICY por_cliente ON meeting_requests
        USING (
          client_id = nullif(current_setting('app.client_id', true), '')::uuid
          OR current_setting('app.contexto', true) = 'sync'
        )
        WITH CHECK (
          client_id = nullif(current_setting('app.client_id', true), '')::uuid
          OR current_setting('app.contexto', true) = 'sync'
        )
        """
    )


def downgrade() -> None:
    op.drop_table("meeting_requests")
