"""Orders: the team quotes a service, the prospect pays the down payment from a public link, and the paid
notice provisions everything in one transaction.

Provisioning creates (or reuses, by email) the client and its user, the service at the diagnosis stage, the
paid down-payment charge plus the pending balance charge, a first progress update, a one-time access link,
the branded receipt for the client and a notice for the team. Matching payment, email, service and amount is
deterministic: the order travels inside the payment's `external_reference` (`pedido:{order_payment_id}`).

Everything here runs in the caller's transaction and in the sync context (orders belong to no client yet).
Ids created here are prefixed `web-` so they never collide with what Master Control publishes.
"""

import secrets
import uuid
from datetime import UTC, datetime

import httpx
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.clientes import billing, emails
from app.clientes import service as identity
from app.clientes.models import (
    Charge,
    Client,
    ClientPayment,
    ClientUser,
    Order,
    OrderPayment,
    Service,
    ServiceUpdate,
)
from app.clientes.security import INVITE_TTL
from app.config import get_settings
from app.errors import ApiError
from app.observability import log
from app.services import outbox
from app.services.payments import EventoIgnorado, _mp_request

REF_PREFIX = "pedido:"


def pay_link(order: Order) -> str:
    return f"{get_settings().portal_url.rstrip('/')}/pagar/{order.token_publico}"


def charge_ref(order: Order, clave: str) -> str:
    """Stable id of the charge an order creates: "anticipo" or "saldo"."""
    return f"web-{order.id.hex}-{clave}"


def new_order(**fields) -> Order:
    return Order(id=uuid.uuid4(), token_publico=secrets.token_urlsafe(24), **fields)


async def by_token(db: AsyncSession, token: str, *, lock: bool = False) -> Order:
    q = select(Order).where(Order.token_publico == token)
    order = await db.scalar(q.with_for_update() if lock else q)
    if order is None:
        raise ApiError(404, "NO_ENCONTRADO", "Este enlace de pago no existe.")
    return order


# ---------- checkout ----------
async def checkout(db: AsyncSession, order: Order) -> dict:
    proveedor = billing._require_provider()
    if order.estado != "abierto":
        raise ApiError(409, "PEDIDO_NO_PAGABLE", "Este pedido ya se pagó o se canceló.")
    pago = OrderPayment(
        id=uuid.uuid4(), order_id=order.id, proveedor=proveedor,
        monto_centavos=order.anticipo_centavos, moneda=order.moneda,
    )
    db.add(pago)
    await db.flush()
    back = f"{pay_link(order)}?pago={pago.id}"
    if proveedor == "mock":
        pago.referencia = f"mock_{pago.id.hex}"
        return {"pago_id": str(pago.id), "url": back, "simulado": True}

    titulo = order.concepto if order.anticipo_centavos == order.total_centavos else f"Anticipo: {order.concepto}"
    body = {
        "items": [{
            "id": f"CDX-{order.folio:05d}", "title": titulo[:250], "quantity": 1,
            "unit_price": order.anticipo_centavos / 100, "currency_id": order.moneda,
        }],
        "payer": {"email": order.email, "name": order.nombre},
        "external_reference": f"{REF_PREFIX}{pago.id}",
        "back_urls": {"success": back, "failure": back, "pending": back},
        "auto_return": "approved",
        "statement_descriptor": "CODEX",
    }
    if url := billing._notification_url():
        body["notification_url"] = url
    try:
        pref = await _mp_request("POST", "/checkout/preferences", json_body=body, headers={"X-Idempotency-Key": str(pago.id)})
    except (httpx.HTTPError, RuntimeError) as exc:
        log.error("mp_preferencia_pedido_fallida: %s", exc)
        raise ApiError(502, "PROVEEDOR_NO_DISPONIBLE", "Mercado Pago no respondió. Intenta de nuevo en un momento.") from exc
    return {"pago_id": str(pago.id), "url": pref["init_point"], "simulado": False}


# ---------- verified payment ----------
async def apply_payment(db: AsyncSession, pago_id: uuid.UUID, estado: str, referencia: str, monto: int, moneda: str) -> OrderPayment:
    """Apply a verified gateway result. The first approved payment provisions the order; replays change nothing."""
    pago = await db.scalar(select(OrderPayment).where(OrderPayment.id == pago_id).with_for_update())
    if pago is None:
        raise EventoIgnorado("pago de pedido desconocido")
    if monto != pago.monto_centavos or moneda != pago.moneda:
        raise ApiError(400, "WEBHOOK_INVALIDO", "El aviso de pago no es válido.", {"motivo": "monto"})
    now = datetime.now(UTC)
    if estado == "pagado" and pago.estado in ("pendiente", "fallido"):
        pago.estado, pago.referencia, pago.actualizado_en = "pagado", referencia, now
        order = await db.scalar(select(Order).where(Order.id == pago.order_id).with_for_update())
        if order is not None and order.estado == "abierto":
            await provision(db, order, pago)
        elif order is not None:
            # Paid twice (two tabs) or after cancelling: keep the money on record and ask the team to refund it.
            _alert(db, "cancelado" if order.estado == "cancelado" else "duplicado", order, pago)
    elif estado == "fallido" and pago.estado == "pendiente":
        pago.estado, pago.actualizado_en = "fallido", now
    elif estado == "reembolsado" and pago.estado == "pagado":
        pago.estado, pago.actualizado_en = "reembolsado", now
        # Only the payment that provisioned the order has a copy in the client's history; an extra one doesn't.
        copia = await db.scalar(select(ClientPayment).where(ClientPayment.referencia == f"pedido-{pago.referencia}"))
        if copia is not None:
            copia.estado, copia.actualizado_en = "reembolsado", now
            await db.flush()
            if copia.charge_id:
                await billing.reopen_charge(db, copia.charge_id, copia.id)
        if (order := await db.get(Order, pago.order_id)) is not None:
            _alert(db, "reembolso", order, pago)
    return pago


def _alert(db: AsyncSession, motivo: str, order: Order, pago: OrderPayment) -> None:
    billing.alert_team(db, motivo, order.id, nombre=order.nombre, email=order.email, concepto=order.concepto,
                       monto=pago.monto_centavos, moneda=pago.moneda, referencia=pago.referencia)


async def provision(db: AsyncSession, order: Order, pago: OrderPayment) -> None:
    now = datetime.now(UTC)
    hoy = billing.hoy()
    tag = order.id.hex

    user = await db.scalar(select(ClientUser).where(ClientUser.email == order.email).with_for_update())
    if user is None:
        client = Client(id=uuid.uuid4(), mc_client_id=f"web-{tag[:16]}", nombre=order.empresa or order.nombre)
        db.add(client)
        await db.flush()
        user = ClientUser(id=uuid.uuid4(), client_id=client.id, email=order.email, nombre=order.nombre)
        db.add(user)
        await db.flush()
    else:
        client = await db.get(Client, user.client_id)
        if user.estado == "desactivado":
            user.estado = "activo" if user.password_hash else "invitado"
        if client is not None and not client.activo:
            client.activo = True

    svc = Service(
        id=uuid.uuid4(), client_id=client.id, mc_service_id=f"web-{tag}", nombre=order.concepto,
        servicio_slug=order.servicio_slug, descripcion=order.descripcion, etapa="diagnostico", avance=5,
    )
    db.add(svc)
    await db.flush()

    anticipo_total = order.anticipo_centavos == order.total_centavos
    anticipo = Charge(
        id=uuid.uuid4(), client_id=client.id, service_id=svc.id, mc_charge_id=charge_ref(order, "anticipo"),
        concepto=order.concepto if anticipo_total else f"Anticipo: {order.concepto}",
        monto_centavos=order.anticipo_centavos, moneda=order.moneda, emitido_en=hoy,
        estado="pagado", pagado_en=now,
    )
    db.add(anticipo)
    saldo = order.total_centavos - order.anticipo_centavos
    if saldo > 0:
        db.add(Charge(
            id=uuid.uuid4(), client_id=client.id, service_id=svc.id, mc_charge_id=charge_ref(order, "saldo"),
            concepto=f"Saldo: {order.concepto}", monto_centavos=saldo, moneda=order.moneda, emitido_en=hoy,
        ))
    await db.flush()
    # The payment also shows in the client's own history (and monthly report), tied to the paid charge.
    db.add(ClientPayment(
        id=uuid.uuid4(), client_id=client.id, charge_id=anticipo.id, proveedor=pago.proveedor,
        referencia=f"pedido-{pago.referencia}", monto_centavos=pago.monto_centavos, moneda=pago.moneda,
        estado="pagado", creado_en=now, actualizado_en=now,
    ))
    db.add(ServiceUpdate(
        id=uuid.uuid4(), client_id=client.id, service_id=svc.id, mc_update_id=f"web-{tag}-inicio",
        titulo="Recibimos tu pago y arrancamos",
        cuerpo="Tu proyecto quedó registrado. Empezamos con el diagnóstico: revisamos tu operación y te "
        "proponemos el plan de trabajo. Aquí verás cada avance.",
        publicado_en=now,
    ))

    nuevo = user.password_hash is None
    if nuevo:
        enlace = await identity.issue_link(db, user, "invitacion", send_email=False)
    else:
        enlace = f"{get_settings().portal_url.rstrip('/')}/clientes/entrar"

    order.estado, order.pagado_en, order.client_id, order.service_id = "pagado", now, client.id, svc.id
    variables = {
        "nombre": order.nombre, "email": order.email, "folio": order.folio, "concepto": order.concepto,
        "total": order.total_centavos, "pagado": pago.monto_centavos, "saldo": saldo, "moneda": order.moneda,
        "referencia": (pago.referencia or "").removeprefix("mp_pay_"), "fecha": now.isoformat(),
        "enlace": enlace, "nuevo": nuevo, "vigencia_horas": int(INVITE_TTL.total_seconds() // 3600),
    }
    outbox.enqueue(db, emails.PEDIDO_PAGADO, "order", str(order.id), {"email": order.email, "variables": variables})
    team = {k: v for k, v in variables.items() if k not in ("enlace", "referencia")}
    outbox.enqueue(db, emails.PEDIDO_PAGADO_EQUIPO, "order", str(order.id),
                   {"email": get_settings().lead_notify_to, "reply_to": order.email, "variables": team})
    identity.audit(db, "pedido_pagado", "ok", user_id=user.id, email=order.email)
