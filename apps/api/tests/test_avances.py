"""Progress agent: team notes become AI drafts that reach the client only once the team publishes them."""

import json
import uuid
from datetime import datetime
from types import SimpleNamespace
from urllib.parse import parse_qs, urlparse

import pytest
from sqlalchemy import text

from app.clientes import emails, progress_agent
from app.clientes.db import ClientesSession, scope_to_client, scope_to_sync
from app.clientes.models import Service
from app.config import get_settings
from tests.test_clientes import activate, session_headers
from tests.test_pedidos import _email, _order, _pay, _receipt


@pytest.fixture
def mock_gateway(monkeypatch):
    monkeypatch.setattr(get_settings(), "payment_provider", "mock")


@pytest.fixture
def fake_claude(monkeypatch):
    """Replaces the Claude call: the draft echoes the notes, one stage further and +20 %."""
    monkeypatch.setattr(get_settings(), "anthropic_api_key", "sk-test")
    calls = []

    async def write(svc, notes, previous):
        calls.append([n.texto for n in notes])
        nxt = progress_agent.STAGES[min(progress_agent.STAGES.index(svc.etapa) + 1, len(progress_agent.STAGES) - 1)]
        return progress_agent.Draft(titulo="Terminamos el diagnóstico", cuerpo=" ".join(n.texto for n in notes), avance=svc.avance + 20, etapa=nxt)

    monkeypatch.setattr(progress_agent, "write", write)
    return calls


async def _project(client, admin_headers) -> dict:
    email = _email()
    await _pay(client, await _order(client, admin_headers, email=email))
    token = parse_qs(urlparse((await _receipt(email))["variables"]["enlace"]).query)["token"][0]
    h = session_headers((await activate(client, token))["sesion"])
    service_id = (await client.get("/v1/clientes/resumen", headers=h)).json()["servicios"][0]["id"]
    return {"email": email, "h": h, "service": service_id}


async def _note(client, admin_headers, service: str, texto: str) -> None:
    res = await client.post(f"/admin/avances/servicios/{service}/notas", headers=admin_headers, json={"texto": texto})
    assert res.status_code == 201, res.text


async def test_draft_needs_new_notes_and_uses_them_once(client, admin_headers, mock_gateway, fake_claude):
    p = await _project(client, admin_headers)
    empty = await client.post(f"/admin/avances/servicios/{p['service']}/redactar", headers=admin_headers)
    assert empty.status_code == 409

    await _note(client, admin_headers, p["service"], "Mapeamos los 14 tipos de mensaje que recibe el negocio.")
    res = await client.post(f"/admin/avances/servicios/{p['service']}/redactar", headers=admin_headers)
    assert res.status_code == 201, res.text
    d = res.json()
    assert d["estado"] == "pendiente" and d["avance"] == 25 and d["etapa"] == "diseno"
    assert fake_claude == [["Mapeamos los 14 tipos de mensaje que recibe el negocio."]]
    again = await client.post(f"/admin/avances/servicios/{p['service']}/redactar", headers=admin_headers)
    assert again.status_code == 409  # the notes were used

    # Nothing reached the client yet.
    card = (await client.get("/v1/clientes/resumen", headers=p["h"])).json()["servicios"][0]
    assert card["avance"] == 5 and all(a["titulo"] != "Terminamos el diagnóstico" for a in card["actividad"])


async def test_publishing_updates_the_panel_and_emails_the_client(client, admin_headers, mock_gateway, fake_claude):
    p = await _project(client, admin_headers)
    await _note(client, admin_headers, p["service"], "Quedó listo el flujo de bienvenida.")
    draft = (await client.post(f"/admin/avances/servicios/{p['service']}/redactar", headers=admin_headers)).json()
    res = await client.post(f"/admin/avances/borradores/{draft['id']}/publicar", headers=admin_headers, json={
        "titulo": "Flujo de bienvenida listo", "cuerpo": "Ya diseñamos cómo saluda tu agente a cada cliente.",
        "avance": 30, "etapa": "diseno",
    })
    assert res.status_code == 200, res.text
    card = (await client.get("/v1/clientes/resumen", headers=p["h"])).json()["servicios"][0]
    assert card["avance"] == 30 and card["etapa"] == "diseno"
    assert card["actividad"][0]["titulo"] == "Flujo de bienvenida listo"
    async with ClientesSession() as db:
        sent = (await db.execute(text(
            "SELECT datos FROM outbox_events WHERE tipo = :t AND entidad_id = :i"
        ), {"t": emails.AVANCE_PUBLICADO, "i": draft["id"]})).scalars().all()
    assert [s["email"] for s in sent] == [p["email"]] and sent[0]["variables"]["avance"] == 30
    twice = await client.post(f"/admin/avances/borradores/{draft['id']}/publicar", headers=admin_headers, json={
        "titulo": "Otra vez", "cuerpo": "No debería publicarse dos veces.", "avance": 30, "etapa": "diseno",
    })
    assert twice.status_code == 409


async def test_example_accounts_stay_out_of_the_progress_list(client, admin_headers, mock_gateway, fake_claude):
    p = await _project(client, admin_headers)
    await _note(client, admin_headers, p["service"], "Quedó listo el flujo de bienvenida.")
    await client.post(f"/admin/avances/servicios/{p['service']}/redactar", headers=admin_headers)

    async def listed() -> bool:
        services = [s["id"] for s in (await client.get("/admin/avances/servicios", headers=admin_headers)).json()]
        drafts = [d["service_id"] for d in (await client.get("/admin/avances/borradores", headers=admin_headers)).json()]
        assert (p["service"] in services) == (p["service"] in drafts)  # the menu badge counts the drafts
        return p["service"] in services

    assert await listed()
    async with ClientesSession() as db:
        await db.execute(text("UPDATE clients SET es_demo = true WHERE id = (SELECT client_id FROM client_users WHERE email = :e)"), {"e": p["email"]})
        await db.commit()
    assert not await listed()


async def test_discarded_drafts_never_reach_the_client(client, admin_headers, mock_gateway, fake_claude):
    p = await _project(client, admin_headers)
    await _note(client, admin_headers, p["service"], "Probamos una idea que no funcionó.")
    draft = (await client.post(f"/admin/avances/servicios/{p['service']}/redactar", headers=admin_headers)).json()
    assert (await client.post(f"/admin/avances/borradores/{draft['id']}/descartar", headers=admin_headers)).json()["estado"] == "descartado"
    pending = (await client.get("/admin/avances/borradores", headers=admin_headers)).json()
    assert draft["id"] not in [d["id"] for d in pending]


async def test_notes_and_drafts_are_invisible_to_client_sessions(client, admin_headers, mock_gateway, fake_claude):
    p = await _project(client, admin_headers)
    await _note(client, admin_headers, p["service"], "Nota interna del equipo.")
    async with ClientesSession() as db:
        await scope_to_sync(db)
        client_id = (await db.get(Service, uuid.UUID(p["service"]))).client_id
        assert await db.scalar(text("SELECT count(*) FROM progress_notes WHERE client_id = :c"), {"c": client_id}) == 1
        await db.rollback()
        await scope_to_client(db, client_id)
        seen = await db.scalar(text("SELECT count(*) FROM progress_notes"))
    assert seen == 0


async def test_scheduled_run_drafts_only_services_that_are_due(client, admin_headers, mock_gateway, fake_claude):
    recent = await _project(client, admin_headers)
    due = await _project(client, admin_headers)
    await _note(client, admin_headers, recent["service"], "Avance reciente.")
    await _note(client, admin_headers, due["service"], "Conectamos el número de WhatsApp de pruebas.")
    async with ClientesSession() as db:
        await db.execute(text("SELECT set_config('app.contexto', 'sync', true)"))
        await db.execute(text("UPDATE service_updates SET publicado_en = now() - interval '3 days' WHERE service_id = :s"), {"s": due["service"]})
        await db.commit()

    async with ClientesSession() as db:
        summary = await progress_agent.run(db)
    assert summary.startswith("borradores=")
    drafted = {d["service_id"] for d in (await client.get("/admin/avances/borradores", headers=admin_headers)).json()}
    assert due["service"] in drafted and recent["service"] not in drafted
    async with ClientesSession() as db:
        notice = await db.scalar(text("SELECT count(*) FROM outbox_events WHERE tipo = :t"), {"t": emails.AVANCES_POR_APROBAR})
    assert notice >= 1


async def test_run_without_api_key_does_nothing(monkeypatch):
    monkeypatch.setattr(get_settings(), "anthropic_api_key", "")
    async with ClientesSession() as db:
        assert await progress_agent.run(db) == "sin ANTHROPIC_API_KEY"


class _FakeClient:
    def __init__(self, response):
        async def create(**kw):
            self.kw = kw
            return response

        self.beta = SimpleNamespace(messages=SimpleNamespace(create=create))


def _svc(**kw) -> Service:
    return Service(nombre="Agente", etapa=kw.get("etapa", "desarrollo"), avance=kw.get("avance", 60))


async def test_write_never_moves_progress_backwards(monkeypatch):
    monkeypatch.setattr(get_settings(), "anthropic_api_key", "sk-test")
    body = json.dumps({"titulo": "Pruebas internas", "cuerpo": "Revisamos los mensajes de bienvenida.", "avance": 40, "etapa": "diseno"})
    fake = _FakeClient(SimpleNamespace(stop_reason="end_turn", content=[SimpleNamespace(type="text", text=body)]))
    monkeypatch.setattr(progress_agent, "_client", lambda: fake)
    note = SimpleNamespace(texto="Revisamos mensajes", creado_en=datetime(2026, 11, 2))
    d = await progress_agent.write(_svc(), [note], [])
    assert d.avance == 60 and d.etapa == "desarrollo"
    assert fake.kw["output_config"]["format"]["type"] == "json_schema" and fake.kw["fallbacks"] == "default"
    assert "<notas_del_equipo>" in fake.kw["messages"][0]["content"]


async def test_write_treats_a_refusal_as_unavailable(monkeypatch):
    monkeypatch.setattr(get_settings(), "anthropic_api_key", "sk-test")
    fake = _FakeClient(SimpleNamespace(stop_reason="refusal", content=[]))
    monkeypatch.setattr(progress_agent, "_client", lambda: fake)
    note = SimpleNamespace(texto="x", creado_en=datetime(2026, 11, 2))
    with pytest.raises(progress_agent.AgentUnavailable):
        await progress_agent.write(_svc(), [note], [])
