"""orders with a public payment link; paying the down payment provisions the client

Revision ID: c0003
Revises: c0002
Create Date: 2026-11-02
"""

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import CITEXT

from alembic import op

revision = "c0003"
down_revision = "c0002"
branch_labels = None
depends_on = None

NOW = sa.text("now()")


def upgrade() -> None:
    op.create_table(
        "orders",
        sa.Column("id", sa.UUID(), primary_key=True),
        sa.Column("folio", sa.BigInteger(), sa.Identity(always=True), nullable=False, unique=True),
        sa.Column("token_publico", sa.String(64), nullable=False, unique=True),
        sa.Column("clave_idempotencia", sa.String(120), nullable=True, unique=True),
        sa.Column("email", CITEXT(), nullable=False, index=True),
        sa.Column("nombre", sa.String(200), nullable=False),
        sa.Column("empresa", sa.String(200), server_default="", nullable=False),
        sa.Column("servicio_slug", sa.String(80), server_default="", nullable=False),
        sa.Column("concepto", sa.String(200), nullable=False),
        sa.Column("descripcion", sa.Text(), server_default="", nullable=False),
        sa.Column("total_centavos", sa.BigInteger(), nullable=False),
        sa.Column("anticipo_centavos", sa.BigInteger(), nullable=False),
        sa.Column("moneda", sa.String(3), server_default="MXN", nullable=False),
        sa.Column("estado", sa.String(20), server_default="abierto", nullable=False),
        sa.Column("client_id", sa.UUID(), sa.ForeignKey("clients.id", ondelete="SET NULL"), nullable=True),
        sa.Column("service_id", sa.UUID(), sa.ForeignKey("services.id", ondelete="SET NULL"), nullable=True),
        sa.Column("creado_por", sa.String(200), server_default="", nullable=False),
        sa.Column("creado_en", sa.DateTime(timezone=True), server_default=NOW, nullable=False),
        sa.Column("pagado_en", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint("anticipo_centavos > 0 AND anticipo_centavos <= total_centavos", name="ck_orders_montos"),
        sa.CheckConstraint("estado IN ('abierto','pagado','cancelado')", name="ck_orders_estado"),
    )
    op.create_table(
        "order_payments",
        sa.Column("id", sa.UUID(), primary_key=True),
        sa.Column("order_id", sa.UUID(), sa.ForeignKey("orders.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("proveedor", sa.String(20), nullable=False),
        sa.Column("referencia", sa.String(120), nullable=True, unique=True),
        sa.Column("monto_centavos", sa.BigInteger(), nullable=False),
        sa.Column("moneda", sa.String(3), server_default="MXN", nullable=False),
        sa.Column("estado", sa.String(20), server_default="pendiente", nullable=False),
        sa.Column("creado_en", sa.DateTime(timezone=True), server_default=NOW, nullable=False),
        sa.Column("actualizado_en", sa.DateTime(timezone=True), server_default=NOW, nullable=False),
    )
    # Orders belong to no client yet: only server-side code in the sync context (team routes, webhook) sees them.
    for table in ("orders", "order_payments"):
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
    op.drop_table("order_payments")
    op.drop_table("orders")
