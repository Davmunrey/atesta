/** The public self-diagnosis (landing-legal amendment A7, issue 686). Pure: it proposes, never decides (ADR-005). */
import type { EnsCatalog, EnsMeasure } from "./catalog/ens";

/** The table's word for a measure whose basis is the system's category, not some dimensions. */
const WHOLE_SYSTEM = "Todas";
const NOT_ASKED = "n.a.";

export type AppliedMeasure = { code: string; title: string; source: string; rule: string };
export type AppliedGroup = { prefix: string; title: string; measures: AppliedMeasure[] };

/**
 * The rule the selection table gives one measure for these levels, or null when it does not ask for
 * it: the reading of `atesta_core.applicability.propose`. `order` ranks the levels, lowest first, as
 * the table's three columns do. A level that is missing counts as unanswered, so it also gives null.
 */
export function ruleFor(measure: EnsMeasure, picked: Record<string, string>, order: string[]): string | null {
  const keys = measure.dimensions === WHOLE_SYSTEM ? Object.keys(picked) : measure.dimensions.split(" ");
  const ranks = keys.map((key) => order.indexOf(picked[key] ?? ""));
  if (ranks.length === 0 || ranks.some((rank) => rank < 0)) return null;
  const rule = measure.rules[Math.max(...ranks)]?.trim();
  return !rule || rule === NOT_ASKED ? null : rule;
}

/** The measures that apply, under the official groups; a group with none is left out. */
export function applicableGroups(catalog: EnsCatalog, picked: Record<string, string>, order: string[]): AppliedGroup[] {
  return catalog.frameworks.flatMap((f) => f.groups).map(({ prefix, title, measures }) => ({
    prefix, title,
    measures: measures.flatMap((m) => {
      const rule = ruleFor(m, picked, order);
      return rule === null ? [] : [{ code: m.code, title: m.title, source: m.source, rule }];
    }),
  })).filter((g) => g.measures.length > 0);
}

/** Tab-separated, so that a spreadsheet pastes one measure per row. A reinforcement ("+ R1") gets the
 *  table's own "aplica" in front: a cell that starts with "+" would be read as a formula. */
export function asSheet(header: string[], groups: AppliedGroup[]): string {
  return [header, ...groups.flatMap((g) => g.measures.map((m) => [m.code, m.title, m.rule.startsWith("+") ? `aplica ${m.rule}` : m.rule]))].map((row) => row.join("\t")).join("\n");
}

/** The five levels as a URL fragment, which the browser never sends: /ens hands them over with it. */
export const toFragment = (picked: Record<string, string>): string => new URLSearchParams(picked).toString();

/** The levels a fragment carries, or null unless it answers every question with a level of the table. */
export function fromFragment(hash: string, keys: string[], order: string[]): Record<string, string> | null {
  const params = new URLSearchParams(hash.replace(/^#/, ""));
  const picked = Object.fromEntries(keys.map((key) => [key, params.get(key) ?? ""]));
  return keys.length > 0 && Object.values(picked).every((level) => order.includes(level)) ? picked : null;
}
