import { API_URL, apiHeaders, clientIp } from "@/lib/api-base";
import { apiError } from "@/lib/api-error";
import { isSameOrigin } from "@/lib/client-session";

/**
 * Public payment link: /api/pedidos/<token>/... -> API /v1/clientes/pedidos/<token>/...
 * No session (the payer has no account yet); writes must come from this site and carry a captcha.
 */
async function forward(request: Request, ctx: { params: Promise<{ path: string[] }> }, method: "GET" | "POST") {
  const { path } = await ctx.params;
  if (method === "POST" && !isSameOrigin(request)) return apiError(403, "ORIGEN_INVALIDO", "Solicitud rechazada.");
  const headers = apiHeaders({ "x-client-ip": clientIp(request) });
  if (method === "POST") headers.set("content-type", "application/json");
  const upstream = await fetch(`${API_URL}/v1/clientes/pedidos/${path.map(encodeURIComponent).join("/")}`, {
    method,
    headers,
    body: method === "POST" ? (await request.text()) || "{}" : undefined,
    cache: "no-store",
  }).catch(() => null);
  if (!upstream) return apiError(502, "API_NO_DISPONIBLE", "El servidor no responde. Intenta de nuevo en un momento.");
  return new Response(upstream.body, {
    status: upstream.status,
    headers: { "content-type": upstream.headers.get("content-type") ?? "application/json", "cache-control": "no-store" },
  });
}

export const GET = (request: Request, ctx: { params: Promise<{ path: string[] }> }) => forward(request, ctx, "GET");
export const POST = (request: Request, ctx: { params: Promise<{ path: string[] }> }) => forward(request, ctx, "POST");
