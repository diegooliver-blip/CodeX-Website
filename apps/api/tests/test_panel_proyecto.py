"""Client panel for a project: paid vs. pending per service, the activity timeline and meeting requests."""

from datetime import UTC, datetime, timedelta
from urllib.parse import parse_qs, urlparse

import pytest
from sqlalchemy import text

from app.clientes import emails
from app.clientes.db import ClientesSession
from app.config import get_settings
from tests.test_clientes import activate, session_headers
from tests.test_pedidos import _email, _order, _pay, _receipt


@pytest.fixture
def mock_gateway(monkeypatch):
    monkeypatch.setattr(get_settings(), "payment_provider", "mock")


async def _paid_client(client, admin_headers) -> dict:
    email = _email()
    await _pay(client, await _order(client, admin_headers, email=email))
    token = parse_qs(urlparse((await _receipt(email))["variables"]["enlace"]).query)["token"][0]
    return {"email": email, "h": session_headers((await activate(client, token))["sesion"])}


async def test_service_card_shows_paid_pending_and_activity(client, admin_headers, mock_gateway):
    c = await _paid_client(client, admin_headers)
    card = (await client.get("/v1/clientes/resumen", headers=c["h"])).json()["servicios"][0]
    pagos = card["pagos"]
    assert pagos["total_centavos"] == 4_000_000 and pagos["pagado_centavos"] == 2_000_000
    assert pagos["pendiente_centavos"] == 2_000_000 and pagos["cargo_pendiente"]
    tipos = [a["tipo"] for a in card["actividad"]]
    assert "pago" in tipos and "avance" in tipos
    pago = next(a for a in card["actividad"] if a["tipo"] == "pago")
    assert pago["monto_centavos"] == 2_000_000

    # Paying the balance from the panel closes it.
    co = await client.post(f"/v1/clientes/pagos/{pagos['cargo_pendiente']}/checkout", headers=c["h"])
    pago_id = parse_qs(urlparse(co.json()["url"]).query)["pago"][0]
    await client.post(f"/v1/clientes/pagos/simular/{pago_id}", headers=c["h"], json={"estado": "pagado"})
    after = (await client.get("/v1/clientes/resumen", headers=c["h"])).json()["servicios"][0]["pagos"]
    assert after["pendiente_centavos"] == 0 and after["cargo_pendiente"] is None


def _slot(days: int = 2) -> str:
    return (datetime.now(UTC) + timedelta(days=days)).replace(microsecond=0).isoformat()


async def test_meeting_request_is_saved_and_notifies_both_sides(client, admin_headers, mock_gateway):
    c = await _paid_client(client, admin_headers)
    service_id = (await client.get("/v1/clientes/resumen", headers=c["h"])).json()["servicios"][0]["id"]
    res = await client.post("/v1/clientes/reuniones", headers=c["h"], json={
        "service_id": service_id, "motivo": "Revisar el flujo de mensajes", "modalidad": "videollamada",
        "horarios": [_slot(2), _slot(3)],
    })
    assert res.status_code == 201, res.text
    listed = (await client.get("/v1/clientes/reuniones", headers=c["h"])).json()
    assert [m["estado"] for m in listed] == ["solicitada"]
    async with ClientesSession() as db:
        tipos = (await db.execute(text(
            "SELECT tipo FROM outbox_events WHERE entidad = 'reunion' AND entidad_id = :i ORDER BY id"
        ), {"i": res.json()["id"]})).scalars().all()
    assert tipos == [emails.REUNION_CLIENTE, emails.REUNION_EQUIPO]


async def test_meeting_rejects_past_slots_and_other_clients_services(client, admin_headers, mock_gateway):
    a = await _paid_client(client, admin_headers)
    b = await _paid_client(client, admin_headers)
    past = await client.post("/v1/clientes/reuniones", headers=a["h"], json={"motivo": "Hola equipo", "horarios": [_slot(-1)]})
    assert past.status_code == 422
    b_service = (await client.get("/v1/clientes/resumen", headers=b["h"])).json()["servicios"][0]["id"]
    foreign = await client.post("/v1/clientes/reuniones", headers=a["h"], json={
        "service_id": b_service, "motivo": "Hola equipo", "horarios": [_slot()],
    })
    assert foreign.status_code == 404
    assert (await client.get("/v1/clientes/reuniones", headers=b["h"])).json() == []


def test_meeting_emails_render_in_mexico_city_time():
    from app.clientes.mail_templates import meeting_requested_client

    mail = meeting_requested_client({
        "nombre": "Ana López", "servicio": "Agente", "modalidad": "llamada",
        "horarios": ["2026-11-10T16:00:00+00:00"], "motivo": "Dudas",
    })
    assert "10/11/2026, 10:00 h" in mail.text and "Llamada telefónica" in mail.html
