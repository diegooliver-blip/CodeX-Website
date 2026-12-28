import { randomUUID } from "node:crypto";
import { expect, test } from "@playwright/test";

/**
 * From quote to panel: the team creates an order, the client pays the down payment on the public link
 * (mock gateway), opens the access link, sees the project and asks for a meeting.
 * Needs PAYMENT_PROVIDER=mock (the docker-compose default) and the E2E admin.
 */
const EMAIL = process.env.E2E_ADMIN_EMAIL ?? "admin@codexai.com";
const PASSWORD = process.env.E2E_ADMIN_PASSWORD ?? "codex-admin-2026";
const CLIENT_PASSWORD = "Portal-Prueba-Segura-26";

test("an order is quoted, paid and becomes a client panel", async ({ page, browser }, info) => {
  test.setTimeout(150_000);
  page.setDefaultTimeout(15_000);
  const id = randomUUID().slice(0, 8);
  const email = `pedido.${id}@example.com`;
  const concepto = `Agente de atención ${id}`;
  const shot = (name: string, p = page) => p.screenshot({ path: info.outputPath(`${name}.png`), fullPage: true });

  // Team: quote.
  await page.goto("/portal/login");
  await page.getByLabel("Correo").fill(EMAIL);
  await page.getByLabel("Contraseña").fill(PASSWORD);
  await page.getByRole("button", { name: "Ingresar" }).click();
  await page.waitForURL(/\/portal$/);
  await page.goto("/portal/pedidos");
  await page.getByLabel("Correo del cliente").fill(email);
  await page.getByLabel("Nombre", { exact: true }).fill("Mariana Prueba");
  await page.getByLabel(/^Concepto/).fill(concepto);
  await page.getByLabel(/^Total del proyecto/).fill("40000");
  await page.getByLabel(/^Anticipo a cobrar hoy/).fill("20000");
  await page.getByRole("button", { name: "Crear link de pago" }).click();
  await expect(page.getByText("Link listo para Mariana Prueba")).toBeVisible();
  const link = await page.getByText(/\/pagar\//).first().innerText();
  await shot("1-pedido");

  // Client: pays from their own browser, without an account.
  const client = await browser.newContext({ baseURL: info.project.use.baseURL });
  const c = await client.newPage();
  c.setDefaultTimeout(15_000);
  await c.goto(new URL(link).pathname);
  await expect(c.getByRole("heading", { name: concepto })).toBeVisible();
  await expect(c.getByText("$20,000").first()).toBeVisible();
  const pay = c.getByRole("button", { name: /^Pagar/ });
  await shot("2-pago", c);
  await expect(pay).toBeEnabled({ timeout: 20_000 }); // waits for the Turnstile token
  await pay.click();
  await expect(c.getByText("Pasarela de prueba")).toBeVisible();
  await c.getByRole("button", { name: "Aprobar pago" }).click();
  await expect(c.getByText("Pago recibido")).toBeVisible();
  await expect(c.getByText("Anticipo pagado")).toBeVisible();
  await shot("3-pagado", c);

  // Team: the order is paid and gives a fresh access link.
  await page.reload();
  const row = page.getByRole("row").filter({ hasText: email });
  await expect(row.getByText("Pagado", { exact: true })).toBeVisible();
  const [res] = await Promise.all([
    page.waitForResponse((r) => r.url().endsWith("/acceso")),
    row.getByRole("button", { name: "Link de acceso" }).click(),
  ]);
  const access = new URL((await res.json()).enlace);

  // Client: activates the account and lands on the project.
  await c.goto(access.pathname + access.search);
  await c.getByLabel("Nueva contraseña").fill(CLIENT_PASSWORD);
  await c.getByLabel("Confirma la contraseña").fill(CLIENT_PASSWORD);
  const submit = c.getByRole("button", { name: /Activar mi cuenta/ });
  await expect(submit).toBeEnabled({ timeout: 20_000 });
  await submit.click();
  await expect(c.getByRole("heading", { name: "Hola, Mariana." })).toBeVisible({ timeout: 20_000 });
  await expect(c.getByRole("heading", { name: concepto })).toBeVisible();
  await expect(c.getByRole("progressbar", { name: "Porcentaje pagado" })).toHaveAttribute("aria-valuenow", "50");
  await expect(c.getByText("Recibimos tu pago y arrancamos")).toBeVisible();
  await expect(c.getByRole("button", { name: "Pagar saldo" })).toBeVisible();
  await shot("4-panel", c);

  // Client: asks for a meeting from the panel.
  await c.getByLabel("Opción 1").fill(`${new Date(Date.now() + 3 * 86_400_000).toISOString().slice(0, 10)}T11:00`);
  await c.getByLabel("¿De qué quieres hablar?").fill("Revisar el flujo de mensajes");
  await c.getByRole("button", { name: "Solicitar reunión" }).click();
  await expect(c.getByRole("list", { name: "Tus solicitudes" })).toContainText("Videollamada");

  await c.setViewportSize({ width: 390, height: 844 });
  expect(await c.evaluate(() => document.documentElement.scrollWidth - window.innerWidth)).toBeLessThanOrEqual(0);
  await shot("5-panel-movil", c);
  await client.close();

  // Team: the new project is ready to receive progress notes.
  await page.goto("/portal/avances");
  await expect(page.getByText(concepto).first()).toBeVisible();
  await shot("6-avances");
});
