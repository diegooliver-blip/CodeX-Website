import { expect, test, type Page } from "@playwright/test";

/** The shared menu, without the API: the session cookie only has to exist and the answers are mocked. */
async function as(page: Page, role: "admin" | "editor", baseURL: string) {
  await page.context().addCookies([{ name: "codex_at", value: "token-de-prueba", url: baseURL }]);
  await page.route("**/api/portal/**", (r) => {
    const path = new URL(r.request().url()).pathname.replace("/api/portal/", "");
    return r.fulfill({ json: path === "me" ? { name: "Prueba", email: "p@example.com", role, mfa: false } : path === "avances/borradores" ? [] : [] });
  });
  await page.route("**/portal/central/api/pendientes", (r) => r.fulfill({ json: { bandeja: 5 } }));
  await page.route("**/portal/central/panel**", (r) => r.fulfill({ contentType: "text/html", body: "<h1>Central</h1>" }));
}

test("@mobile the owner sees one menu with nothing repeated", async ({ page, baseURL, isMobile }, info) => {
  await as(page, "admin", baseURL!);
  for (const [path, title] of [["pedidos", "Links de pago"], ["avances", "Avances"], ["cursos", "Cursos"], ["conocimiento", "Asistente del sitio"], ["seguridad", "Seguridad"]]) {
    await page.goto(`/portal/${path}`);
    await expect(page.getByRole("heading", { name: title, level: 1 })).toBeVisible();
    expect(await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth)).toBeLessThanOrEqual(0);
    await page.screenshot({ path: info.outputPath(`${path}.png`), fullPage: true });
  }
  if (isMobile) await page.getByRole("button", { name: "Abrir menú" }).click();
  const menu = page.getByRole("navigation", { name: "Principal" });
  await expect(menu.getByRole("link", { name: /Bandeja/ })).toContainText("5");
  const labels = (await menu.getByRole("link").allInnerTexts()).map((t) => t.replace(/\s*\d+$/, ""));
  expect(labels).toHaveLength(18);
  expect(new Set(labels).size).toBe(labels.length);
  expect(labels).not.toContain("Leads");
});

test("a prospect from Central arrives filled in", async ({ page, baseURL }) => {
  await as(page, "admin", baseURL!);
  await page.goto("/portal/pedidos#email=ana%40example.com&nombre=Ana+Prueba&empresa=Taller");
  await expect(page.getByLabel("Correo del cliente")).toHaveValue("ana@example.com");
  await expect(page.getByLabel("Nombre", { exact: true })).toHaveValue("Ana Prueba");
  await expect(page.getByLabel("Empresa")).toHaveValue("Taller");
  await expect(page).toHaveURL(/\/portal\/pedidos$/);
});

test("editing a failed payment link sends a new order, retrying it does not", async ({ page, baseURL }) => {
  await as(page, "admin", baseURL!);
  const keys: string[] = [];
  await page.route("**/api/portal/pedidos", (r) => {
    if (r.request().method() !== "POST") return r.fallback();
    keys.push(r.request().headers()["idempotency-key"]);
    return r.fulfill({ status: 503, json: { detail: "Sin servicio" } });
  });
  await page.goto("/portal/pedidos#email=ana%40example.com&nombre=Ana");
  await expect(page.getByLabel("Correo del cliente")).toHaveValue("ana@example.com");
  const send = page.getByRole("button", { name: "Crear link de pago" });
  await page.getByLabel("Total del proyecto (MXN)").fill("40000");
  for (const n of [1, 2]) { await send.click(); await expect.poll(() => keys.length).toBe(n); await expect(send).toBeEnabled(); }
  await page.getByLabel("Total del proyecto (MXN)").fill("45000");
  await send.click();
  await expect.poll(() => keys.length).toBe(3);
  expect(keys[1]).toBe(keys[0]);
  expect(keys[2]).not.toBe(keys[0]);
});

test("a failed logout says so", async ({ page, baseURL }) => {
  await as(page, "admin", baseURL!);
  await page.route("**/api/auth/logout", (r) => r.abort());
  await page.goto("/portal/pedidos");
  await page.getByRole("button", { name: "Cerrar sesión" }).click();
  await expect(page.getByText("No se pudo cerrar la sesión")).toBeVisible();
  await expect(page).toHaveURL(/\/portal\/pedidos$/);
});

test("each role lands where it works", async ({ page, baseURL }) => {
  await as(page, "admin", baseURL!);
  await page.goto("/portal");
  await page.waitForURL(/\/portal\/central\/panel$/);
});

test("an editor only sees their sections", async ({ page, baseURL }) => {
  await as(page, "editor", baseURL!);
  await page.goto("/portal");
  await page.waitForURL(/\/portal\/cursos$/);
  await expect(page.getByRole("navigation", { name: "Principal" }).getByRole("link")).toHaveText(["Cursos", "Asistente del sitio"]);
});

test("the old leads address leads to prospects", async ({ request }) => {
  const r = await request.get("/portal/leads", { maxRedirects: 0 });
  expect(r.status()).toBe(307);
  expect(r.headers().location).toBe("/portal/central/panel/prospectos");
});
