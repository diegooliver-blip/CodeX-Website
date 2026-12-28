"""Team routes for project progress (`/admin/avances`): the notes log, AI drafts, and publishing to the client.

Notes and drafts are internal (sync-only RLS). Publishing is the only step that reaches the client: it adds a
progress update, moves the service's progress/stage forward and emails the client's users who keep progress
notices on.
"""

import uuid
from datetime import UTC, datetime
from typing import Literal

from fastapi import APIRouter
from pydantic import BaseModel, Field
from sqlalchemy import func, select

from app.clientes import emails, progress_agent
from app.clientes.db import ClientesDB, scope_to_sync
from app.clientes.models import (
    STAGES,
    Client,
    ClientUser,
    ProgressNote,
    Service,
    ServiceSettings,
    ServiceUpdate,
    UpdateDraft,
)
from app.config import get_settings
from app.errors import ApiError
from app.security import DB, AdminUser
from app.services import audit, outbox

router = APIRouter(prefix="/admin/avances", tags=["admin"])
Stage = Literal["diagnostico", "diseno", "desarrollo", "pruebas", "entrega", "operacion"]


class ServiceRow(BaseModel):
    id: uuid.UUID
    nombre: str
    cliente: str
    etapa: str
    avance: int
    ultimo_avance: datetime | None
    notas_nuevas: int
    borradores: int


class NoteIn(BaseModel):
    texto: str = Field(min_length=3, max_length=4000)


class NoteOut(BaseModel):
    id: uuid.UUID
    autor: str
    texto: str
    creado_en: datetime
    usado_en: datetime | None


class DraftOut(BaseModel):
    id: uuid.UUID
    service_id: uuid.UUID
    servicio: str
    cliente: str
    titulo: str
    cuerpo: str
    avance: int
    etapa: str
    avance_actual: int
    etapa_actual: str
    origen: str
    estado: str
    creado_en: datetime


class PublishIn(BaseModel):
    titulo: str = Field(min_length=3, max_length=200)
    cuerpo: str = Field(min_length=10, max_length=4000)
    avance: int = Field(ge=0, le=100)
    etapa: Stage


async def _service(db, service_id: uuid.UUID) -> Service:
    svc = await db.scalar(select(Service).where(Service.id == service_id, Service.eliminado_en.is_(None)))
    if svc is None:
        raise ApiError(404, "NO_ENCONTRADO", "Servicio no encontrado.")
    return svc


async def _draft_out(db, d: UpdateDraft) -> DraftOut:
    svc = await db.get(Service, d.service_id)
    client = await db.get(Client, d.client_id)
    return DraftOut(
        id=d.id, service_id=d.service_id, servicio=svc.nombre if svc else "", cliente=client.nombre if client else "",
        titulo=d.titulo, cuerpo=d.cuerpo, avance=d.avance, etapa=d.etapa, avance_actual=svc.avance if svc else 0,
        etapa_actual=svc.etapa if svc else "", origen=d.origen, estado=d.estado, creado_en=d.creado_en,
    )


@router.get("/servicios", response_model=list[ServiceRow])
async def services(db: ClientesDB, user: AdminUser) -> list[ServiceRow]:
    await scope_to_sync(db)
    last = select(func.max(ServiceUpdate.publicado_en)).where(ServiceUpdate.service_id == Service.id).scalar_subquery()
    notes = select(func.count(ProgressNote.id)).where(ProgressNote.service_id == Service.id, ProgressNote.usado_en.is_(None)).scalar_subquery()
    drafts = select(func.count(UpdateDraft.id)).where(UpdateDraft.service_id == Service.id, UpdateDraft.estado == "pendiente").scalar_subquery()
    rows = (await db.execute(
        select(Service, Client.nombre, last, notes, drafts).join(Client, Client.id == Service.client_id)
        .where(Service.eliminado_en.is_(None), Client.activo.is_(True), Client.es_demo.is_(False)).order_by(Service.actualizado_en.desc()).limit(300)
    )).all()
    out = [
        ServiceRow(id=s.id, nombre=s.nombre, cliente=c, etapa=s.etapa, avance=s.avance, ultimo_avance=lu, notas_nuevas=n, borradores=b)
        for s, c, lu, n, b in rows
    ]
    await db.commit()
    return out


@router.get("/servicios/{service_id}/notas", response_model=list[NoteOut])
async def notes(service_id: uuid.UUID, db: ClientesDB, user: AdminUser) -> list[ProgressNote]:
    await scope_to_sync(db)
    await _service(db, service_id)
    rows = list(await db.scalars(
        select(ProgressNote).where(ProgressNote.service_id == service_id).order_by(ProgressNote.creado_en.desc()).limit(50)
    ))
    await db.commit()
    return rows


@router.post("/servicios/{service_id}/notas", response_model=NoteOut, status_code=201)
async def add_note(service_id: uuid.UUID, body: NoteIn, db: ClientesDB, user: AdminUser) -> ProgressNote:
    await scope_to_sync(db)
    svc = await _service(db, service_id)
    note = ProgressNote(
        id=uuid.uuid4(), client_id=svc.client_id, service_id=svc.id, autor=user.name or user.email,
        texto=body.texto.strip(), creado_en=datetime.now(UTC),
    )
    db.add(note)
    await db.commit()
    return note


@router.post("/servicios/{service_id}/redactar", response_model=DraftOut, status_code=201)
async def draft_now(service_id: uuid.UUID, db: ClientesDB, user: AdminUser) -> DraftOut:
    """Ask the agent for a draft right away, without waiting for the two-day cadence."""
    await scope_to_sync(db)
    svc = await _service(db, service_id)
    try:
        row = await progress_agent.draft_for(db, svc)
    except progress_agent.AgentUnavailable as exc:
        raise ApiError(503, "AGENTE_NO_DISPONIBLE", f"El agente no pudo redactar: {exc}.") from exc
    if row is None:
        raise ApiError(409, "SIN_NOTAS", "Agrega notas nuevas del equipo antes de pedir un avance.")
    out = await _draft_out(db, row)
    await db.commit()
    return out


@router.get("/borradores", response_model=list[DraftOut])
async def drafts(db: ClientesDB, user: AdminUser, estado: Literal["pendiente", "publicado", "descartado"] = "pendiente") -> list[DraftOut]:
    await scope_to_sync(db)
    rows = list(await db.scalars(
        select(UpdateDraft).join(Client, Client.id == UpdateDraft.client_id)
        .where(UpdateDraft.estado == estado, Client.es_demo.is_(False)).order_by(UpdateDraft.creado_en.desc()).limit(100)
    ))
    out = [await _draft_out(db, d) for d in rows]
    await db.commit()
    return out


async def _pending_draft(db, draft_id: uuid.UUID) -> UpdateDraft:
    d = await db.scalar(select(UpdateDraft).where(UpdateDraft.id == draft_id).with_for_update())
    if d is None:
        raise ApiError(404, "NO_ENCONTRADO", "Borrador no encontrado.")
    if d.estado != "pendiente":
        raise ApiError(409, "BORRADOR_REVISADO", "Este borrador ya se publicó o se descartó.")
    return d


@router.post("/borradores/{draft_id}/publicar", response_model=DraftOut)
async def publish(draft_id: uuid.UUID, body: PublishIn, db: ClientesDB, session: DB, user: AdminUser) -> DraftOut:
    await scope_to_sync(db)
    d = await _pending_draft(db, draft_id)
    svc = await db.scalar(select(Service).where(Service.id == d.service_id).with_for_update())
    if svc is None or svc.eliminado_en is not None:
        raise ApiError(409, "SERVICIO_RETIRADO", "El servicio ya no está activo.")
    now = datetime.now(UTC)
    d.titulo, d.cuerpo, d.avance, d.etapa = body.titulo.strip(), body.cuerpo.strip(), body.avance, body.etapa
    d.estado, d.revisado_por, d.revisado_en = "publicado", user.email, now
    db.add(ServiceUpdate(
        id=uuid.uuid4(), client_id=svc.client_id, service_id=svc.id, mc_update_id=f"web-upd-{d.id.hex}",
        titulo=d.titulo, cuerpo=d.cuerpo, publicado_en=now,
    ))
    svc.avance, svc.etapa = body.avance, body.etapa

    settings = await db.scalar(select(ServiceSettings).where(ServiceSettings.service_id == svc.id))
    if settings is None or settings.avisos_avance:
        users = await db.scalars(select(ClientUser).where(ClientUser.client_id == svc.client_id, ClientUser.estado == "activo"))
        link = f"{get_settings().portal_url.rstrip('/')}/clientes/panel/servicios/{svc.id}"
        for u in users:
            outbox.enqueue(db, emails.AVANCE_PUBLICADO, "avance", str(d.id), {"email": u.email, "variables": {
                "nombre": u.nombre or u.email, "servicio": svc.nombre, "titulo": d.titulo, "cuerpo": d.cuerpo,
                "avance": d.avance, "etapa": progress_agent.STAGE_LABELS.get(d.etapa, d.etapa), "enlace": link,
            }})
    out = await _draft_out(db, d)
    await db.commit()
    audit.record(session, user, "publicar", "avance", d.id, despues=out.model_dump(mode="json"))
    await session.commit()
    return out


@router.post("/borradores/{draft_id}/descartar", response_model=DraftOut)
async def discard(draft_id: uuid.UUID, db: ClientesDB, session: DB, user: AdminUser) -> DraftOut:
    await scope_to_sync(db)
    d = await _pending_draft(db, draft_id)
    d.estado, d.revisado_por, d.revisado_en = "descartado", user.email, datetime.now(UTC)
    out = await _draft_out(db, d)
    await db.commit()
    audit.record(session, user, "descartar", "avance", d.id)
    await session.commit()
    return out


assert set(Stage.__args__) == set(STAGES)  # keep the request schema in step with the model
