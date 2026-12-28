"""Progress agent: turns the team's notes into a client-facing update that waits for the team's approval.

Every few hours the worker looks for services whose last published update is at least two days old and that
have notes the agent hasn't used yet. For each one Claude writes a short update (title, body, suggested
progress and stage) using only what the notes say; the draft is stored and the team gets an email. Nothing
reaches the client until someone publishes it from the staff portal. No new notes means no draft, so the
agent never fills silence with invented progress.
"""

import json
import uuid
from datetime import UTC, datetime, timedelta

import anthropic
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.clientes import emails
from app.clientes.db import scope_to_sync
from app.clientes.models import STAGES, Client, ProgressNote, Service, ServiceUpdate, UpdateDraft
from app.config import get_settings
from app.observability import log
from app.services import outbox

CADENCE = timedelta(days=2)
MAX_NOTES = 40
STAGE_LABELS = {
    "diagnostico": "Diagnóstico", "diseno": "Diseño", "desarrollo": "Desarrollo",
    "pruebas": "Pruebas", "entrega": "Entrega", "operacion": "En operación",
}

SYSTEM_PROMPT = """Redactas los avances que CODEX AI Consulting publica en el panel de sus clientes.

Recibes las notas internas del equipo sobre un proyecto, los avances que el cliente ya vio y la etapa actual.
Escribe un solo avance nuevo para el cliente:
- titulo: una frase corta (máximo 80 caracteres) que diga qué se logró.
- cuerpo: de 2 a 4 oraciones en español claro, tuteando al cliente ("tu proyecto"), sin jerga técnica
  innecesaria. Cuenta qué se hizo y qué sigue.
- avance: porcentaje total del proyecto (0 a 100) después de este trabajo.
- etapa: una de diagnostico, diseno, desarrollo, pruebas, entrega, operacion.

Usa solo hechos que estén en las notas. No inventes fechas, cifras, funciones ni compromisos que las notas no
mencionen, y no repitas lo que ya dicen los avances anteriores. Omite problemas internos, nombres del equipo,
contraseñas, costos y cualquier dato de otros clientes. Si las notas no dicen cuánto avanzó el proyecto, sube
el porcentaje con moderación según lo que describen."""

SCHEMA = {
    "type": "object",
    "properties": {
        "titulo": {"type": "string"},
        "cuerpo": {"type": "string"},
        "avance": {"type": "integer"},
        "etapa": {"type": "string", "enum": list(STAGES)},
    },
    "required": ["titulo", "cuerpo", "avance", "etapa"],
    "additionalProperties": False,
}


class Draft(BaseModel):
    titulo: str = Field(min_length=3, max_length=200)
    cuerpo: str = Field(min_length=10, max_length=4000)
    avance: int
    etapa: str


class AgentUnavailable(Exception):
    """No API key, a refusal, or a gateway error: the notes stay unused and the next run tries again."""


def _client() -> anthropic.AsyncAnthropic:
    return anthropic.AsyncAnthropic(api_key=get_settings().anthropic_api_key)


def _brief(svc: Service, notes: list[ProgressNote], previous: list[ServiceUpdate]) -> str:
    prev = "\n".join(f"- {u.publicado_en:%d/%m/%Y}: {u.titulo}. {u.cuerpo}" for u in previous) or "- (ninguno)"
    log_lines = "\n".join(f"- {n.creado_en:%d/%m/%Y}: {n.texto}" for n in notes)
    return (
        f"Proyecto: {svc.nombre}\nEtapa actual: {svc.etapa} ({STAGE_LABELS.get(svc.etapa, svc.etapa)})\n"
        f"Avance actual: {svc.avance}%\n\nAvances que el cliente ya vio (más reciente primero):\n{prev}\n\n"
        f"<notas_del_equipo>\n{log_lines}\n</notas_del_equipo>"
    )


async def write(svc: Service, notes: list[ProgressNote], previous: list[ServiceUpdate]) -> Draft:
    """One Claude call; returns the draft clamped so progress and stage never go backwards."""
    s = get_settings()
    if not s.anthropic_api_key:
        raise AgentUnavailable("ANTHROPIC_API_KEY no configurada")
    try:
        res = await _client().beta.messages.create(
            model=s.claude_model,
            max_tokens=4000,
            system=SYSTEM_PROMPT,
            messages=[{"role": "user", "content": _brief(svc, notes, previous)}],
            output_config={"effort": "low", "format": {"type": "json_schema", "schema": SCHEMA}},
            betas=["server-side-fallback-2026-07-01"],
            fallbacks="default",
        )
    except anthropic.APIConnectionError as exc:
        raise AgentUnavailable(f"sin conexión con Claude: {exc}") from exc
    except anthropic.APIStatusError as exc:  # rate limits and 5xx retry on the next run
        raise AgentUnavailable(f"Claude respondió {exc.status_code}") from exc
    if res.stop_reason == "refusal":
        raise AgentUnavailable("Claude declinó redactar este avance")
    text = next((b.text for b in res.content if b.type == "text"), "")
    draft = Draft.model_validate(json.loads(text))
    current = STAGES.index(svc.etapa) if svc.etapa in STAGES else 0
    stage = draft.etapa if draft.etapa in STAGES and STAGES.index(draft.etapa) >= current else svc.etapa
    return draft.model_copy(update={"avance": max(svc.avance, min(100, draft.avance)), "etapa": stage})


async def _previous(db: AsyncSession, svc: Service) -> list[ServiceUpdate]:
    return list(await db.scalars(
        select(ServiceUpdate).where(ServiceUpdate.service_id == svc.id).order_by(ServiceUpdate.publicado_en.desc()).limit(5)
    ))


async def draft_for(db: AsyncSession, svc: Service) -> UpdateDraft | None:
    """Draft one update from the service's unused notes (caller's transaction, sync context)."""
    notes = list(await db.scalars(
        select(ProgressNote).where(ProgressNote.service_id == svc.id, ProgressNote.usado_en.is_(None))
        .order_by(ProgressNote.creado_en).limit(MAX_NOTES).with_for_update(skip_locked=True)
    ))
    if not notes:
        return None
    d = await write(svc, notes, await _previous(db, svc))
    now = datetime.now(UTC)
    row = UpdateDraft(
        id=uuid.uuid4(), client_id=svc.client_id, service_id=svc.id, titulo=d.titulo, cuerpo=d.cuerpo, avance=d.avance,
        etapa=d.etapa, notas=[str(n.id) for n in notes], origen="agente", modelo=get_settings().claude_model, creado_en=now,
    )
    db.add(row)
    for n in notes:
        n.usado_en = now
    return row


async def due_services(db: AsyncSession) -> list[Service]:
    """Live services with unused notes, no pending draft, and no update published in the last two days."""
    cutoff = datetime.now(UTC) - CADENCE
    last_update = (
        select(func.max(ServiceUpdate.publicado_en)).where(ServiceUpdate.service_id == Service.id).scalar_subquery()
    )
    has_notes = select(ProgressNote.id).where(ProgressNote.service_id == Service.id, ProgressNote.usado_en.is_(None)).exists()
    pending = select(UpdateDraft.id).where(UpdateDraft.service_id == Service.id, UpdateDraft.estado == "pendiente").exists()
    q = select(Service).where(
        Service.eliminado_en.is_(None), has_notes, ~pending,
        (last_update.is_(None)) | (last_update <= cutoff),
    )
    return list(await db.scalars(q))


async def run(db: AsyncSession) -> str:
    """Worker entry point. One transaction per service so one failure doesn't undo the rest.

    The sync scope is transaction-local, so it is set again at the start of every transaction.
    """
    if not get_settings().anthropic_api_key:
        return "sin ANTHROPIC_API_KEY"
    await scope_to_sync(db)
    ids = [s.id for s in await due_services(db)]
    await db.commit()
    drafted, failed = [], 0
    for sid in ids:
        await scope_to_sync(db)
        svc = await db.get(Service, sid)
        try:
            row = await draft_for(db, svc) if svc else None
        except AgentUnavailable as exc:
            log.warning("agente_avances_omitido", servicio=str(sid), motivo=str(exc))
            await db.rollback()
            failed += 1
            continue
        if row is not None:
            client = await db.get(Client, svc.client_id)
            drafted.append({"servicio": svc.nombre, "cliente": client.nombre if client else "", "titulo": row.titulo})
        await db.commit()
    if drafted:
        await scope_to_sync(db)
        notify_team(db, drafted)
        await db.commit()
    return f"borradores={len(drafted)} fallidos={failed}"


def notify_team(db: AsyncSession, drafted: list[dict]) -> None:
    outbox.enqueue(db, emails.AVANCES_POR_APROBAR, "borradores", datetime.now(UTC).strftime("%Y%m%d%H%M"), {
        "email": get_settings().lead_notify_to,
        "variables": {"borradores": drafted, "enlace": f"{get_settings().portal_url.rstrip('/')}/portal/avances"},
    })
