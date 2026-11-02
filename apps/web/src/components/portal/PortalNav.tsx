"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { BookOpen, ChartNoAxesCombined, Database, Gauge, ListChecks, LogOut, Receipt, ShieldCheck, Users } from "lucide-react";
import { portal } from "@/lib/portal-client";

const items = [
  { href: "/portal", label: "Resumen", icon: Gauge },
  { href: "/portal/cursos", label: "Cursos", icon: BookOpen },
  { href: "/portal/leads", label: "Leads", icon: Users },
  { href: "/portal/pedidos", label: "Pedidos", icon: Receipt },
  { href: "/portal/avances", label: "Avances", icon: ListChecks },
  { href: "/portal/conocimiento", label: "Conocimiento", icon: Database },
  { href: "/portal/seguridad", label: "Seguridad", icon: ShieldCheck },
];

export function PortalNav() {
  const [admin, setAdmin] = useState(false);
  useEffect(() => {
    portal<{ role: string }>("me").then((me) => setAdmin(me.role === "admin")).catch(() => {});
  }, []);
  async function logout() {
    await fetch("/api/auth/logout", { method: "POST" });
    // Full reload on purpose: drops every cached portal view along with the session.
    // eslint-disable-next-line @next/next/no-location-assign-relative-destination
    window.location.href = "/portal/login";
  }
  return (
    <nav aria-label="Portal" className="mt-6 flex gap-1 overflow-x-auto md:mt-10 md:flex-col">
      {admin && (
        // Plain link: Central is another app behind a rewrite, so it needs a full page load.
        <a href="/portal/central/panel" className="flex shrink-0 items-center gap-3 rounded-lg bg-mist px-3 py-2.5 text-[0.95rem] text-ink">
          <ChartNoAxesCombined className="size-4 text-navy" aria-hidden />
          Central
        </a>
      )}
      {items.map(({ href, label, icon: Icon }) => (
        <Link key={href} href={href} className="flex shrink-0 items-center gap-3 rounded-lg px-3 py-2.5 text-[0.95rem] text-ink/80 hover:bg-mist hover:text-ink">
          <Icon className="size-4 text-navy" aria-hidden />
          {label}
        </Link>
      ))}
      <button type="button" onClick={logout} className="flex shrink-0 items-center gap-3 rounded-lg px-3 py-2.5 text-[0.95rem] text-slate hover:text-ink md:mt-6">
        <LogOut className="size-4" aria-hidden />
        Cerrar sesión
      </button>
    </nav>
  );
}
