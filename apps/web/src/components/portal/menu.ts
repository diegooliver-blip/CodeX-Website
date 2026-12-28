/**
 * One menu for the whole workspace. CodeX Central (another repo) renders the same list from its
 * src/ui/menu.ts: change both together. Every thing lives in exactly one place.
 */
export type Item = [key: string, label: string, href: string];
const central = (s = "") => `/portal/central/panel${s}`;

export const GROUPS: [string, Item[]][] = [
  ["", [["hoy", "Hoy", central()], ["oportunidades", "Mejoras", central("/oportunidades")], ["indicadores", "Indicadores", central("/indicadores")]]],
  ["Atraer", [["contenido", "Contenido", central("/contenido")], ["anuncios", "Anuncios", central("/anuncios")], ["landing", "Visitas del sitio", central("/landing")]]],
  ["Buscar", [["empresas", "Empresas", central("/empresas")]]],
  ["Conversar", [["bandeja", "Bandeja", central("/bandeja")], ["agente", "Agente de mensajes", central("/agente")], ["seguimientos", "Seguimientos", central("/seguimientos")]]],
  ["Vender", [["prospectos", "Prospectos", central("/prospectos")], ["agenda", "Agenda", central("/agenda")], ["pedidos", "Links de pago", "/portal/pedidos"]]],
  ["Entregar", [["clientes", "Clientes", central("/clientes")], ["avances", "Avances", "/portal/avances"], ["ventas", "Ingresos", central("/ventas")]]],
  ["Sitio", [["cursos", "Cursos", "/portal/cursos"], ["conocimiento", "Asistente del sitio", "/portal/conocimiento"]]],
];
export const FOOTER: Item[] = [["ajustes", "Ajustes", central("/ajustes")], ["seguridad", "Seguridad", "/portal/seguridad"]];

/** What a non-admin team member can open; the API enforces it. */
export const EDITOR_KEYS = new Set(["cursos", "conocimiento", "seguridad"]);
export const HOME = { admin: central(), editor: "/portal/cursos" };
