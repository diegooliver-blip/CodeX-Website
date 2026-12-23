"""Client-portal emails, sent by the worker from the portal database's outbox.

Branded HTML (app.clientes.mail_templates) through Gmail SMTP. Without SMTP_PASSWORD the event is closed as
skipped, so nothing is ever reported as sent when it wasn't. Payloads carry one-time links, so these event
types are scrubbed after delivery (see outbox.process_batch).
"""

import asyncio
from email.message import EmailMessage
from email.utils import formataddr, make_msgid

from app.clientes import mail_templates as tpl
from app.config import get_settings
from app.services import lead_mail
from app.services.outbox import Skip

INVITACION = "cliente_invitacion"
RESTABLECER = "cliente_restablecer"
CONTRASENA_CAMBIADA = "cliente_contrasena_cambiada"
PEDIDO_PAGADO = "cliente_pedido_pagado"
PEDIDO_PAGADO_EQUIPO = "equipo_pedido_pagado"
REUNION_CLIENTE = "cliente_reunion_solicitada"
REUNION_EQUIPO = "equipo_reunion_solicitada"
AVANCES_POR_APROBAR = "equipo_avances_por_aprobar"
AVANCE_PUBLICADO = "cliente_avance_publicado"
PAGO_POR_REVISAR = "equipo_pago_por_revisar"
SECRET_TYPES = frozenset({INVITACION, RESTABLECER, PEDIDO_PAGADO})


def render(tipo: str, variables: dict) -> tpl.Mail:
    if tipo == INVITACION:
        return tpl.access_link("invitacion", variables)
    if tipo == RESTABLECER:
        return tpl.access_link("restablecer", variables)
    if tipo == CONTRASENA_CAMBIADA:
        return tpl.password_changed(variables)
    if tipo == PEDIDO_PAGADO:
        return tpl.order_paid(variables)
    if tipo == PEDIDO_PAGADO_EQUIPO:
        return tpl.owner_order_paid(variables)
    if tipo == PAGO_POR_REVISAR:
        return tpl.payment_alert(variables)
    if tipo == REUNION_CLIENTE:
        return tpl.meeting_requested_client(variables)
    if tipo == REUNION_EQUIPO:
        return tpl.meeting_requested_team(variables)
    if tipo == AVANCES_POR_APROBAR:
        return tpl.drafts_to_review(variables)
    if tipo == AVANCE_PUBLICADO:
        return tpl.progress_published(variables)
    raise ValueError(f"plantilla desconocida: {tipo}")


def build(event, *, sender: str) -> EmailMessage:
    d = event.datos
    mail = render(event.tipo, d.get("variables", {}))
    msg = EmailMessage()
    msg["Subject"] = mail.subject
    msg["From"] = formataddr(("CODEX AI Consulting", sender))
    msg["To"] = d["email"]
    # Team notices answer straight to the client (like web leads); client emails answer to the team.
    msg["Reply-To"] = d.get("reply_to") or sender
    msg["Message-ID"] = make_msgid(idstring=f"clientes-{event.tipo}-{event.id}", domain="codexaiconsulting.com")
    msg.set_content(mail.text)
    msg.add_alternative(mail.html, subtype="html")
    return msg


async def deliver(event) -> None:
    s = get_settings()
    if not (s.smtp_user and s.smtp_password):
        raise Skip("SMTP_PASSWORD no configurada")
    await asyncio.to_thread(lead_mail._send, build(event, sender=s.smtp_user))


# 'Me interesa' from the portal catalog reaches the owner's inbox the same way web leads do.
INTERES = "cliente_interes"

HANDLERS = {
    INVITACION: deliver,
    RESTABLECER: deliver,
    CONTRASENA_CAMBIADA: deliver,
    PEDIDO_PAGADO: deliver,
    PEDIDO_PAGADO_EQUIPO: deliver,
    PAGO_POR_REVISAR: deliver,
    REUNION_CLIENTE: deliver,
    REUNION_EQUIPO: deliver,
    AVANCES_POR_APROBAR: deliver,
    AVANCE_PUBLICADO: deliver,
    INTERES: lead_mail.deliver,
}
