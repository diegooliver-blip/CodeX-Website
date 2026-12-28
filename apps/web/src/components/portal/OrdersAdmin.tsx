"use client";

import { Check, Copy } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { fmtMoney } from "@/lib/clientes-format";
import { portal } from "@/lib/portal-client";

type Order = {
  id: string;
  folio: number;
  email: string;
  nombre: string;
  empresa: string;
  servicio_slug: string;
  concepto: string;
  total_centavos: number;
  anticipo_centavos: number;
  moneda: string;
  estado: "abierto" | "pagado" | "cancelado";
  enlace: string;
  creado_por: string;
  creado_en: string;
  pagado_en: string | null;
};

const fmt = new Intl.DateTimeFormat("es-MX", { dateStyle: "medium", timeStyle: "short" });
const STATE: Record<Order["estado"], { label: string; cls: string }> = {
  abierto: { label: "Esperando pago", cls: "bg-mist text-navy" },
  pagado: { label: "Pagado", cls: "bg-navy text-paper" },
  cancelado: { label: "Cancelado", cls: "bg-mist text-slate line-through" },
};

const toCents = (v: string) => Math.round(Number(v.replace(/[^0-9.]/g, "")) * 100);

function Field({ label, hint, className = "", ...props }: { label: string; hint?: string; className?: string } & React.InputHTMLAttributes<HTMLInputElement>) {
  return (
    <label className={`block ${className}`}>
      <span className="text-sm text-slate">{label}</span>
      <input {...props} className="field-box mt-1.5" />
      {hint && <span className="mt-1 block text-xs text-slate">{hint}</span>}
    </label>
  );
}

function CopyLink({ url, label = "Copiar link" }: { url: string; label?: string }) {
  const [done, setDone] = useState(false);
  return (
    <button
      type="button"
      className="btn btn-ghost min-h-9 gap-2 px-3 text-xs"
      onClick={async () => {
        await navigator.clipboard.writeText(url);
        setDone(true);
        setTimeout(() => setDone(false), 1800);
      }}
    >
      {done ? <Check aria-hidden className="size-3.5" /> : <Copy aria-hidden className="size-3.5" />}
      {done ? "Copiado" : label}
    </button>
  );
}

/** Paid orders: a fresh access link (also emailed) to share by WhatsApp if the email is delayed. */
function AccessLink({ orderId }: { orderId: string }) {
  const [link, setLink] = useState("");
  const [error, setError] = useState("");
  if (link) return <CopyLink url={link} label="Copiar acceso" />;
  return (
    <span className="flex flex-col items-end gap-1">
      <button
        type="button"
        className="btn btn-ghost min-h-9 px-3 text-xs"
        onClick={async () => {
          try {
            setLink((await portal<{ enlace: string }>(`pedidos/${orderId}/acceso`, { method: "POST" })).enlace);
          } catch (e) {
            setError((e as Error).message);
          }
        }}
      >
        Link de acceso
      </button>
      {error && <span className="text-xs text-danger" role="alert">{error}</span>}
    </span>
  );
}

function NewOrder({ services, onCreated }: { services: { slug: string; title: string }[]; onCreated: (o: Order) => void }) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [total, setTotal] = useState("");
  const [anticipo, setAnticipo] = useState("");
  // One key per order being typed: a double submit or a retry after a network error creates it only once.
  // Editing any field starts a new order: with the old key the API would return the previous amounts.
  const idem = useRef<string | null>(null);
  const form = useRef<HTMLFormElement>(null);

  // Central opens this screen with the prospect in the fragment, which never reaches server logs.
  useEffect(() => {
    const data = new URLSearchParams(window.location.hash.slice(1));
    for (const name of ["email", "nombre", "empresa"]) {
      const input = form.current?.elements.namedItem(name);
      const value = data.get(name);
      if (value && input instanceof HTMLInputElement) input.value = value;
    }
    if (window.location.hash) window.history.replaceState(null, "", window.location.pathname);
  }, []);

  async function submit(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const f = new FormData(e.currentTarget);
    const totalC = toCents(total);
    const anticipoC = anticipo ? toCents(anticipo) : totalC;
    if (!(totalC > 0) || !(anticipoC > 0) || anticipoC > totalC) {
      setError("Revisa los montos: el anticipo debe ser mayor que cero y no pasar del total.");
      return;
    }
    idem.current ??= crypto.randomUUID();
    setBusy(true);
    setError("");
    try {
      const order = await portal<Order>("pedidos", {
        method: "POST",
        headers: { "Idempotency-Key": idem.current },
        json: {
          email: f.get("email"),
          nombre: f.get("nombre"),
          empresa: f.get("empresa"),
          servicio_slug: f.get("servicio_slug"),
          concepto: f.get("concepto"),
          descripcion: f.get("descripcion"),
          total_centavos: totalC,
          anticipo_centavos: anticipoC,
        },
      });
      onCreated(order);
      idem.current = null;
      (e.target as HTMLFormElement).reset();
      setTotal("");
      setAnticipo("");
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setBusy(false);
    }
  }

  return (
    <form ref={form} onSubmit={submit} onChange={() => { idem.current = null; }} className="mt-8 grid gap-5 rounded-2xl border border-line p-6 md:grid-cols-2">
      <h2 className="display text-2xl md:col-span-2">Nuevo link de pago</h2>
      <Field label="Correo del cliente" name="email" type="email" required autoComplete="off" />
      <Field label="Nombre" name="nombre" required minLength={2} />
      <Field label="Empresa" name="empresa" />
      <label className="block">
        <span className="text-sm text-slate">Servicio</span>
        <select name="servicio_slug" className="field-box mt-1.5" defaultValue="">
          <option value="">Otro (escribe el concepto)</option>
          {services.map((s) => (
            <option key={s.slug} value={s.slug}>{s.title}</option>
          ))}
        </select>
      </label>
      <Field label="Concepto" name="concepto" hint="Lo que verá el cliente. Si lo dejas vacío se usa el nombre del servicio." className="md:col-span-2" />
      <label className="block md:col-span-2">
        <span className="text-sm text-slate">Alcance (opcional)</span>
        <textarea name="descripcion" rows={3} maxLength={2000} className="field-box mt-1.5" />
      </label>
      <Field label="Total del proyecto (MXN)" inputMode="decimal" required value={total} onChange={(e) => setTotal(e.target.value)} placeholder="40000" />
      <Field
        label="Anticipo a cobrar hoy (MXN)"
        inputMode="decimal"
        value={anticipo}
        onChange={(e) => setAnticipo(e.target.value)}
        placeholder={total || "Igual al total"}
        hint={total && anticipo && toCents(anticipo) < toCents(total) ? `Saldo que quedará pendiente: ${fmtMoney(toCents(total) - toCents(anticipo))}` : "Vacío = se cobra el total."}
      />
      <div className="md:col-span-2">
        <button type="submit" disabled={busy} className="btn btn-primary">{busy ? "Creando…" : "Crear link de pago"}</button>
        {error && <p className="mt-3 text-sm text-danger" role="alert">{error}</p>}
      </div>
    </form>
  );
}

export function OrdersAdmin({ services }: { services: { slug: string; title: string }[] }) {
  const [orders, setOrders] = useState<Order[] | null>(null);
  const [error, setError] = useState("");
  const [created, setCreated] = useState<Order | null>(null);

  useEffect(() => {
    portal<Order[]>("pedidos").then(setOrders).catch((e: Error) => setError(e.message));
  }, []);

  async function cancel(o: Order) {
    if (!window.confirm(`¿Cancelar el link de pago CDX-${String(o.folio).padStart(5, "0")}? El link dejará de funcionar.`)) return;
    try {
      const updated = await portal<Order>(`pedidos/${o.id}/cancelar`, { method: "POST" });
      setOrders((all) => all?.map((x) => (x.id === o.id ? updated : x)) ?? null);
    } catch (e) {
      setError((e as Error).message);
    }
  }

  return (
    <>
      <h1 className="display text-5xl">Links de pago</h1>
      <p className="mt-3 max-w-2xl text-slate">
        Crea el link de pago de una cotización y mándaselo al cliente. Cuando paga, se le crea su cuenta y recibe el comprobante con su
        acceso. A ti te aparece en Clientes e Ingresos, sin capturarlo otra vez.
      </p>

      <NewOrder
        services={services}
        onCreated={(o) => {
          setCreated(o);
          setOrders((all) => [o, ...(all ?? []).filter((x) => x.id !== o.id)]);
        }}
      />

      {created && (
        <div className="mt-6 flex flex-wrap items-center gap-4 rounded-2xl bg-mist-2 p-5" role="status">
          <div className="min-w-0 flex-1">
            <p className="font-semibold">Link listo para {created.nombre}</p>
            <p className="mt-1 break-all text-sm text-navy">{created.enlace}</p>
          </div>
          <CopyLink url={created.enlace} />
        </div>
      )}

      {error && <p className="mt-4 text-danger" role="alert">{error}</p>}
      {!orders ? (
        <div className="mt-10 h-60 animate-pulse rounded-2xl bg-mist/60" />
      ) : orders.length === 0 ? (
        <p className="mt-10 text-slate">Todavía no hay links de pago.</p>
      ) : (
        <div className="mt-10 overflow-x-auto rounded-2xl border border-line">
          <table className="w-full min-w-[820px] text-left text-[0.92rem]">
            <thead className="border-b border-line text-slate">
              <tr>
                <th className="px-4 py-3 font-normal">Folio</th>
                <th className="px-4 py-3 font-normal">Cliente</th>
                <th className="px-4 py-3 font-normal">Servicio</th>
                <th className="px-4 py-3 font-normal">Montos</th>
                <th className="px-4 py-3 font-normal">Estado</th>
                <th className="px-4 py-3"><span className="sr-only">Acciones</span></th>
              </tr>
            </thead>
            <tbody className="divide-y divide-line">
              {orders.map((o) => (
                <tr key={o.id} className="align-top">
                  <td className="whitespace-nowrap px-4 py-3">
                    CDX-{String(o.folio).padStart(5, "0")}
                    <span className="block text-xs text-slate">{fmt.format(new Date(o.creado_en))}</span>
                  </td>
                  <td className="px-4 py-3">
                    {o.nombre}
                    <a href={`mailto:${o.email}`} className="block text-navy hover:underline">{o.email}</a>
                    {o.empresa && <span className="block text-slate">{o.empresa}</span>}
                  </td>
                  <td className="max-w-xs px-4 py-3">{o.concepto}</td>
                  <td className="whitespace-nowrap px-4 py-3">
                    {fmtMoney(o.total_centavos, o.moneda)}
                    {o.anticipo_centavos < o.total_centavos && (
                      <span className="block text-xs text-slate">Anticipo {fmtMoney(o.anticipo_centavos, o.moneda)}</span>
                    )}
                  </td>
                  <td className="px-4 py-3">
                    <span className={`inline-block rounded-full px-3 py-1 text-xs font-semibold ${STATE[o.estado].cls}`}>{STATE[o.estado].label}</span>
                    {o.pagado_en && <span className="mt-1 block text-xs text-slate">{fmt.format(new Date(o.pagado_en))}</span>}
                  </td>
                  <td className="px-4 py-3">
                    {o.estado === "pagado" && (
                      <div className="flex justify-end">
                        <AccessLink orderId={o.id} />
                      </div>
                    )}
                    {o.estado === "abierto" && (
                      <div className="flex flex-wrap justify-end gap-2">
                        <CopyLink url={o.enlace} />
                        <button type="button" onClick={() => cancel(o)} className="btn btn-ghost min-h-9 px-3 text-xs">Cancelar</button>
                      </div>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </>
  );
}
