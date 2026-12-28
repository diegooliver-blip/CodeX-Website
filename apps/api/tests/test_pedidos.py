"""Orders: a quote with a payment link; paying the down payment provisions the client, its access and the receipt."""

import uuid
from urllib.parse import parse_qs, urlparse

import pytest
from sqlalchemy import text

from app.clientes import emails
from app.clientes.db import ClientesSession
from app.config import get_settings
from tests.test_clientes import activate, session_headers


@pytest.fixture
def mock_gateway(monkeypatch):
    monkeypatch.setattr(get_settings(), "payment_provider", "mock")


def _email() -> str:
    return f"pedido-{uuid.uuid4().hex[:8]}@example.com"


async def _order(client, admin_headers, *, email: str, total: int = 4_000_000, anticipo: int = 2_000_000, **extra) -> dict:
    res = await client.post("/admin/pedidos", headers=admin_headers, json={
        "email": email, "nombre": "Mariana Ruiz", "empresa": "Comercial Norte", "servicio_slug": extra.pop("slug", ""),
        "concepto": "Agente de atención por WhatsApp", "total_centavos": total, "anticipo_centavos": anticipo, **extra,
    })
    assert res.status_code == 201, res.text
    return res.json()


def _token(order: dict) -> str:
    return order["enlace"].rsplit("/", 1)[-1]


async def _pay(client, order: dict, estado: str = "pagado") -> dict:
    tok = _token(order)
    co = await client.post(f"/v1/clientes/pedidos/{tok}/checkout", json={"captcha": "ok"})
    assert co.status_code == 201, co.text
    pago = co.json()["pago_id"]
    res = await client.post(f"/v1/clientes/pedidos/{tok}/pagos/{pago}/simular", json={"estado": estado})
    assert res.status_code == 200, res.text
    return {"pago_id": pago, **res.json()}


async def _receipt(email: str) -> dict | None:
    async with ClientesSession() as db:
        return (await db.execute(text(
            "SELECT datos FROM outbox_events WHERE tipo = :t AND datos->>'email' = :e ORDER BY id DESC LIMIT 1"
        ), {"t": emails.PEDIDO_PAGADO, "e": email})).scalar_one_or_none()


async def test_order_requires_admin_and_valid_amounts(client, admin_headers):
    body = {"email": _email(), "nombre": "Ana", "concepto": "X", "total_centavos": 100, "anticipo_centavos": 100}
    assert (await client.post("/admin/pedidos", json=body)).status_code == 401
    bad = await client.post("/admin/pedidos", headers=admin_headers, json=body | {"anticipo_centavos": 200})
    assert bad.status_code == 422
    unknown = await client.post("/admin/pedidos", headers=admin_headers, json=body | {"servicio_slug": "no-existe"})
    assert unknown.status_code == 422


async def test_idempotency_key_returns_the_same_order(client, admin_headers):
    body = {"email": _email(), "nombre": "Ana López", "concepto": "Diagnóstico", "total_centavos": 500_000, "anticipo_centavos": 500_000}
    h = admin_headers | {"Idempotency-Key": f"k-{uuid.uuid4().hex}"}
    a = await client.post("/admin/pedidos", headers=h, json=body)
    b = await client.post("/admin/pedidos", headers=h, json=body)
    assert a.status_code == 201 and b.status_code == 201 and a.json()["id"] == b.json()["id"]


async def test_public_summary_hides_contact_data(client, admin_headers):
    o = await _order(client, admin_headers, email=_email())
    res = await client.get(f"/v1/clientes/pedidos/{_token(o)}")
    assert res.status_code == 200
    body = res.json()
    assert body["nombre"] == "Mariana" and "email" not in body and body["anticipo_centavos"] == 2_000_000
    assert (await client.get("/v1/clientes/pedidos/no-existe")).status_code == 404


async def test_paid_order_provisions_client_service_charges_and_receipt(client, admin_headers, mock_gateway):
    email = _email()
    o = await _order(client, admin_headers, email=email)
    assert (await _pay(client, o))["estado"] == "pagado"

    receipt = await _receipt(email)
    v = receipt["variables"]
    assert v["nuevo"] is True and v["pagado"] == 2_000_000 and v["saldo"] == 2_000_000 and v["folio"] == o["folio"]
    token = parse_qs(urlparse(v["enlace"]).query)["token"][0]
    session = (await activate(client, token))["sesion"]
    h = session_headers(session)

    resumen = (await client.get("/v1/clientes/resumen", headers=h)).json()
    assert [s["nombre"] for s in resumen["servicios"]] == ["Agente de atención por WhatsApp"]
    assert resumen["servicios"][0]["etapa"] == "diagnostico"
    assert resumen["pendiente_centavos"] == 2_000_000
    pagos = (await client.get("/v1/clientes/pagos", headers=h)).json()
    assert sorted(c["estado"] for c in pagos["cargos"]) == ["pagado", "pendiente"]

    listed = (await client.get("/admin/pedidos", headers=admin_headers)).json()
    assert next(x for x in listed if x["id"] == o["id"])["estado"] == "pagado"
    # The link can't be paid again.
    again = await client.post(f"/v1/clientes/pedidos/{_token(o)}/checkout", json={"captcha": "ok"})
    assert again.status_code == 409


async def test_replayed_payment_provisions_once(client, admin_headers, mock_gateway):
    email = _email()
    o = await _order(client, admin_headers, email=email, total=900_000, anticipo=900_000)
    paid = await _pay(client, o)
    tok = _token(o)
    await client.post(f"/v1/clientes/pedidos/{tok}/pagos/{paid['pago_id']}/simular", json={"estado": "pagado"})
    async with ClientesSession() as db:
        await db.execute(text("SELECT set_config('app.contexto', 'sync', true)"))
        services = await db.scalar(text(
            "SELECT count(*) FROM services s JOIN client_users u ON u.client_id = s.client_id WHERE u.email = :e"
        ), {"e": email})
        receipts = await db.scalar(text(
            "SELECT count(*) FROM outbox_events WHERE tipo = :t AND datos->>'email' = :e"
        ), {"t": emails.PEDIDO_PAGADO, "e": email})
    assert services == 1 and receipts == 1
    assert (await _receipt(email))["variables"]["saldo"] == 0


async def test_existing_client_gets_the_new_service_without_a_new_account(client, admin_headers, mock_gateway):
    email = _email()
    first = await _order(client, admin_headers, email=email)
    await _pay(client, first)
    token = parse_qs(urlparse((await _receipt(email))["variables"]["enlace"]).query)["token"][0]
    h = session_headers((await activate(client, token))["sesion"])

    second = await _order(client, admin_headers, email=email, total=300_000, anticipo=300_000)
    await _pay(client, second)
    v = (await _receipt(email))["variables"]
    assert v["nuevo"] is False and v["enlace"].endswith("/clientes/entrar")
    assert len((await client.get("/v1/clientes/resumen", headers=h)).json()["servicios"]) == 2


async def test_team_can_reissue_the_access_link(client, admin_headers, mock_gateway):
    o = await _order(client, admin_headers, email=_email())
    assert (await client.post(f"/admin/pedidos/{o['id']}/acceso", headers=admin_headers)).status_code == 404  # not paid yet
    await _pay(client, o)
    res = await client.post(f"/admin/pedidos/{o['id']}/acceso", headers=admin_headers)
    assert res.status_code == 200 and res.json()["tipo"] == "invitacion"
    token = parse_qs(urlparse(res.json()["enlace"]).query)["token"][0]
    await activate(client, token)
    again = (await client.post(f"/admin/pedidos/{o['id']}/acceso", headers=admin_headers)).json()
    assert again["tipo"] == "entrar" and again["enlace"].endswith("/clientes/entrar")


async def test_failed_payment_leaves_the_order_open(client, admin_headers, mock_gateway):
    o = await _order(client, admin_headers, email=_email())
    assert (await _pay(client, o, "fallido"))["estado"] == "fallido"
    assert (await client.get(f"/v1/clientes/pedidos/{_token(o)}")).json()["estado"] == "abierto"


async def test_cancelled_order_cannot_be_paid(client, admin_headers, mock_gateway):
    o = await _order(client, admin_headers, email=_email())
    assert (await client.post(f"/admin/pedidos/{o['id']}/cancelar", headers=admin_headers)).json()["estado"] == "cancelado"
    res = await client.post(f"/v1/clientes/pedidos/{_token(o)}/checkout", json={"captcha": "ok"})
    assert res.status_code == 409


async def test_mercadopago_notice_with_a_different_amount_is_rejected(client, admin_headers, monkeypatch, mock_gateway):
    from app.clientes import billing

    o = await _order(client, admin_headers, email=_email())
    co = await client.post(f"/v1/clientes/pedidos/{_token(o)}/checkout", json={"captcha": "ok"})
    pago = co.json()["pago_id"]
    monkeypatch.setattr(get_settings(), "payment_provider", "mercadopago")
    monkeypatch.setattr(get_settings(), "mercadopago_access_token", "TEST-token")

    async def fake_mp(method, path, **kw):
        return {"status": "approved", "external_reference": f"pedido:{pago}", "transaction_amount": 1.0, "currency_id": "MXN"}

    monkeypatch.setattr(billing, "_mp_request", fake_mp)
    res = await client.post("/v1/clientes/pagos/webhook/mercadopago", json={"type": "payment", "data": {"id": "123"}})
    assert res.status_code == 400
    assert (await client.get(f"/v1/clientes/pedidos/{_token(o)}")).json()["estado"] == "abierto"


async def test_mercadopago_notice_provisions_the_order(client, admin_headers, monkeypatch, mock_gateway):
    from app.clientes import billing

    email = _email()
    o = await _order(client, admin_headers, email=email)
    pago = (await client.post(f"/v1/clientes/pedidos/{_token(o)}/checkout", json={"captcha": "ok"})).json()["pago_id"]
    monkeypatch.setattr(get_settings(), "payment_provider", "mercadopago")
    monkeypatch.setattr(get_settings(), "mercadopago_access_token", "TEST-token")

    async def fake_mp(method, path, **kw):
        return {"status": "approved", "external_reference": f"pedido:{pago}", "transaction_amount": 20000.0, "currency_id": "MXN"}

    monkeypatch.setattr(billing, "_mp_request", fake_mp)
    res = await client.post("/v1/clientes/pagos/webhook/mercadopago", json={"type": "payment", "data": {"id": "987"}})
    assert res.status_code == 200 and res.json()["estado"] == "pagado", res.text
    assert (await _receipt(email))["variables"]["referencia"] == "987"


async def _alerts(entidad_id: str) -> list[dict]:
    async with ClientesSession() as db:
        rows = await db.execute(text(
            "SELECT datos FROM outbox_events WHERE tipo = :t AND entidad_id = :i ORDER BY id"
        ), {"t": emails.PAGO_POR_REVISAR, "i": entidad_id})
        return [d["variables"] for d in rows.scalars()]


def _gateway(monkeypatch, pagos: dict):
    """Mercado Pago with `pagos`: notice id -> (reference, status, amount)."""
    from app.clientes import billing

    monkeypatch.setattr(get_settings(), "payment_provider", "mercadopago")
    monkeypatch.setattr(get_settings(), "mercadopago_access_token", "TEST-token")

    async def fake_mp(method, path, **kw):
        ref, status, monto = pagos[path.rsplit("/", 1)[-1]]
        return {"status": status, "external_reference": ref, "transaction_amount": monto, "currency_id": "MXN"}

    monkeypatch.setattr(billing, "_mp_request", fake_mp)


async def _notice(client, data_id: str) -> dict:
    res = await client.post("/v1/clientes/pagos/webhook/mercadopago", json={"type": "payment", "data": {"id": data_id}})
    assert res.status_code == 200, res.text
    return res.json()


async def test_refunded_down_payment_is_no_longer_shown_as_paid(client, admin_headers, monkeypatch, mock_gateway):
    email = _email()
    o = await _order(client, admin_headers, email=email)
    pago = (await client.post(f"/v1/clientes/pedidos/{_token(o)}/checkout", json={"captcha": "ok"})).json()["pago_id"]
    n = uuid.uuid4().hex
    pagos = {n: (f"pedido:{pago}", "approved", 20000.0)}
    _gateway(monkeypatch, pagos)
    await _notice(client, n)
    token = parse_qs(urlparse((await _receipt(email))["variables"]["enlace"]).query)["token"][0]
    h = session_headers((await activate(client, token))["sesion"])

    pagos[n] = (f"pedido:{pago}", "refunded", 20000.0)
    assert (await _notice(client, n))["estado"] == "reembolsado"
    await _notice(client, n)  # replay
    card = (await client.get("/v1/clientes/resumen", headers=h)).json()["servicios"][0]["pagos"]
    assert card["pagado_centavos"] == 0 and card["pendiente_centavos"] == 4_000_000
    assert [a["motivo"] for a in await _alerts(o["id"])] == ["reembolso"]


async def _cobros(client, admin_headers, order_id: str) -> dict:
    rows = (await client.get("/admin/pedidos", headers=admin_headers)).json()
    return {c["clave"]: c for c in next(r for r in rows if r["id"] == order_id)["cobros"]}


async def test_order_list_reports_what_is_collected_today(client, admin_headers, monkeypatch, mock_gateway):
    email = _email()
    o = await _order(client, admin_headers, email=email)
    assert await _cobros(client, admin_headers, o["id"]) == {}  # nothing to collect until it is paid
    pago = (await client.post(f"/v1/clientes/pedidos/{_token(o)}/checkout", json={"captcha": "ok"})).json()["pago_id"]
    n = uuid.uuid4().hex
    pagos = {n: (f"pedido:{pago}", "approved", 20000.0)}
    _gateway(monkeypatch, pagos)
    await _notice(client, n)
    c = await _cobros(client, admin_headers, o["id"])
    assert (c["anticipo"]["estado"], c["saldo"]["estado"]) == ("pagado", "pendiente")
    assert c["anticipo"]["pagado_en"] and c["saldo"]["pagado_en"] is None
    assert c["anticipo"]["monto_centavos"] == c["saldo"]["monto_centavos"] == 2_000_000

    # The client pays the balance from the panel.
    token = parse_qs(urlparse((await _receipt(email))["variables"]["enlace"]).query)["token"][0]
    h = session_headers((await activate(client, token))["sesion"])
    monkeypatch.setattr(get_settings(), "payment_provider", "mock")
    saldo = (await client.get("/v1/clientes/resumen", headers=h)).json()["servicios"][0]["pagos"]["cargo_pendiente"]
    co = (await client.post(f"/v1/clientes/pagos/{saldo}/checkout", headers=h)).json()
    await client.post(f"/v1/clientes/pagos/simular/{parse_qs(urlparse(co['url']).query)['pago'][0]}", headers=h, json={"estado": "pagado"})
    c = await _cobros(client, admin_headers, o["id"])
    assert c["saldo"]["estado"] == "pagado" and c["saldo"]["pagado_en"]

    # Refunding the down payment: the order stays "pagado", its charge does not.
    _gateway(monkeypatch, pagos | {n: (f"pedido:{pago}", "refunded", 20000.0)})
    await _notice(client, n)
    c = await _cobros(client, admin_headers, o["id"])
    assert (c["anticipo"]["estado"], c["anticipo"]["pagado_en"]) == ("pendiente", None)
    assert c["saldo"]["estado"] == "pagado"


async def test_order_paid_in_full_has_a_single_charge(client, admin_headers, mock_gateway):
    o = await _order(client, admin_headers, email=_email(), total=1000, anticipo=1000)
    await _pay(client, o)
    assert list(await _cobros(client, admin_headers, o["id"])) == ["anticipo"]


async def test_second_payment_of_an_order_alerts_the_team_once(client, admin_headers, monkeypatch, mock_gateway):
    o = await _order(client, admin_headers, email=_email())
    a, b = [(await client.post(f"/v1/clientes/pedidos/{_token(o)}/checkout", json={"captcha": "ok"})).json()["pago_id"] for _ in range(2)]
    n1, n2 = uuid.uuid4().hex, uuid.uuid4().hex
    pagos = {n1: (f"pedido:{a}", "approved", 20000.0), n2: (f"pedido:{b}", "approved", 20000.0)}
    _gateway(monkeypatch, pagos)
    for n in (n1, n2, n2):
        await _notice(client, n)
    alerts = await _alerts(o["id"])
    assert [x["motivo"] for x in alerts] == ["duplicado"] and alerts[0]["referencia"] == n2

    # Refunding the extra payment must not touch the one that counts.
    pagos[n2] = (f"pedido:{b}", "refunded", 20000.0)
    await _notice(client, n2)
    async with ClientesSession() as db:
        await db.execute(text("SELECT set_config('app.contexto', 'sync', true)"))
        estado = await db.scalar(text("SELECT estado FROM charges WHERE mc_charge_id = :c"), {"c": f"web-{uuid.UUID(o['id']).hex}-anticipo"})
    assert estado == "pagado"


async def test_payment_after_cancelling_alerts_the_team(client, admin_headers, monkeypatch, mock_gateway):
    email = _email()
    o = await _order(client, admin_headers, email=email)
    pago = (await client.post(f"/v1/clientes/pedidos/{_token(o)}/checkout", json={"captcha": "ok"})).json()["pago_id"]
    await client.post(f"/admin/pedidos/{o['id']}/cancelar", headers=admin_headers)
    n = uuid.uuid4().hex
    _gateway(monkeypatch, {n: (f"pedido:{pago}", "approved", 20000.0)})
    await _notice(client, n)
    assert [a["motivo"] for a in await _alerts(o["id"])] == ["cancelado"]
    assert await _receipt(email) is None  # no account, no receipt


async def test_balance_paid_twice_alerts_the_team(client, admin_headers, monkeypatch, mock_gateway):
    email = _email()
    await _pay(client, await _order(client, admin_headers, email=email))
    token = parse_qs(urlparse((await _receipt(email))["variables"]["enlace"]).query)["token"][0]
    h = session_headers((await activate(client, token))["sesion"])
    cargo = (await client.get("/v1/clientes/resumen", headers=h)).json()["servicios"][0]["pagos"]["cargo_pendiente"]
    urls = [(await client.post(f"/v1/clientes/pagos/{cargo}/checkout", headers=h)).json()["url"] for _ in range(2)]
    a, b = [parse_qs(urlparse(u).query)["pago"][0] for u in urls]
    n1, n2 = uuid.uuid4().hex, uuid.uuid4().hex
    pagos = {n1: (f"clientes:{a}", "approved", 20000.0), n2: (f"clientes:{b}", "approved", 20000.0)}
    _gateway(monkeypatch, pagos)
    await _notice(client, n1)
    await _notice(client, n2)
    assert [x["motivo"] for x in await _alerts(cargo)] == ["duplicado"]

    # Refunding the duplicate leaves the balance paid.
    pagos[n2] = (f"clientes:{b}", "refunded", 20000.0)
    await _notice(client, n2)
    assert (await client.get("/v1/clientes/resumen", headers=h)).json()["servicios"][0]["pagos"]["pendiente_centavos"] == 0


def test_payment_alert_email_renders_for_every_reason():
    from app.clientes.mail_templates import payment_alert

    for motivo in ("duplicado", "cancelado", "reembolso"):
        mail = payment_alert({"motivo": motivo, "nombre": "<i>Ana</i>", "email": "ana@example.com", "concepto": "Agente",
                              "monto": 2_000_000, "moneda": "MXN", "referencia": "987"})
        assert "$20,000.00 MXN" in mail.text and "987" in mail.text and "<i>" not in mail.html


def test_receipt_email_is_branded_and_escaped():
    from app.clientes.mail_templates import order_paid

    mail = order_paid({
        "nombre": "<b>Ana</b>", "email": "ana@example.com", "folio": 7, "concepto": "Agente", "total": 4_000_000,
        "pagado": 2_000_000, "saldo": 2_000_000, "moneda": "MXN", "referencia": "987", "fecha": "2026-11-02T18:00:00+00:00",
        "enlace": "https://portal.test/clientes/activar?token=abc", "nuevo": True, "vigencia_horas": 72,
    })
    assert "CDX-00007" in mail.subject
    assert "&lt;b&gt;Ana&lt;/b&gt;" in mail.html and "<b>Ana</b>" not in mail.html
    assert "/brand/codex-logo.png" in mail.html and "#FF6B15" in mail.html
    assert "$20,000.00 MXN" in mail.text and "Crear mi contraseña" in mail.text
