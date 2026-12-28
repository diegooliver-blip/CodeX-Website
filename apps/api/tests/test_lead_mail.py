"""Owner notification for web leads: message content, what Resend receives, and skipped (not faked) without its settings."""

import json
from types import SimpleNamespace

import httpx
import pytest

from app.clientes import emails
from app.config import get_settings
from app.services import lead_mail
from app.services.outbox import Skip


def test_message_reaches_owner_and_replies_go_to_the_lead():
    d = {"name": "Ana López", "email": "ana@example.com", "phone": "833 000 0000", "message": "Quiero un agente", "source": "contacto", "company": ""}
    msg = lead_mail.build_message(d, sender="codex@example.com", to="dueno@example.com")
    assert msg["To"] == "dueno@example.com"
    assert msg["Reply-To"] == "ana@example.com"
    assert "Ana López" in msg["Subject"] and "Formulario de contacto" in msg["Subject"]
    body = msg.get_content()
    assert "Quiero un agente" in body and "833 000 0000" in body
    assert "Empresa" not in body  # empty fields are left out


async def test_without_resend_settings_the_event_is_skipped(monkeypatch):
    monkeypatch.setattr(get_settings(), "resend_api_key", "")
    with pytest.raises(Skip):
        await lead_mail.deliver(SimpleNamespace(id=1, datos={"name": "A", "email": "a@example.com"}))


@pytest.fixture
def resend(monkeypatch):
    """Answers for the Resend API and records what it was asked to send."""
    monkeypatch.setattr(get_settings(), "resend_api_key", "re_test")
    monkeypatch.setattr(get_settings(), "mail_from", "hola@mail.example.com")
    state = SimpleNamespace(status=200, requests=[])

    def answer(request: httpx.Request) -> httpx.Response:
        state.requests.append(request)
        return httpx.Response(state.status, json={"id": "1"} if state.status == 200 else {"name": "validation_error"})

    real = httpx.AsyncClient
    monkeypatch.setattr(lead_mail.httpx, "AsyncClient", lambda **kw: real(transport=httpx.MockTransport(answer), **kw))
    return state


async def test_client_email_is_sent_once_per_event_and_replies_reach_the_team(resend):
    ev = SimpleNamespace(id=9, tipo=emails.RESTABLECER, datos={"email": "cliente@example.com", "variables": {
        "nombre": "Ana", "enlace": "https://example.com/r?token=abc"}})
    await emails.deliver(ev)
    await emails.deliver(ev)
    first, retry = resend.requests
    assert str(first.url) == "https://api.resend.com/emails" and first.headers["authorization"] == "Bearer re_test"
    # Resend drops the retry only if both the key and the content match.
    assert first.headers["idempotency-key"] == retry.headers["idempotency-key"] and first.content == retry.content
    sent = json.loads(first.content)
    assert sent["to"] == ["cliente@example.com"] and "hola@mail.example.com" in sent["from"]
    assert sent["reply_to"] == get_settings().lead_notify_to
    assert "token=abc" in sent["html"] and "token=abc" in sent["text"]


async def test_a_rejected_email_raises_so_the_outbox_retries_it(resend):
    resend.status = 403
    lead = SimpleNamespace(id=3, tipo=lead_mail.EVENT, datos={"name": "Ana", "email": "ana@example.com", "source": "contacto"})
    with pytest.raises(RuntimeError, match="403"):
        await lead_mail.deliver(lead)


async def test_lead_queues_the_owner_email(client):
    from sqlalchemy import select

    from app.db import SessionLocal
    from app.models import OutboxEvent

    res = await client.post("/leads", json={"name": "Correo Dueño", "email": "dueno-aviso@example.com", "message": "hola"})
    async with SessionLocal() as s:
        ev = await s.scalar(select(OutboxEvent).where(OutboxEvent.tipo == lead_mail.EVENT, OutboxEvent.entidad_id == res.json()["id"]))
    assert ev is not None and ev.datos["email"] == "dueno-aviso@example.com" and ev.datos["message"] == "hola"
