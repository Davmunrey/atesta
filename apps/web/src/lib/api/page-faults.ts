import { api } from "@/lib/api/client";

const reported = new Set<string>();

/** Tells the team that a console page broke (launch-readiness spec, issue 772): the kind of error and the page, once per page load.
 *  Never the message, which can quote what a person typed. A report that fails is lost: it must not break the page again. */
export function reportPageFault(error: unknown, route: string): void {
  if (reported.has(route)) return;
  reported.add(route);
  const name = error instanceof Error ? error.name : "";
  const kind = /^[A-Za-z]{1,60}$/.test(name) ? name : "Error";
  api.POST("/api/v1/page-faults", { body: { kind, route } }).catch(() => undefined);
}
