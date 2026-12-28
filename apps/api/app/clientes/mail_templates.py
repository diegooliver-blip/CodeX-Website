"""Branded HTML emails of the client portal (CODEX v4 palette), each with a plain-text twin.

Table layout with inline styles so Gmail, Outlook and phones render it the same. Web fonts don't load in
mail clients, so the type falls back to Arial. Every value that comes from data is HTML-escaped.
"""

from dataclasses import dataclass
from datetime import datetime
from html import escape

from app.config import get_settings

INK, NAVY, SLATE, MIST, EMBER, LINE = "#000209", "#03144F", "#3D404B", "#EAE9E6", "#FF6B15", "#DCDBD7"
FONT = "Arial, Helvetica, sans-serif"
CONTACT = {"email": "codexai.consulting@gmail.com", "phone": "+52 833 137 5723", "whatsapp": "https://wa.me/528331375723"}


@dataclass(frozen=True)
class Mail:
    subject: str
    html: str
    text: str


def money(centavos: int, moneda: str = "MXN") -> str:
    return f"${centavos / 100:,.2f} {moneda}"


def _base() -> str:
    return get_settings().portal_url.rstrip("/")


def _button(label: str, href: str) -> str:
    return (
        f'<table role="presentation" cellpadding="0" cellspacing="0" border="0" style="margin:28px 0 8px">'
        f'<tr><td style="border-radius:999px;background:{EMBER}">'
        f'<a href="{escape(href)}" style="display:inline-block;padding:15px 30px;font:bold 16px {FONT};'
        f'color:{INK};text-decoration:none;border-radius:999px">{escape(label)}</a></td></tr></table>'
    )


def _rows(rows: list[tuple[str, str]], *, strong_last: bool = False) -> str:
    out = []
    for i, (label, value) in enumerate(rows):
        last = strong_last and i == len(rows) - 1
        weight = "bold" if last else "normal"
        border = f"border-top:2px solid {INK};" if last else f"border-top:1px solid {LINE};"
        out.append(
            f'<tr><td style="{border}padding:12px 0;font:{weight} 15px {FONT};color:{SLATE}">{escape(label)}</td>'
            f'<td align="right" style="{border}padding:12px 0;font:{weight} 15px {FONT};color:{INK}">{escape(value)}</td></tr>'
        )
    return f'<table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0">{"".join(out)}</table>'


def layout(*, preheader: str, title: str, body_html: str) -> str:
    base = _base()
    return f"""<!doctype html>
<html lang="es"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<meta name="color-scheme" content="light"><title>{escape(title)}</title></head>
<body style="margin:0;padding:0;background:{MIST}">
<div style="display:none;max-height:0;overflow:hidden;opacity:0">{escape(preheader)}</div>
<table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0" style="background:{MIST}">
<tr><td align="center" style="padding:32px 16px">
  <table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0" style="max-width:600px">
    <tr><td style="padding:0 8px 20px">
      <a href="{base}"><img src="{base}/brand/codex-logo.png" width="168" height="48" alt="CODEX AI Consulting"
        style="display:block;border:0;width:168px;height:auto"></a>
    </td></tr>
    <tr><td style="background:#FFFFFF;border-radius:20px;padding:40px 36px">
      <h1 style="margin:0 0 16px;font:bold 26px/1.25 {FONT};color:{INK}">{escape(title)}</h1>
      {body_html}
    </td></tr>
    <tr><td style="height:12px;line-height:12px;font-size:0">&nbsp;</td></tr>
    <tr><td style="background:{NAVY};border-radius:20px;padding:24px 36px">
      <p style="margin:0;font:bold 15px {FONT};color:#FFFFFF">CODEX AI Consulting</p>
      <p style="margin:6px 0 0;font:14px/1.6 {FONT};color:#C9CEDF">
        ¿Dudas? Escríbenos a <a href="mailto:{CONTACT['email']}" style="color:#FFFFFF">{CONTACT['email']}</a>
        o por <a href="{CONTACT['whatsapp']}" style="color:#FFFFFF">WhatsApp {CONTACT['phone']}</a>.
      </p>
    </td></tr>
    <tr><td style="padding:18px 8px 0;font:12px/1.6 {FONT};color:{SLATE}">
      Recibes este correo porque tienes un servicio con CODEX AI Consulting.
    </td></tr>
  </table>
</td></tr></table></body></html>"""


def _p(text: str) -> str:
    return f'<p style="margin:0 0 14px;font:16px/1.6 {FONT};color:{SLATE}">{text}</p>'


def _text_footer() -> str:
    return f"\n\n--\nCODEX AI Consulting\n{CONTACT['email']}\nWhatsApp {CONTACT['phone']}"


# ---------- receipt + access (order paid) ----------
def order_paid(d: dict) -> Mail:
    """`d`: nombre, folio, concepto, total, pagado, saldo (centavos), moneda, referencia, fecha (iso), enlace, nuevo."""
    moneda = d.get("moneda", "MXN")
    fecha = datetime.fromisoformat(d["fecha"]).strftime("%d/%m/%Y")
    rows = [
        ("Folio", f"CDX-{int(d['folio']):05d}"),
        ("Fecha", fecha),
        ("Servicio", d["concepto"]),
        ("Total del proyecto", money(d["total"], moneda)),
        ("Pagado hoy", money(d["pagado"], moneda)),
    ]
    if d.get("referencia"):
        rows.insert(2, ("Referencia de pago", d["referencia"]))
    rows.append(("Saldo pendiente", money(d["saldo"], moneda)))
    nuevo = bool(d.get("nuevo"))
    cta = "Crear mi contraseña" if nuevo else "Entrar a mi panel"
    acceso = (
        f"Tu usuario es <strong style=\"color:{INK}\">{escape(d['email'])}</strong>. Con el botón creas tu contraseña "
        "y entras directo a tu panel, donde verás el avance de tu proyecto, tus pagos y podrás pedir una reunión. "
        f"El enlace vale {int(d.get('vigencia_horas', 72))} horas."
        if nuevo
        else "Ya agregamos este servicio a tu panel. Entra con tu correo y tu contraseña de siempre."
    )
    body = (
        _p(f"Hola {escape(d['nombre'].split(' ')[0])}, recibimos tu pago. Gracias por confiar en CODEX: tu proyecto ya está en marcha "
           "y empezamos con el diagnóstico.")
        + f'<h2 style="margin:28px 0 4px;font:bold 17px {FONT};color:{NAVY}">Comprobante de pago</h2>'
        + _rows(rows, strong_last=True)
        + f'<h2 style="margin:32px 0 8px;font:bold 17px {FONT};color:{NAVY}">Tu acceso al panel</h2>'
        + _p(acceso)
        + _button(cta, d["enlace"])
        + f'<p style="margin:14px 0 0;font:13px/1.6 {FONT};color:{SLATE}">Si el botón no abre, copia este enlace en tu '
        f'navegador:<br><a href="{escape(d["enlace"])}" style="color:{NAVY};word-break:break-all">{escape(d["enlace"])}</a></p>'
    )
    text_rows = "\n".join(f"{label}: {value}" for label, value in rows)
    text = (
        f"Hola {d['nombre']}, recibimos tu pago. Tu proyecto ya está en marcha.\n\nCOMPROBANTE\n{text_rows}\n\n"
        f"Tu acceso al panel ({d['email']}):\n{cta}: {d['enlace']}" + _text_footer()
    )
    return Mail(
        subject=f"Pago recibido: {d['concepto']} (CDX-{int(d['folio']):05d})",
        html=layout(preheader=f"Pagaste {money(d['pagado'], moneda)}. Crea tu acceso al panel.", title="Pago recibido", body_html=body),
        text=text,
    )


def owner_order_paid(d: dict) -> Mail:
    rows = [("Cliente", f"{d['nombre']} <{d['email']}>"), ("Servicio", d["concepto"]),
            ("Pagado", money(d["pagado"], d.get("moneda", "MXN"))), ("Saldo", money(d["saldo"], d.get("moneda", "MXN")))]
    body = _p("Un cliente pagó su pedido. Ya tiene cuenta, servicio y cargos en el portal.") + _rows(rows)
    return Mail(
        subject=f"Pedido pagado: {d['nombre']} ({money(d['pagado'], d.get('moneda', 'MXN'))})",
        html=layout(preheader="Nuevo pedido pagado", title="Pedido pagado", body_html=body),
        text="Pedido pagado.\n" + "\n".join(f"{a}: {b}" for a, b in rows),
    )


ALERTA = {
    "duplicado": ("Pago duplicado", "Un cliente pagó dos veces lo mismo. El segundo pago entró a Mercado Pago: devuélvelo desde ahí."),
    "cancelado": ("Pago de un pedido cancelado", "Entró un pago de un pedido que ya habías cancelado. No se creó la cuenta: devuélvelo o crea un pedido nuevo."),
    "reembolso": ("Pago devuelto", "Mercado Pago devolvió este pago (reembolso o contracargo). El cargo volvió a quedar pendiente si no tenía otro pago."),
}


def payment_alert(d: dict) -> Mail:
    """Money the team has to look at. `d`: motivo, nombre, email, concepto, monto (centavos), moneda, referencia."""
    title, intro = ALERTA[d["motivo"]]
    monto = money(d["monto"], d.get("moneda", "MXN"))
    rows = [("Cliente", f"{d['nombre']} <{d['email']}>"), ("Concepto", d["concepto"]), ("Monto", monto),
            ("Referencia de Mercado Pago", d["referencia"])]
    return Mail(
        subject=f"{title}: {d['nombre']} ({monto})",
        html=layout(preheader=intro, title=title, body_html=_p(intro) + _rows(rows)),
        text=intro + "\n" + "\n".join(f"{a}: {b}" for a, b in rows),
    )


# ---------- identity links ----------
def access_link(tipo: str, d: dict) -> Mail:
    """Invitation or password reset. `d`: nombre, enlace, vigencia_horas."""
    horas = int(d.get("vigencia_horas", 72))
    if tipo == "invitacion":
        subject, title, cta = "Tu acceso al panel de CODEX", "Bienvenido a tu panel", "Crear mi contraseña"
        intro = "Ya tienes acceso al panel de clientes de CODEX. Crea tu contraseña para entrar."
    else:
        subject, title, cta = "Restablece tu contraseña de CODEX", "Restablece tu contraseña", "Elegir nueva contraseña"
        intro = "Pediste cambiar tu contraseña. Si no fuiste tú, ignora este correo: tu cuenta sigue igual."
    body = _p(f"Hola {escape(d['nombre'])}. {intro}") + _button(cta, d["enlace"]) + _p(f"El enlace vale {horas} horas.")
    return Mail(subject=subject, html=layout(preheader=intro, title=title, body_html=body),
                text=f"Hola {d['nombre']}. {intro}\n\n{cta}: {d['enlace']}\n(vale {horas} horas)" + _text_footer())


def password_changed(d: dict) -> Mail:
    intro = "Tu contraseña del panel de CODEX se cambió. Si no fuiste tú, escríbenos de inmediato."
    body = _p(f"Hola {escape(d.get('nombre', ''))}. {intro}")
    return Mail(subject="Tu contraseña de CODEX cambió", html=layout(preheader=intro, title="Contraseña cambiada", body_html=body),
                text=intro + _text_footer())


# ---------- meetings ----------
MODALIDAD = {"videollamada": "Videollamada", "llamada": "Llamada telefónica", "presencial": "Presencial"}


def _slots(horarios: list[str]) -> list[str]:
    from app.clientes.billing import TZ

    out = []
    for h in horarios:
        dt = datetime.fromisoformat(h).astimezone(TZ)
        out.append(dt.strftime("%d/%m/%Y, %H:%M h"))
    return out


def meeting_requested_client(d: dict) -> Mail:
    """`d`: nombre, servicio, modalidad, horarios (iso), motivo."""
    slots = _slots(d["horarios"])
    rows = [("Modalidad", MODALIDAD.get(d["modalidad"], d["modalidad"]))] + [(f"Opción {i}", s) for i, s in enumerate(slots, 1)]
    if d.get("servicio"):
        rows.insert(0, ("Proyecto", d["servicio"]))
    intro = "Recibimos tu solicitud de reunión. Te confirmamos el horario por correo en menos de un día hábil."
    body = _p(f"Hola {escape(d['nombre'].split(' ')[0])}. {intro}") + _rows(rows) + _p("") + _p(f"Motivo: {escape(d['motivo'])}")
    return Mail(
        subject="Recibimos tu solicitud de reunión",
        html=layout(preheader=intro, title="Solicitud de reunión", body_html=body),
        text=f"Hola {d['nombre']}. {intro}\n\n" + "\n".join(f"{a}: {b}" for a, b in rows) + f"\nMotivo: {d['motivo']}" + _text_footer(),
    )


def meeting_requested_team(d: dict) -> Mail:
    slots = _slots(d["horarios"])
    rows = [("Cliente", f"{d['nombre']} <{d['email']}>"), ("Empresa", d.get("empresa", "")),
            ("Proyecto", d.get("servicio") or "General"), ("Modalidad", MODALIDAD.get(d["modalidad"], d["modalidad"]))]
    rows += [(f"Opción {i}", s) for i, s in enumerate(slots, 1)]
    body = _p("Un cliente pidió una reunión desde su panel. Respóndele este correo para confirmar el horario.") + _rows(rows)
    body += _p("") + _p(f"Motivo: {escape(d['motivo'])}")
    return Mail(
        subject=f"Reunión solicitada: {d['nombre']} ({slots[0]})",
        html=layout(preheader="Nueva solicitud de reunión", title="Reunión solicitada", body_html=body),
        text="Reunión solicitada.\n" + "\n".join(f"{a}: {b}" for a, b in rows) + f"\nMotivo: {d['motivo']}",
    )


# ---------- progress updates ----------
def drafts_to_review(d: dict) -> Mail:
    """`d`: borradores [{servicio, cliente, titulo}], enlace."""
    items = d["borradores"]
    rows = [(f"{b['cliente']}: {b['servicio']}", b["titulo"]) for b in items]
    n = len(items)
    intro = f"El agente redactó {n} {'avance' if n == 1 else 'avances'} con las notas del equipo. Revísalos antes de que los vea el cliente."
    body = _p(intro) + _rows(rows) + _button("Revisar avances", d["enlace"])
    return Mail(
        subject=f"{n} {'avance' if n == 1 else 'avances'} por aprobar",
        html=layout(preheader=intro, title="Avances por aprobar", body_html=body),
        text=intro + "\n\n" + "\n".join(f"{a}: {b}" for a, b in rows) + f"\n\n{d['enlace']}",
    )


def progress_published(d: dict) -> Mail:
    """`d`: nombre, servicio, titulo, cuerpo, avance, etapa (label), enlace."""
    intro = f"Hay un avance nuevo en {d['servicio']}."
    bar = (
        f'<table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0" style="margin:22px 0 6px">'
        f'<tr><td style="font:13px {FONT};color:{SLATE}">{escape(d["etapa"])}</td>'
        f'<td align="right" style="font:bold 15px {FONT};color:{INK}">{int(d["avance"])}%</td></tr>'
        f'<tr><td colspan="2" style="padding-top:8px"><table role="presentation" width="100%" cellpadding="0" cellspacing="0" '
        f'border="0" style="background:{MIST};border-radius:999px"><tr><td width="{max(1, int(d["avance"]))}%" '
        f'style="background:{NAVY};height:10px;border-radius:999px;font-size:0;line-height:0">&nbsp;</td>'
        f'<td style="font-size:0;line-height:0">&nbsp;</td></tr></table></td></tr></table>'
    )
    body = (
        _p(f"Hola {escape(d['nombre'].split(' ')[0])}. {escape(intro)}")
        + f'<h2 style="margin:22px 0 8px;font:bold 19px/1.35 {FONT};color:{NAVY}">{escape(d["titulo"])}</h2>'
        + _p(escape(d["cuerpo"]).replace("\n", "<br>"))
        + bar
        + _button("Ver mi proyecto", d["enlace"])
    )
    return Mail(
        subject=f"Avance de tu proyecto: {d['titulo']}",
        html=layout(preheader=d["titulo"], title="Avance de tu proyecto", body_html=body),
        text=f"Hola {d['nombre']}. {intro}\n\n{d['titulo']}\n{d['cuerpo']}\n\n{d['etapa']}: {d['avance']}%\n{d['enlace']}" + _text_footer(),
    )
