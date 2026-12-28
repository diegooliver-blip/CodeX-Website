"""Emails every new web lead to the owner's inbox through Resend.

Runs only from the outbox worker (`lead_notificar`), so a mail outage is retried instead of losing the lead.
Without `RESEND_API_KEY` and `MAIL_FROM` the event is closed as skipped: nothing is ever reported as sent when it wasn't.
"""

from email.message import EmailMessage
from email.utils import formataddr

import httpx

from app.config import get_settings
from app.services.outbox import Skip

EVENT = "lead_notificar"

SOURCES = {"contacto": "Formulario de contacto", "academia": "Academia", "chat": "Asistente", "portal": "Portal de clientes"}
FIELDS = [
    ("name", "Nombre"),
    ("email", "Correo"),
    ("phone", "Teléfono"),
    ("company", "Empresa"),
    ("service", "Servicio de interés"),
    ("course_slug", "Curso"),
    ("message", "Mensaje"),
]


def build_message(d: dict, *, sender: str, to: str) -> EmailMessage:
    origin = SOURCES.get(d.get("source", ""), d.get("source", "web"))
    msg = EmailMessage()
    msg["Subject"] = f"Nuevo contacto en la web: {d.get('name', '')} ({origin})"
    msg["From"] = formataddr(("CODEX web", sender))
    msg["To"] = to
    msg["Reply-To"] = d["email"]  # answering the notification writes straight to the lead
    lines = [f"{label}: {d[key]}" for key, label in FIELDS if d.get(key)]
    msg.set_content(f"Llegó un formulario desde {origin}.\n\n" + "\n".join(lines) + "\n\nResponde este correo para escribirle.")
    return msg


def require_config() -> None:
    s = get_settings()
    if not (s.resend_api_key and s.mail_from):
        raise Skip("RESEND_API_KEY o MAIL_FROM sin configurar")


async def send(msg: EmailMessage, *, key: str) -> None:
    """`key` is stable per outbox event, so a retry within 24 h can't deliver the same email twice."""
    html = msg.get_body(("html",))
    payload = {
        "from": msg["From"], "to": [msg["To"]], "reply_to": msg["Reply-To"], "subject": msg["Subject"],
        "text": msg.get_body(("plain",)).get_content(),
    }
    if html is not None:
        payload["html"] = html.get_content()
    headers = {"Authorization": f"Bearer {get_settings().resend_api_key}", "Idempotency-Key": key}
    async with httpx.AsyncClient(timeout=15) as http:
        res = await http.post("https://api.resend.com/emails", json=payload, headers=headers)
    if res.is_error:
        raise RuntimeError(f"Resend {res.status_code}: {res.text[:300]}")


async def deliver(event) -> None:
    require_config()
    s = get_settings()
    # Leads and portal interest live in different databases, so their ids can repeat: the type keeps keys apart.
    await send(build_message(event.datos, sender=s.mail_from, to=s.lead_notify_to), key=f"{event.tipo}-{event.id}")
