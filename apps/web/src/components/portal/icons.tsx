/** Same line icons as CodeX Central. */
const PATHS: Record<string, string> = {
  hoy: "M3 11 12 4l9 7M5 10v10h14V10M10 20v-6h4v6", contenido: "M4 5h16v14H4zM10 9.5v5l4-2.5z", anuncios: "M4 10v4h3l8 4V6l-8 4zM18.5 9.5a4 4 0 0 1 0 5M8 14l1 5h2", landing: "M3 5h18v14H3zM3 9h18M7 13h6M7 16h4",
  bandeja: "M4 5h16v11H9l-5 4z", seguimientos: "M3 6h18v12H3zM3 7l9 6 9-6", agente: "M6 8h12v10H6zM12 8V4M9.5 12.5v1M14.5 12.5v1M3 12v3M21 12v3", prospectos: "M4 5h4v14H4zM10 5h4v9h-4zM16 5h4v6h-4z",
  agenda: "M4 6h16v14H4zM4 10h16M8 3v4M16 3v4", ventas: "M4 19V5M4 19h16M8 15l4-5 3 3 5-7", clientes: "M9 11a3.5 3.5 0 1 0 0-7 3.5 3.5 0 0 0 0 7zM2.5 20c.5-4 3-6 6.500-6s6 2 6.500 6M16 4.500a3.500 3.500 0 0 1 0 6M18 14.500c2 .8 3.200 2.700 3.500 5.500",
  pedidos: "M10 14a4 4 0 0 0 6 .5l3-3a4 4 0 0 0-6-6l-1 1M14 10a4 4 0 0 0-6-.5l-3 3a4 4 0 0 0 6 6l1-1", avances: "M9 6h11M9 12h11M9 18h11M4 6l1 1 2-2M4 12l1 1 2-2M4 18l1 1 2-2", cursos: "M4 5h7v14H4zM13 5h7v14h-7zM15.500 9h2M6.500 9h2", conocimiento: "M4 5h16v11H9l-5 4zM9.500 9a2.500 2.500 0 1 1 2.500 2.500M12 13.500v.2", seguridad: "M12 3l7 3v5c0 5-3 8-7 10-4-2-7-5-7-10V6zM9 12l2 2 4-4",
  empresas: "M12 21a9 9 0 1 0-9-9M12 16a4 4 0 1 0-4-4M12 12l7-7",
  indicadores: "M5 20V11M12 20V4M19 20v-6", oportunidades: "M9 18h6M10 21h4M12 3a6 6 0 0 0-3.500 10.900V15h7v-1.100A6 6 0 0 0 12 3z", ajustes: "M4 7h9M17 7h3M4 17h3M11 17h9M15 4.500v5M9 14.500v5", buscar: "M11 18a7 7 0 1 0 0-14 7 7 0 0 0 0 14zM16 16l5 5", menu: "M4 7h16M4 12h16M4 17h16", cerrar: "M6 6l12 12M18 6 6 18", pago: "M3 6h18v12H3zM12 14.500a2.500 2.500 0 1 0 0-5 2.500 2.500 0 0 0 0 5z", tarea: "M4 12l5 5L20 6", video: "M3 7h12v10H3zM15 11l6-3v8l-6-3",
};

export const Icon = ({ name }: { name: string }) => (
  <svg className="ico" viewBox="0 0 24 24" aria-hidden="true"><path d={PATHS[name] ?? PATHS.hoy} /></svg>
);
