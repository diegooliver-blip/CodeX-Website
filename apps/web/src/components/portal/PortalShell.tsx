"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { Suspense, useEffect, useState, type ReactNode } from "react";
import { portal } from "@/lib/portal-client";
import { Icon } from "./icons";
import { EDITOR_KEYS, FOOTER, GROUPS, HOME, type Item } from "./menu";

/** False when the session could not be closed: pretending otherwise would leave it open on a shared computer. */
async function logout() {
  const r = await fetch("/api/auth/logout", { method: "POST" }).catch(() => null);
  if (!r || r.status >= 500) return false;
  // Full reload on purpose: drops every cached portal view along with the session.
  // eslint-disable-next-line @next/next/no-location-assign-relative-destination
  window.location.assign("/portal/login");
  return true;
}

/** The orange numbers. They are a hint: if Central is down the menu still works. */
async function readCounts(): Promise<Record<string, number>> {
  const [central, drafts] = await Promise.all([
    fetch("/portal/central/api/pendientes", { redirect: "manual" }).then((r) => (r.ok ? r.json() : {})).catch(() => ({})),
    portal<unknown[]>("avances/borradores").then((d) => d.length).catch(() => 0),
  ]);
  return { ...central, avances: drafts };
}

type LinkProps = { href: string; onClick: () => void; children: ReactNode };
/** Reads the URL, so it lives under Suspense: dynamic routes prerender the plain link. */
function ActiveLink(props: LinkProps) {
  return <Link {...props} aria-current={usePathname().startsWith(props.href) ? "page" : undefined} />;
}

export function PortalShell({ children }: { children: ReactNode }) {
  const [role, setRole] = useState<string | null>(null);
  const [counts, setCounts] = useState<Record<string, number>>({});
  const [open, setOpen] = useState(false);
  const [logoutFailed, setLogoutFailed] = useState(false);
  const admin = role === "admin";

  useEffect(() => {
    let live = true;
    portal<{ role: string }>("me").then(async (me) => {
      if (!live) return;
      setRole(me.role);
      if (me.role !== "admin") return;
      const c = await readCounts();
      if (live) setCounts(c);
    }).catch(() => {});
    return () => { live = false; };
  }, []);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") setOpen(false);
      if (admin && (e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "k") {
        e.preventDefault();
        // eslint-disable-next-line @next/next/no-location-assign-relative-destination -- another app
        window.location.assign(`${HOME.admin}?buscar=1`);
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [admin]);

  const allowed = (items: Item[]) => items.filter(([key]) => admin || EDITOR_KEYS.has(key));
  const item = ([key, label, href]: Item) => {
    const n = counts[key];
    const body = <><Icon name={key} />{label}{n ? <span className="n" aria-label={`${n} pendientes`}>{n}</span> : null}</>;
    return (
      <li key={key}>
        {href.startsWith("/portal/central") ? (
          // Central is another app behind a rewrite, so it needs a full page load.
          <a href={href}>{body}</a>
        ) : (
          <Suspense fallback={<Link href={href}>{body}</Link>}>
            <ActiveLink href={href} onClick={() => setOpen(false)}>{body}</ActiveLink>
          </Suspense>
        )}
      </li>
    );
  };

  return (
    <div className="app">
      <aside className={`riel${open ? " abierto" : ""}`}>
        {/* eslint-disable-next-line @next/next/no-img-element -- fixed-size logo, same file as Central */}
        <a href={admin ? HOME.admin : HOME.editor} className="logo" aria-label="CodeX, inicio"><img src="/images/logo-claro.png" alt="CodeX" width={126} height={22} /></a>
        {/* Hidden until the role is known, so an editor never sees sections that aren't theirs. */}
        <nav aria-label="Principal" style={role ? undefined : { visibility: "hidden" }}>
          {GROUPS.map(([group, items]) => [group, allowed(items)] as const).filter(([, items]) => items.length).map(([group, items]) => (
            <div key={group}>{group && <h2>{group}</h2>}<ul>{items.map(item)}</ul></div>
          ))}
        </nav>
        <div className="pie"><ul>{allowed(FOOTER).map(item)}</ul><button type="button" onClick={async () => setLogoutFailed(!(await logout()))}>Cerrar sesión</button>{logoutFailed && <p role="alert" className="px-3 text-sm">No se pudo cerrar la sesión. Intenta de nuevo.</p>}</div>
      </aside>
      {open && <button type="button" className="velo" aria-label="Cerrar menú" onClick={() => setOpen(false)} />}
      <div style={{ minWidth: 0 }}>
        <div className="barra">
          <button type="button" className="mini menu-movil" onClick={() => setOpen(true)} aria-label="Abrir menú"><Icon name="menu" /></button>
          {admin && <a className="buscar" href={`${HOME.admin}?buscar=1`}><Icon name="buscar" />Buscar o ir a…<kbd>Ctrl K</kbd></a>}
          <div className="der"><a href="/" target="_blank" className="mini largo">Ver sitio</a></div>
        </div>
        <main className="hoja">{children}</main>
      </div>
    </div>
  );
}
