"use client";

import { CalendarCheck2, Phone, UsersRound, Video } from "lucide-react";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { errorMessage } from "@/lib/api-error";
import type { Meeting } from "@/lib/clientes-api";

const MODES = [
  { key: "videollamada", label: "Videollamada", icon: Video },
  { key: "llamada", label: "Llamada", icon: Phone },
  { key: "presencial", label: "Presencial", icon: UsersRound },
] as const;
const MODE_LABEL: Record<Meeting["modalidad"], string> = { videollamada: "Videollamada", llamada: "Llamada", presencial: "Presencial" };
const STATE_LABEL: Record<Meeting["estado"], string> = { solicitada: "Por confirmar", confirmada: "Confirmada", cancelada: "Cancelada" };

const fmtSlot = (iso: string) =>
  new Intl.DateTimeFormat("es-MX", { weekday: "short", day: "numeric", month: "short", hour: "numeric", minute: "2-digit", timeZone: "America/Mexico_City" }).format(new Date(iso));

/** Ask the team for a meeting: topic, mode and up to three preferred times (Mexico City wall time). */
export function MeetingRequest({ services, meetings }: { services: { id: string; nombre: string }[]; meetings: Meeting[] }) {
  const router = useRouter();
  const [mode, setMode] = useState<Meeting["modalidad"]>("videollamada");
  const [slots, setSlots] = useState<string[]>([""]);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [sent, setSent] = useState(false);

  async function submit(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const f = new FormData(e.currentTarget);
    const horarios = slots.filter(Boolean);
    if (!horarios.length) {
      setError("Elige al menos un horario.");
      return;
    }
    setBusy(true);
    setError("");
    const res = await fetch("/api/clientes/datos/reuniones", {
      method: "POST",
      headers: { "content-type": "application/json" },
      body: JSON.stringify({ service_id: f.get("service_id") || null, motivo: f.get("motivo"), modalidad: mode, horarios }),
    }).catch(() => null);
    const data = await res?.json().catch(() => null);
    setBusy(false);
    if (!res?.ok) {
      setError(errorMessage(data, "No se pudo enviar la solicitud. Intenta de nuevo."));
      return;
    }
    setSent(true);
    setSlots([""]);
    (e.target as HTMLFormElement).reset();
    router.refresh();
  }

  const pending = meetings.filter((m) => m.estado !== "cancelada").slice(0, 3);

  return (
    <div className="grid gap-8 rounded-[28px] border border-line bg-paper p-7 md:p-9 lg:grid-cols-[1fr_1.3fr]">
      <div>
        <CalendarCheck2 aria-hidden className="size-7 text-navy" />
        <h2 id="reunion" className="display mt-5 text-3xl">Habla con el equipo</h2>
        <p className="mt-3 text-slate">Elige hasta tres horarios que te acomoden y te confirmamos uno por correo en menos de un día hábil.</p>
        {pending.length > 0 && (
          <ul className="mt-8 space-y-3" aria-label="Tus solicitudes">
            {pending.map((m) => (
              <li key={m.id} className="rounded-2xl bg-mist-2 px-4 py-3 text-sm">
                <span className="flex items-center justify-between gap-3">
                  <span className="font-semibold">{MODE_LABEL[m.modalidad]}</span>
                  <span className={`rounded-full px-2.5 py-0.5 text-xs font-semibold ${m.estado === "confirmada" ? "bg-navy text-paper" : "bg-paper text-navy"}`}>
                    {STATE_LABEL[m.estado]}
                  </span>
                </span>
                <span className="mt-1 block text-slate">{m.horarios.map(fmtSlot).join(", ")}</span>
              </li>
            ))}
          </ul>
        )}
      </div>

      <form onSubmit={submit} className="grid gap-5">
        {services.length > 1 && (
          <label className="block">
            <span className="text-sm text-slate">Proyecto</span>
            <select name="service_id" className="field-box mt-1.5" defaultValue="">
              <option value="">General</option>
              {services.map((s) => (
                <option key={s.id} value={s.id}>{s.nombre}</option>
              ))}
            </select>
          </label>
        )}
        {services.length === 1 && <input type="hidden" name="service_id" value={services[0].id} />}

        <fieldset>
          <legend className="text-sm text-slate">Modalidad</legend>
          <div className="mt-1.5 flex flex-wrap gap-2">
            {MODES.map(({ key, label, icon: Icon }) => (
              <button
                key={key}
                type="button"
                aria-pressed={mode === key}
                onClick={() => setMode(key)}
                className={`inline-flex min-h-11 items-center gap-2 rounded-full border px-4 text-sm transition-colors ${
                  mode === key ? "border-navy bg-navy text-paper" : "border-line hover:border-navy"
                }`}
              >
                <Icon aria-hidden className="size-4" />
                {label}
              </button>
            ))}
          </div>
        </fieldset>

        <fieldset>
          <legend className="text-sm text-slate">Horarios que te acomodan (hora del centro de México)</legend>
          <div className="mt-1.5 grid gap-2 sm:grid-cols-2">
            {slots.map((v, i) => (
              <input
                key={i}
                type="datetime-local"
                aria-label={`Opción ${i + 1}`}
                required={i === 0}
                value={v}
                onChange={(e) => setSlots((all) => all.map((x, j) => (j === i ? e.target.value : x)))}
                className="field-box"
              />
            ))}
          </div>
          {slots.length < 3 && (
            <button type="button" onClick={() => setSlots((all) => [...all, ""])} className="link-underline mt-2 text-sm text-navy">
              Agregar otra opción
            </button>
          )}
        </fieldset>

        <label className="block">
          <span className="text-sm text-slate">¿De qué quieres hablar?</span>
          <textarea name="motivo" required minLength={5} maxLength={1000} rows={3} className="field-box mt-1.5" />
        </label>

        <div>
          <button type="submit" disabled={busy} className="btn btn-primary min-h-12 px-6">{busy ? "Enviando…" : "Solicitar reunión"}</button>
          {sent && !error && (
            <p className="mt-3 text-sm text-navy" role="status">Listo. Te confirmamos el horario por correo.</p>
          )}
          {error && <p className="mt-3 text-sm text-danger" role="alert">{error}</p>}
        </div>
      </form>
    </div>
  );
}
