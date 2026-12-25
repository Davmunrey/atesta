import frameworks from "@/content/frameworks.json";

/**
 * The public site's map (landing-legal amendment A3, issue 371). A page appears in the header and
 * footer only once it exists; each page batch flips its own flag, so no link ever lands on a 404.
 */
export const PAGES = { product: true, ens: true, security: true, consultancies: true, ensCheck: true, rehearsal: true, auditors: true, help: true, contact: true } as const;

export type MenuItem = { key: "assess" | "plan" | "risks" | "suppliers" | "routines" | "rehearsal" | "auditors" | "help" | "incidents" | "dossier" | "assistant" | "api" | "apiRef" | "mcp"; href: string };

const how = "/#how-it-works";
export const PRODUCT: { group: "prepare" | "respond" | "integrate"; items: MenuItem[] }[] = [
  { group: "prepare", items: [{ key: "assess", href: PAGES.product ? "/product#self-assessment" : how }, { key: "plan", href: "/product#plan" }, { key: "risks", href: "/product#risks" }, { key: "suppliers", href: "/product#suppliers" }, { key: "routines", href: PAGES.product ? "/product#records" : how }] },
  { group: "respond", items: [{ key: "rehearsal", href: "/audit-rehearsal" }, { key: "incidents", href: PAGES.product ? "/product#incidents" : how }, { key: "dossier", href: PAGES.product ? "/product#dossier" : how }, { key: "auditors", href: "/auditors" }] },
  { group: "integrate", items: [{ key: "assistant", href: PAGES.product ? "/product#assistant" : how }, { key: "api", href: PAGES.product ? "/product#api" : "/docs/api" }] },
];
export const DOCS: MenuItem[] = [{ key: "help", href: "/help" }, { key: "apiRef", href: "/docs/api" }, { key: "mcp", href: "/docs/mcp" }];
export const LINKS = [
  ...(PAGES.security ? [{ key: "security", href: "/security" }] : []),
  ...(PAGES.consultancies ? [{ key: "consultancies", href: "/consultancies" }] : []),
] as const;
/** One page for each framework, in the order of `content/frameworks.json` (A8, A10): the "Frameworks" menu and the footer list them. */
export const FRAMEWORKS = frameworks.map(({ key, href }) => ({ key: key as "iso27001" | "soc2" | "ens" | "nis2" | "dora" | "gdpr", href }));
/** The self-checks of the frameworks that list their questions there (A10). The ENS has its own, `/ens-check`. */
export const CHECKS = FRAMEWORKS.filter(({ key }) => frameworks.some((f) => f.key === key && f.check.length > 0)).map(({ key, href }) => ({ key, href: `${href}/self-check` }));
