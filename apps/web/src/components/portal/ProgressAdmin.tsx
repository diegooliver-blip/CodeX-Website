"use client";

import { Sparkles } from "lucide-react";
import { useCallback, useEffect, useState } from "react";
import { portal } from "@/lib/portal-client";

type Stage = { key: string; label: string };

type ServiceRow = {
  id: string;
  nombre: string;
  cliente: string;
  etapa: string;
  avance: number;
  ultimo_avance: string | null;
  notas_nuevas: number;
  borradores: number;
};

type Note = { id: string; autor: string; texto: string; creado_en: string; usado_en: string | null };

type Draft = {
  id: string;
  service_id: string;
  servicio: string;
  cliente: string;
  titulo: string;
  cuerpo: string;
  avance: number;
  etapa: string;
  avance_actual: number;
  etapa_actual: string;
  origen: string;
  estado: string;
  creado_en: string;
};

const fmt = new Intl.DateTimeFormat("es-MX", { dateStyle: "medium", timeStyle: "short" });
const ago = (iso: string | null) => {
  if (!iso) return "Sin avances publicados";
  const days = Math.floor((Date.now() - new Date(iso).getTime()) / 864e5);
  return days <= 0 ? "Último avance hoy" : `Último avance hace ${days} ${days === 1 ? "día" : "días"}`;
};

function DraftCard({ d, stages, onDone }: { d: Draft; stages: Stage[]; onDone: (id: string, msg: string) => void }) {
  const [titulo, setTitulo] = useState(d.titulo);
  const [cuerpo, setCuerpo] = useState(d.cuerpo);
  const [avance, setAvance] = useState(d.avance);
  const [etapa, setEtapa] = useState(d.etapa);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const label = (k: string) => stages.find((s) => s.key === k)?.label ?? k;

  async function act(kind: "publicar" | "descartar") {
    if (kind === "descartar" && !window.confirm("¿Descartar este borrador? El cliente no lo verá.")) return;
    setBusy(true);
    setError("");
    try {
      await portal(`avances/borradores/${d.id}/${kind}`, { method: "POST", json: kind === "publicar" ? { titulo, cuerpo, avance, etapa } : undefined });
      onDone(d.id, kind === "publicar" ? `Publicado en el panel de ${d.cliente}.` : "Borrador descartado.");
    } catch (e) {
      setError((e as Error).message);
      setBusy(false);
    }
  }

  return (
    <li className="rounded-2xl border border-line p-6">
      <div className="flex flex-wrap items-center justify-between gap-3 text-sm">
        <span>
          <span className="font-semibold">{d.cliente}</span> <span className="text-slate">{d.servicio}</span>
        </span>
        <span className="inline-flex items-center gap-1.5 rounded-full bg-mist px-3 py-1 text-xs font-semibold text-navy">
          {d.origen === "agente" && <Sparkles aria-hidden className="size-3.5" />}
          {d.origen === "agente" ? "Redactado por el agente" : "Del equipo"}, {fmt.format(new Date(d.creado_en))}
        </span>
      </div>
      <label className="mt-5 block">
        <span className="text-sm text-slate">Título</span>
        <input value={titulo} onChange={(e) => setTitulo(e.target.value)} maxLength={200} className="field-box mt-1.5" />
      </label>
      <label className="mt-4 block">
        <span className="text-sm text-slate">Lo que verá el cliente</span>
        <textarea value={cuerpo} onChange={(e) => setCuerpo(e.target.value)} rows={4} maxLength={4000} className="field-box mt-1.5" />
      </label>
      <div className="mt-4 grid gap-4 sm:grid-cols-2">
        <label className="block">
          <span className="text-sm text-slate">Avance (ahora {d.avance_actual}%)</span>
          <input
            type="number"
            min={0}
            max={100}
            value={avance}
            onChange={(e) => setAvance(Math.max(0, Math.min(100, Number(e.target.value))))}
            className="field-box mt-1.5"
          />
        </label>
        <label className="block">
          <span className="text-sm text-slate">Etapa (ahora {label(d.etapa_actual)})</span>
          <select value={etapa} onChange={(e) => setEtapa(e.target.value)} className="field-box mt-1.5">
            {stages.map((s) => (
              <option key={s.key} value={s.key}>{s.label}</option>
            ))}
          </select>
        </label>
      </div>
      <div className="mt-5 flex flex-wrap gap-3">
        <button type="button" disabled={busy} onClick={() => act("publicar")} className="btn btn-primary">
          {busy ? "Guardando…" : "Publicar al cliente"}
        </button>
        <button type="button" disabled={busy} onClick={() => act("descartar")} className="btn btn-ghost">Descartar</button>
      </div>
      {error && <p className="mt-3 text-sm text-danger" role="alert">{error}</p>}
    </li>
  );
}

function ServiceNotes({ s, stages, onDraft }: { s: ServiceRow; stages: Stage[]; onDraft: () => void }) {
  const [open, setOpen] = useState(false);
  const [notes, setNotes] = useState<Note[] | null>(null);
  const [texto, setTexto] = useState("");
  const [busy, setBusy] = useState<"" | "nota" | "redactar">("");
  const [error, setError] = useState("");
  const [fresh, setFresh] = useState(s.notas_nuevas);
  const label = stages.find((x) => x.key === s.etapa)?.label ?? s.etapa;

  const load = useCallback(() => {
    portal<Note[]>(`avances/servicios/${s.id}/notas`).then(setNotes).catch((e: Error) => setError(e.message));
  }, [s.id]);

  async function addNote(e: React.FormEvent) {
    e.preventDefault();
    setBusy("nota");
    setError("");
    try {
      const n = await portal<Note>(`avances/servicios/${s.id}/notas`, { method: "POST", json: { texto } });
      setNotes((all) => [n, ...(all ?? [])]);
      setTexto("");
      setFresh((x) => x + 1);
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setBusy("");
    }
  }

  async function draftNow() {
    setBusy("redactar");
    setError("");
    try {
      await portal(`avances/servicios/${s.id}/redactar`, { method: "POST" });
      setFresh(0);
      load();
      onDraft();
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setBusy("");
    }
  }

  return (
    <li className="rounded-2xl border border-line">
      <button
        type="button"
        aria-expanded={open}
        onClick={() => {
          setOpen((o) => !o);
          if (!notes) load();
        }}
        className="flex w-full flex-wrap items-center gap-x-6 gap-y-2 px-5 py-4 text-left"
      >
        <span className="min-w-0 flex-1">
          <span className="block font-semibold">{s.nombre}</span>
          <span className="block text-sm text-slate">{s.cliente}</span>
        </span>
        <span className="text-sm text-slate">{label}, {s.avance}%</span>
        <span className="text-sm text-slate">{ago(s.ultimo_avance)}</span>
        <span className={`rounded-full px-3 py-1 text-xs font-semibold ${fresh ? "bg-spark/60 text-ink" : "bg-mist text-slate"}`}>
          {fresh} {fresh === 1 ? "nota nueva" : "notas nuevas"}
        </span>
      </button>
      {open && (
        <div className="border-t border-line px-5 py-5">
          <form onSubmit={addNote}>
            <label className="block">
              <span className="text-sm text-slate">¿Qué hizo el equipo? Escríbelo tal cual; el agente lo pasa a lenguaje de cliente.</span>
              <textarea value={texto} onChange={(e) => setTexto(e.target.value)} required minLength={3} maxLength={4000} rows={3} className="field-box mt-1.5" />
            </label>
            <div className="mt-3 flex flex-wrap gap-3">
              <button type="submit" disabled={!!busy} className="btn btn-ghost">{busy === "nota" ? "Guardando…" : "Guardar nota"}</button>
              <button type="button" disabled={!!busy || fresh === 0} onClick={draftNow} className="btn btn-primary gap-2 disabled:opacity-40">
                <Sparkles aria-hidden className="size-4" />
                {busy === "redactar" ? "Redactando…" : "Redactar avance ahora"}
              </button>
            </div>
          </form>
          {error && <p className="mt-3 text-sm text-danger" role="alert">{error}</p>}
          {notes && notes.length > 0 && (
            <ul className="mt-6 space-y-3 text-sm">
              {notes.map((n) => (
                <li key={n.id} className="rounded-xl bg-mist-2 px-4 py-3">
                  <span className="flex flex-wrap justify-between gap-2 text-xs text-slate">
                    <span>{n.autor}, {fmt.format(new Date(n.creado_en))}</span>
                    <span>{n.usado_en ? "Usada en un avance" : "Pendiente"}</span>
                  </span>
                  <span className="mt-1 block whitespace-pre-line">{n.texto}</span>
                </li>
              ))}
            </ul>
          )}
        </div>
      )}
    </li>
  );
}

export function ProgressAdmin({ stages }: { stages: Stage[] }) {
  const [services, setServices] = useState<ServiceRow[] | null>(null);
  const [drafts, setDrafts] = useState<Draft[] | null>(null);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");

  const loadDrafts = useCallback(() => {
    portal<Draft[]>("avances/borradores").then(setDrafts).catch((e: Error) => setError(e.message));
  }, []);

  useEffect(() => {
    portal<ServiceRow[]>("avances/servicios").then(setServices).catch((e: Error) => setError(e.message));
    loadDrafts();
  }, [loadDrafts]);

  return (
    <>
      <h1 className="display text-5xl">Avances</h1>
      <p className="mt-3 max-w-2xl text-slate">
        Lo que ve cada cliente en su panel. Anota lo que hizo el equipo en cada proyecto. Cada dos días el agente de IA redacta el avance para el cliente con esas notas, y no
        se publica nada hasta que tú lo apruebes.
      </p>
      {error && <p className="mt-4 text-danger" role="alert">{error}</p>}
      {notice && <p className="mt-4 rounded-xl bg-mist-2 px-4 py-3 text-sm text-navy" role="status">{notice}</p>}

      <section aria-labelledby="por-aprobar" className="mt-10">
        <h2 id="por-aprobar" className="display text-3xl">Por aprobar</h2>
        {!drafts ? (
          <div className="mt-6 h-40 animate-pulse rounded-2xl bg-mist/60" />
        ) : drafts.length === 0 ? (
          <p className="mt-4 text-slate">No hay borradores pendientes.</p>
        ) : (
          <ul className="mt-6 space-y-5">
            {drafts.map((d) => (
              <DraftCard
                key={d.id}
                d={d}
                stages={stages}
                onDone={(id, msg) => {
                  setDrafts((all) => all?.filter((x) => x.id !== id) ?? null);
                  setNotice(msg);
                }}
              />
            ))}
          </ul>
        )}
      </section>

      <section aria-labelledby="proyectos" className="mt-14">
        <h2 id="proyectos" className="display text-3xl">Bitácora por proyecto</h2>
        {!services ? (
          <div className="mt-6 h-60 animate-pulse rounded-2xl bg-mist/60" />
        ) : services.length === 0 ? (
          <p className="mt-4 text-slate">Aún no hay proyectos activos.</p>
        ) : (
          <ul className="mt-6 space-y-3">
            {services.map((s) => (
              <ServiceNotes key={s.id} s={s} stages={stages} onDraft={loadDrafts} />
            ))}
          </ul>
        )}
      </section>
    </>
  );
}
