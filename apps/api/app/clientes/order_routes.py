"""Orders: team routes (`/admin/pedidos`, like the other staff routes) and the public payment link (`/v1/clientes/pedidos/{token}`).

Amounts are set by the team when quoting and never come from the payer's browser. The public summary shows
only what the payer needs to recognise the quote.
"""

import json
import uuid
from datetime import datetime
from functools import lru_cache
from typing import Annotated, Literal

from fastapi import APIRouter, Header, Request
from pydantic import BaseModel, EmailStr, Field, model_validator
from sqlalchemy import select

from app.clientes import billing, orders
from app.clientes import service as identity
from app.clientes.db import ClientesDB, scope_to_sync
from app.clientes.models import Charge, ClientUser, Order, OrderPayment
from app.clientes.turnstile import require_human
from app.config import get_settings
from app.errors import ApiError
from app.limiter import client_ip, limiter
from app.security import DB, AdminUser
from app.services import audit

admin = APIRouter(prefix="/admin/pedidos", tags=["admin"])
public = APIRouter(prefix="/v1/clientes/pedidos", tags=["portal de clientes"])


@lru_cache
def _service_titles() -> dict[str, str]:
    items = json.loads((get_settings().content_dir / "services.json").read_text(encoding="utf-8"))
    return {s["slug"]: s["title"] for s in items}


# ---------- schemas ----------
class OrderIn(BaseModel):
    email: EmailStr
    nombre: str = Field(min_length=2, max_length=200)
    empresa: str = Field(default="", max_length=200)
    servicio_slug: str = Field(default="", max_length=80)
    concepto: str = Field(default="", max_length=200)
    descripcion: str = Field(default="", max_length=2000)
    total_centavos: int = Field(gt=0, le=100_000_000_00)
    anticipo_centavos: int = Field(gt=0)
    moneda: Literal["MXN"] = "MXN"

    @model_validator(mode="after")
    def _check(self):
        if self.anticipo_centavos > self.total_centavos:
            raise ValueError("El anticipo no puede ser mayor que el total.")
        if self.servicio_slug and self.servicio_slug not in _service_titles():
            raise ValueError("Servicio desconocido.")
        if not self.concepto:
            self.concepto = _service_titles().get(self.servicio_slug, "")
        if not self.concepto:
            raise ValueError("Escribe el concepto o elige un servicio.")
        return self


class ChargeState(BaseModel):
    clave: Literal["anticipo", "saldo"]
    concepto: str
    monto_centavos: int
    estado: Literal["pendiente", "pagado", "anulado"]
    pagado_en: datetime | None


class OrderOut(BaseModel):
    id: uuid.UUID
    folio: int
    email: str
    nombre: str
    empresa: str
    servicio_slug: str
    concepto: str
    total_centavos: int
    anticipo_centavos: int
    moneda: str
    estado: str
    enlace: str
    creado_por: str
    creado_en: datetime
    pagado_en: datetime | None
    # What is collected today. `estado` stays "pagado" after a refund; the refunded charge goes back to pendiente here.
    cobros: list[ChargeState] = []


class PublicOrder(BaseModel):
    folio: int
    nombre: str
    concepto: str
    descripcion: str
    total_centavos: int
    anticipo_centavos: int
    moneda: str
    estado: str
    pago_en_linea: bool
    pasarela: str | None


class CheckoutIn(BaseModel):
    captcha: str | None = None


class CheckoutOut(BaseModel):
    pago_id: uuid.UUID
    url: str
    simulado: bool


class PaymentState(BaseModel):
    estado: str


class SimulateIn(BaseModel):
    estado: Literal["pagado", "fallido"] = "pagado"


def _out(o: Order, cobros: list[ChargeState] | None = None) -> OrderOut:
    return OrderOut(
        id=o.id, folio=o.folio, email=o.email, nombre=o.nombre, empresa=o.empresa, servicio_slug=o.servicio_slug,
        concepto=o.concepto, total_centavos=o.total_centavos, anticipo_centavos=o.anticipo_centavos, moneda=o.moneda,
        estado=o.estado, enlace=orders.pay_link(o), creado_por=o.creado_por, creado_en=o.creado_en, pagado_en=o.pagado_en,
        cobros=cobros or [],
    )


async def _charges(db, rows: list[Order]) -> dict[uuid.UUID, list[ChargeState]]:
    """The down payment and balance charges `orders.provision` created for each paid order, in that order."""
    keys = {orders.charge_ref(o, k): (o.id, k) for o in rows if o.estado == "pagado" for k in ("anticipo", "saldo")}
    out: dict[uuid.UUID, list[ChargeState]] = {}
    if keys:
        for c in await db.scalars(select(Charge).where(Charge.mc_charge_id.in_(keys)).order_by(Charge.mc_charge_id)):
            order_id, clave = keys[c.mc_charge_id]
            out.setdefault(order_id, []).append(ChargeState(
                clave=clave, concepto=c.concepto, monto_centavos=c.monto_centavos, estado=c.estado, pagado_en=c.pagado_en,
            ))
    return out


# ---------- team ----------
@admin.post("", response_model=OrderOut, status_code=201)
async def create_order(
    body: OrderIn,
    db: ClientesDB,
    session: DB,
    user: AdminUser,
    idempotency_key: Annotated[str | None, Header(alias="Idempotency-Key", max_length=120)] = None,
) -> OrderOut:
    await scope_to_sync(db)
    if idempotency_key:
        existing = await db.scalar(select(Order).where(Order.clave_idempotencia == idempotency_key))
        if existing is not None:
            return _out(existing)
    order = orders.new_order(
        clave_idempotencia=idempotency_key, email=body.email.lower(), nombre=body.nombre.strip(),
        empresa=body.empresa.strip(), servicio_slug=body.servicio_slug, concepto=body.concepto.strip(),
        descripcion=body.descripcion.strip(), total_centavos=body.total_centavos,
        anticipo_centavos=body.anticipo_centavos, moneda=body.moneda, creado_por=user.email,
    )
    db.add(order)
    await db.flush()
    await db.refresh(order)
    out = _out(order)
    await db.commit()
    audit.record(session, user, "crear", "pedido", order.id, despues=out.model_dump(mode="json"))
    await session.commit()
    return out


@admin.get("", response_model=list[OrderOut])
async def list_orders(db: ClientesDB, user: AdminUser) -> list[OrderOut]:
    await scope_to_sync(db)
    rows = list(await db.scalars(select(Order).order_by(Order.creado_en.desc()).limit(200)))
    cobros = await _charges(db, rows)
    out = [_out(o, cobros.get(o.id)) for o in rows]
    await db.commit()
    return out


@admin.post("/{order_id}/cancelar", response_model=OrderOut)
async def cancel_order(order_id: uuid.UUID, db: ClientesDB, session: DB, user: AdminUser) -> OrderOut:
    await scope_to_sync(db)
    order = await db.scalar(select(Order).where(Order.id == order_id).with_for_update())
    if order is None:
        raise ApiError(404, "NO_ENCONTRADO", "Pedido no encontrado.")
    if order.estado == "pagado":
        raise ApiError(409, "PEDIDO_PAGADO", "Este pedido ya se pagó; no se puede cancelar desde aquí.")
    antes = _out(order).model_dump(mode="json")
    order.estado = "cancelado"
    out = _out(order)
    await db.commit()
    audit.record(session, user, "cancelar", "pedido", order.id, antes=antes, despues=out.model_dump(mode="json"))
    await session.commit()
    return out


class AccessOut(BaseModel):
    enlace: str
    tipo: Literal["invitacion", "entrar"]


@admin.post("/{order_id}/acceso", response_model=AccessOut)
async def access_link(order_id: uuid.UUID, db: ClientesDB, session: DB, user: AdminUser) -> AccessOut:
    """A fresh access link for a paid order's client (also emailed), so the team can share it if the email is delayed."""
    await scope_to_sync(db)
    order = await db.scalar(select(Order).where(Order.id == order_id))
    if order is None or order.estado != "pagado":
        raise ApiError(404, "NO_ENCONTRADO", "Pedido pagado no encontrado.")
    cliente = await db.scalar(select(ClientUser).where(ClientUser.email == order.email).with_for_update())
    if cliente is None or cliente.estado == "desactivado":
        raise ApiError(409, "SIN_ACCESO", "La cuenta de este cliente no está activa.")
    if cliente.password_hash:
        out = AccessOut(enlace=f"{get_settings().portal_url.rstrip('/')}/clientes/entrar", tipo="entrar")
    else:
        out = AccessOut(enlace=await identity.issue_link(db, cliente, "invitacion"), tipo="invitacion")
        identity.audit(db, "invitacion", "reenviada", user_id=cliente.id, email=cliente.email)
    await db.commit()
    audit.record(session, user, "reenviar_acceso", "pedido", order.id)
    await session.commit()
    return out


# ---------- public payment link ----------
@public.get("/{token}", response_model=PublicOrder)
@limiter.limit("30/minute")
async def public_order(request: Request, token: str, db: ClientesDB) -> PublicOrder:
    await scope_to_sync(db)
    o = await orders.by_token(db, token)
    await db.commit()
    proveedor = billing.provider_id()
    return PublicOrder(
        folio=o.folio, nombre=o.nombre.split(" ")[0], concepto=o.concepto, descripcion=o.descripcion,
        total_centavos=o.total_centavos, anticipo_centavos=o.anticipo_centavos, moneda=o.moneda, estado=o.estado,
        pago_en_linea=proveedor is not None, pasarela=proveedor,
    )


@public.post("/{token}/checkout", response_model=CheckoutOut, status_code=201)
@limiter.limit("10/minute")
async def checkout(request: Request, token: str, body: CheckoutIn, db: ClientesDB) -> dict:
    await require_human(body.captcha, client_ip(request))
    await scope_to_sync(db)
    order = await orders.by_token(db, token, lock=True)
    out = await orders.checkout(db, order)
    await db.commit()
    return out


@public.get("/{token}/pagos/{pago_id}", response_model=PaymentState)
@limiter.limit("60/minute")
async def payment_state(request: Request, token: str, pago_id: uuid.UUID, db: ClientesDB) -> PaymentState:
    await scope_to_sync(db)
    order = await orders.by_token(db, token)
    pago = await db.scalar(select(OrderPayment).where(OrderPayment.id == pago_id, OrderPayment.order_id == order.id))
    await db.commit()
    if pago is None:
        raise ApiError(404, "NO_ENCONTRADO", "Pago no encontrado.")
    return PaymentState(estado=pago.estado)


@public.post("/{token}/pagos/{pago_id}/simular", response_model=PaymentState)
async def simulate(token: str, pago_id: uuid.UUID, body: SimulateIn, db: ClientesDB) -> PaymentState:
    """Mock gateway only: confirms through the same apply path a real Mercado Pago notice takes."""
    if billing.provider_id() != "mock":
        raise ApiError(404, "NO_ENCONTRADO", "No disponible")
    await scope_to_sync(db)
    order = await orders.by_token(db, token)
    pago = await db.scalar(select(OrderPayment).where(OrderPayment.id == pago_id, OrderPayment.order_id == order.id))
    if pago is None:
        raise ApiError(404, "NO_ENCONTRADO", "Pago no encontrado.")
    pago = await orders.apply_payment(db, pago.id, body.estado, pago.referencia or f"mock_{pago.id.hex}", pago.monto_centavos, pago.moneda)
    await db.commit()
    return PaymentState(estado=pago.estado)
