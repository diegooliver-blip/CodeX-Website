"""team progress notes and AI-drafted client updates awaiting approval

Revision ID: c0005
Revises: c0004
Create Date: 2026-11-02
"""

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB

from alembic import op

revision = "c0005"
down_revision = "c0004"
branch_labels = None
depends_on = None

NOW = sa.text("now()")


def upgrade() -> None:
    op.create_table(
        "progress_notes",
        sa.Column("id", sa.UUID(), primary_key=True),
        sa.Column("client_id", sa.UUID(), sa.ForeignKey("clients.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("service_id", sa.UUID(), sa.ForeignKey("services.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("autor", sa.String(200), nullable=False),
        sa.Column("texto", sa.Text(), nullable=False),
        sa.Column("creado_en", sa.DateTime(timezone=True), server_default=NOW, nullable=False),
        sa.Column("usado_en", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_table(
        "update_drafts",
        sa.Column("id", sa.UUID(), primary_key=True),
        sa.Column("client_id", sa.UUID(), sa.ForeignKey("clients.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("service_id", sa.UUID(), sa.ForeignKey("services.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("titulo", sa.String(200), nullable=False),
        sa.Column("cuerpo", sa.Text(), nullable=False),
        sa.Column("avance", sa.Integer(), nullable=False),
        sa.Column("etapa", sa.String(20), nullable=False),
        sa.Column("notas", JSONB(), server_default="[]", nullable=False),
        sa.Column("origen", sa.String(20), server_default="agente", nullable=False),
        sa.Column("modelo", sa.String(80), server_default="", nullable=False),
        sa.Column("estado", sa.String(20), server_default="pendiente", nullable=False),
        sa.Column("creado_en", sa.DateTime(timezone=True), server_default=NOW, nullable=False),
        sa.Column("revisado_por", sa.String(200), server_default="", nullable=False),
        sa.Column("revisado_en", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint("avance BETWEEN 0 AND 100", name="ck_update_drafts_avance"),
        sa.CheckConstraint("estado IN ('pendiente','publicado','descartado')", name="ck_update_drafts_estado"),
    )
    # Internal working material: never visible to a client session, only to the team routes and the worker.
    for table in ("progress_notes", "update_drafts"):
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY")
        op.execute(
            f"""
            CREATE POLICY solo_sync ON {table}
            USING (current_setting('app.contexto', true) = 'sync')
            WITH CHECK (current_setting('app.contexto', true) = 'sync')
            """
        )


def downgrade() -> None:
    op.drop_table("update_drafts")
    op.drop_table("progress_notes")
