/**
 * Audit actions as people read them (ui-polish spec, readable activity). Message keys cannot hold
 * dots, so "requirement.assessed" is stored as "requirement_assessed". An action without a label
 * reads as "Other action"; the code itself is never shown to a person.
 */
type Translate = ((key: string) => string) & { has: (key: string) => boolean };

export function activityLabel(t: Translate, action: string): string {
  const key = `actions.${action.replaceAll(".", "_")}`;
  return t.has(key) ? t(key) : t("unknown");
}

const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;

/** What an action was done to, as a person reads it: a framework by its name, a measure by its code and
 *  its framework. Database ids mean nothing here, and a framework key waits for its name. */
export function activityTarget(target: string | null | undefined, frameworks: ReadonlyMap<string, string>): string | null {
  if (!target || UUID.test(target)) return null;
  const [key = "", ...code] = target.split(":");
  if (code.length > 0) return [code.join(":"), frameworks.get(key)].filter(Boolean).join(" · ");
  return frameworks.get(target) ?? (target.includes(".") ? target : null);
}

/** Consecutive rows that read the same become one with its count, so nothing that happened is hidden. */
export function foldRepeated<T>(events: T[], reads: (event: T) => string): { event: T; count: number }[] {
  const rows: { event: T; count: number; text: string }[] = [];
  for (const event of events) {
    const text = reads(event);
    const last = rows.at(-1);
    if (last?.text === text) last.count += 1; else rows.push({ event, count: 1, text });
  }
  return rows.map(({ event, count }) => ({ event, count }));
}
