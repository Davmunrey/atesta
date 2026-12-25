import frameworks from "@/content/frameworks.json";

/**
 * The public site's map (landing-legal amendment A3, issue 371). A page appears in the header and
 * footer only once it exists; each page batch flips its own flag, so no link ever lands on a 404.
 */
export const PAGES = { producto: true, ens: true, seguridad: true, consultoras: true, diagnostico: true, simulacro: true, auditores: true, ayuda: true, contacto: true } as const;

export type MenuItem = { key: "assess" | "plan" | "risks" | "suppliers" | "routines" | "rehearsal" | "auditors" | "help" | "incidents" | "dossier" | "assistant" | "api" | "apiRef" | "mcp"; href: string };

const how = "/#como-funciona";
export const PRODUCT: { group: "prepare" | "respond" | "integrate"; items: MenuItem[] }[] = [
  { group: "prepare", items: [{ key: "assess", href: PAGES.producto ? "/producto#autoevaluacion" : how }, { key: "plan", href: "/producto#plan" }, { key: "risks", href: "/producto#riesgos" }, { key: "suppliers", href: "/producto#proveedores" }, { key: "routines", href: PAGES.producto ? "/producto#registros" : how }] },
  { group: "respond", items: [{ key: "rehearsal", href: "/simulacro" }, { key: "incidents", href: PAGES.producto ? "/producto#incidentes" : how }, { key: "dossier", href: PAGES.producto ? "/producto#dossier" : how }, { key: "auditors", href: "/auditores" }] },
  { group: "integrate", items: [{ key: "assistant", href: PAGES.producto ? "/producto#asistente" : how }, { key: "api", href: PAGES.producto ? "/producto#api" : "/docs/api" }] },
];
export const DOCS: MenuItem[] = [{ key: "help", href: "/ayuda" }, { key: "apiRef", href: "/docs/api" }, { key: "mcp", href: "/docs/mcp" }];
export const LINKS = [
  ...(PAGES.seguridad ? [{ key: "security", href: "/seguridad" }] : []),
  ...(PAGES.consultoras ? [{ key: "consultancies", href: "/consultoras" }] : []),
] as const;
/** One page for each framework, the ENS first (A8): the "Normas" menu and the footer list them. */
export const FRAMEWORKS = frameworks.map(({ key, href }) => ({ key: key as "ens" | "iso27001" | "nis2" | "dora" | "gdpr", href }));
