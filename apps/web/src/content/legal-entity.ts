/**
 * The legal identity behind the public site (landing-legal spec, LSSI art. 10). Every value marked
 * PENDIENTE is a placeholder the owner replaces; `pnpm check-legal` blocks a release while any is
 * left. Never fill these from memory or invent them.
 */
export const legalEntity = {
  name: "[PENDIENTE] Razón social",
  nif: "[PENDIENTE] NIF",
  address: "[PENDIENTE] Domicilio",
  registry: "[PENDIENTE] Datos registrales",
  email: "hello@atesta.cloud", // the owner's contact address (23/11/2026)
};

/** Where a security flaw is reported: the mailbox SECURITY.md and security.txt name. */
export const SECURITY_EMAIL = "security@atesta.cloud";
