import type { Metadata } from "next";
import { notFound } from "next/navigation";
import { Suspense } from "react";
import { OrderCheckout, type PublicOrder } from "@/components/clientes/OrderCheckout";
import { AuthScreen } from "@/components/clientes/PortalShell";
import { API_URL, apiHeaders } from "@/lib/api-base";
import { fmtMoney } from "@/lib/clientes-format";

export const metadata: Metadata = { title: "Pago de tu proyecto", robots: { index: false, follow: false } };

async function getOrder(token: string): Promise<PublicOrder | null> {
  const res = await fetch(`${API_URL}/v1/clientes/pedidos/${encodeURIComponent(token)}`, {
    headers: apiHeaders(),
    cache: "no-store",
  }).catch(() => null);
  if (!res) throw new Error("API no disponible");
  if (res.status === 404) return null;
  if (!res.ok) throw new Error(`API ${res.status}`);
  return res.json();
}

export default function PayPage({ params, searchParams }: { params: Promise<{ token: string }>; searchParams: Promise<{ pago?: string }> }) {
  return (
    <Suspense fallback={<section className="min-h-[100svh] bg-ink" />}>
      <PayContent params={params} searchParams={searchParams} />
    </Suspense>
  );
}

async function PayContent({ params, searchParams }: { params: Promise<{ token: string }>; searchParams: Promise<{ pago?: string }> }) {
  const [{ token }, { pago }] = await Promise.all([params, searchParams]);
  if (!/^[A-Za-z0-9_-]{16,64}$/.test(token)) notFound();
  const order = await getOrder(token);
  if (!order) notFound();
  const returned = pago && /^[0-9a-f-]{36}$/.test(pago) ? pago : null;

  return (
    <AuthScreen
      eyebrow={`Propuesta CDX-${String(order.folio).padStart(5, "0")}`}
      title={`Hola ${order.nombre}, tu proyecto está listo para arrancar.`}
      lede={
        order.anticipo_centavos < order.total_centavos
          ? `Con el anticipo de ${fmtMoney(order.anticipo_centavos, order.moneda)} empezamos el diagnóstico. El saldo lo pagas desde tu panel cuando avance el proyecto.`
          : "Con tu pago empezamos el diagnóstico y te damos acceso a tu panel para que veas cada avance."
      }
    >
      <OrderCheckout token={token} order={order} returnedPago={returned} />
    </AuthScreen>
  );
}
