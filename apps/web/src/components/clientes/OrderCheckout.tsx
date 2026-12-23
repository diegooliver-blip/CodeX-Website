"use client";

import { CheckCircle2, Clock, LockKeyhole } from "lucide-react";
import { useCallback, useEffect, useState } from "react";
import { Turnstile } from "@/components/clientes/Turnstile";
import { errorMessage } from "@/lib/api-error";
import { fmtMoney } from "@/lib/clientes-format";

export type PublicOrder = {
  folio: number;
  nombre: string;
  concepto: string;
  descripcion: string;
  total_centavos: number;
  anticipo_centavos: number;
  moneda: string;
  estado: "abierto" | "pagado" | "cancelado";
  pago_en_linea: boolean;
  pasarela: "mock" | "mercadopago" | null;
};

type PayState = "pendiente" | "pagado" | "fallido";

async function post(path: string, body: unknown) {
  const res = await fetch(`/api/pedidos/${path}`, {
    method: "POST",
    headers: { "content-type": "application/json" },
    body: JSON.stringify(body),
  }).catch(() => null);
  return { ok: !!res?.ok, data: await res?.json().catch(() => null) };
}

function Summary({ order, paid = false }: { order: PublicOrder; paid?: boolean }) {
  const saldo = order.total_centavos - order.anticipo_centavos;
  const rows: [string, string][] = [["Total del proyecto", fmtMoney(order.total_centavos, order.moneda)]];
  if (saldo > 0) rows.push(["Saldo después", fmtMoney(saldo, order.moneda)]);
  return (
    <>
      <p className="text-sm text-slate">Servicio</p>
      <h2 className="display mt-1 text-2xl leading-tight">{order.concepto}</h2>
      {order.descripcion && <p className="mt-3 text-[0.95rem] leading-relaxed text-slate">{order.descripcion}</p>}
      <dl className="mt-6 divide-y divide-line border-y border-line text-[0.95rem]">
        {rows.map(([k, v]) => (
          <div key={k} className="flex justify-between gap-4 py-3">
            <dt className="text-slate">{k}</dt>
            <dd>{v}</dd>
          </div>
        ))}
        <div className="flex items-baseline justify-between gap-4 py-4">
          <dt className="font-semibold">{paid ? (saldo > 0 ? "Anticipo pagado" : "Pagado") : saldo > 0 ? "Anticipo a pagar hoy" : "A pagar hoy"}</dt>
          <dd className="display text-2xl">{fmtMoney(order.anticipo_centavos, order.moneda)}</dd>
        </div>
      </dl>
    </>
  );
}

function Done() {
  return (
    <div className="flex gap-3 rounded-2xl bg-mist-2 p-5" role="status">
      <CheckCircle2 aria-hidden className="mt-0.5 size-5 shrink-0 text-navy" />
      <div>
        <p className="font-semibold">Pago recibido</p>
        <p className="mt-1 text-sm text-slate">
          Te enviamos por correo tu comprobante y el botón para crear tu contraseña. Desde tu panel verás cada avance de tu proyecto.
        </p>
      </div>
    </div>
  );
}

/** Watches a returned payment until the gateway confirms it (Mercado Pago notifies the API a few seconds later). */
function usePaymentState(token: string, pago: string | null, initial: PublicOrder["estado"]) {
  const [state, setState] = useState<PayState | null>(initial === "pagado" ? "pagado" : pago ? "pendiente" : null);
  useEffect(() => {
    if (!pago || state === "pagado") return;
    let stop = false;
    let tries = 0;
    const tick = async () => {
      const res = await fetch(`/api/pedidos/${token}/pagos/${pago}`, { cache: "no-store" }).catch(() => null);
      const data = await res?.json().catch(() => null);
      if (stop) return;
      if (data?.estado) setState(data.estado);
      if (data?.estado === "pendiente" && ++tries < 20) setTimeout(tick, 3000);
    };
    tick();
    return () => {
      stop = true;
    };
  }, [token, pago, state]);
  return [state, setState] as const;
}

export function OrderCheckout({ token, order, returnedPago }: { token: string; order: PublicOrder; returnedPago: string | null }) {
  const [captcha, setCaptcha] = useState("");
  const [captchaKey, setCaptchaKey] = useState(0); // a token works once: a new key renders a fresh challenge
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [state, setState] = usePaymentState(token, returnedPago, order.estado);
  const onToken = useCallback((t: string) => setCaptcha(t), []);

  if (order.estado === "cancelado") {
    return (
      <>
        <Summary order={order} />
        <p className="mt-6 text-slate">Este enlace de pago ya no está activo. Escríbenos y te enviamos uno nuevo.</p>
      </>
    );
  }
  if (state === "pagado") {
    return (
      <>
        <Summary order={order} paid />
        <div className="mt-6"><Done /></div>
      </>
    );
  }

  const simulate = async (estado: "pagado" | "fallido") => {
    setBusy(true);
    const { ok, data } = await post(`${token}/pagos/${returnedPago}/simular`, { estado });
    setBusy(false);
    if (ok) setState(data.estado);
    else setError(errorMessage(data, "No se pudo simular el pago."));
  };

  const pay = async () => {
    setBusy(true);
    setError("");
    const { ok, data } = await post(`${token}/checkout`, { captcha });
    if (ok && data?.url) {
      window.location.assign(data.url);
      return;
    }
    setBusy(false);
    setCaptcha("");
    setCaptchaKey((k) => k + 1);
    setError(errorMessage(data, "No se pudo abrir el pago. Intenta de nuevo."));
  };

  return (
    <>
      <Summary order={order} />

      {returnedPago && order.pasarela === "mock" && state === "pendiente" ? (
        <div className="mt-6 rounded-2xl border-2 border-dashed border-signal bg-mist-2 p-5">
          <p className="font-semibold">Pasarela de prueba</p>
          <p className="mt-1 text-sm text-slate">No se mueve dinero. Elige el resultado del pago.</p>
          <div className="mt-4 flex flex-wrap gap-3">
            <button type="button" disabled={busy} onClick={() => simulate("pagado")} className="btn btn-primary min-h-11 px-5 text-sm">
              Aprobar pago
            </button>
            <button type="button" disabled={busy} onClick={() => simulate("fallido")} className="btn btn-ghost min-h-11 px-5 text-sm">
              Rechazar
            </button>
          </div>
        </div>
      ) : returnedPago && state === "pendiente" ? (
        <p className="mt-6 flex items-center gap-2 text-sm text-slate" role="status">
          <Clock aria-hidden className="size-4" /> Mercado Pago está confirmando tu pago. Esta página se actualiza sola.
        </p>
      ) : (
        <>
          {state === "fallido" && (
            <p className="mt-6 text-sm text-danger" role="alert">El pago no se completó. Puedes intentarlo otra vez.</p>
          )}
          {order.pago_en_linea ? (
            <div className="mt-6">
              <Turnstile key={captchaKey} onToken={onToken} />
              <button type="button" disabled={busy || !captcha} onClick={pay} className="btn btn-primary mt-3 min-h-12 w-full justify-center disabled:opacity-60">
                {busy ? "Abriendo Mercado Pago…" : `Pagar ${fmtMoney(order.anticipo_centavos, order.moneda)}`}
              </button>
              <p className="mt-3 flex items-center gap-2 text-xs text-slate">
                <LockKeyhole aria-hidden className="size-3.5" /> Pago seguro con Mercado Pago: tarjeta, transferencia o efectivo.
              </p>
            </div>
          ) : (
            <p className="mt-6 text-slate">El pago en línea aún no está activo. Escríbenos y te enviamos los datos de transferencia.</p>
          )}
          {error && <p className="mt-3 text-sm text-danger" role="alert">{error}</p>}
        </>
      )}
    </>
  );
}
