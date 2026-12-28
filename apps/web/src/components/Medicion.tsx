"use client";

import { useEffect } from "react";

type Origin = { fuente?: string | null; medio?: string | null; campana?: string | null; pieza?: string | null };
// Customer and student areas are private: nothing there is measured.
const PRIVATE = /^\/(clientes|academia|pagar)(\/|$)/;
// Central only counts the public site: local runs, CI and previews would be rejected.
const PUBLIC_HOST = /^(www\.)?codexaiconsulting\.com$/;

function fromReferrer(): Origin {
  if (!document.referrer) return {};
  const host = new URL(document.referrer).hostname;
  if (host === location.hostname) return {};
  const known = (["instagram", "facebook", "google"] as const).find((k) => host.includes(k));
  return known ? { fuente: known, medio: "organico" } : { fuente: host.slice(0, 60), medio: "referencia" };
}

function origin(): Origin {
  const p = new URLSearchParams(location.search);
  if (p.get("utm_source")) {
    const cut = (k: string) => p.get(k)?.slice(0, 80) ?? null;
    const o = { fuente: cut("utm_source"), medio: cut("utm_medium"), campana: cut("utm_campaign"), pieza: cut("utm_content") };
    sessionStorage.setItem("codex_origen", JSON.stringify(o));
    return o;
  }
  const saved = sessionStorage.getItem("codex_origen");
  if (saved) return JSON.parse(saved) as Origin;
  const o = fromReferrer();
  sessionStorage.setItem("codex_origen", JSON.stringify(o));
  return o;
}

function send(tipo: string) {
  try {
    if (!PUBLIC_HOST.test(location.hostname) || PRIVATE.test(location.pathname)) return;
    let visitante = localStorage.getItem("codex_visitante");
    if (!visitante) {
      visitante = crypto.randomUUID();
      localStorage.setItem("codex_visitante", visitante);
    }
    navigator.sendBeacon("/api/central/evento", new Blob([JSON.stringify({ tipo, visitante, ...origin() })], { type: "application/json" }));
  } catch {
    // Storage blocked: the visit goes unmeasured and the page works the same.
  }
}

/** First-party counts for CodeX Central: visit, booking click, form started, WhatsApp click. No cookies, names or IPs. */
export function Medicion() {
  useEffect(() => {
    send("visita");
    const onClick = (e: MouseEvent) => {
      const href = (e.target as Element | null)?.closest?.("a")?.href ?? "";
      if (/calendly\.com|cal\.com/.test(href)) send("clic_agendar");
      else if (/wa\.me/.test(href)) send("clic_whatsapp");
    };
    let started = false;
    const onFocus = (e: FocusEvent) => {
      if (started || !(e.target as Element | null)?.closest?.("main form")) return;
      started = true;
      send("formulario");
    };
    document.addEventListener("click", onClick, true);
    document.addEventListener("focusin", onFocus);
    return () => {
      document.removeEventListener("click", onClick, true);
      document.removeEventListener("focusin", onFocus);
    };
  }, []);
  return null;
}
