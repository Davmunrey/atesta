import type { components } from "@/lib/api/schema";
import { addDays } from "@/lib/today";
import { orgAccessReview, orgAiSystem, orgActivityRecord, orgAudit, orgClientQuestionnaire, orgConnections, orgContinuityService, orgFramework, orgFrameworks, orgIncident, orgLawChanges, orgMeasure, orgMeeting, orgObjective, orgPolicy, orgPrivacy, orgPrivacyRequest, orgRisk, orgRiskAnalysis, orgSupplier, orgTrainingCampaign } from "@/lib/org";

/** The plan's arithmetic (work-plan spec): dates are ISO days, compared as text and placed as percentages. */
export type PlanItem = components["schemas"]["PlanItem"];
export type Milestone = components["schemas"]["Milestone"];

/** One line of the plan: a piece of work, or the measures of one framework given to one person for one date. */
export type PlanLine = { key: string; items: PlanItem[] };
export type Group = { key: string; lines: PlanLine[]; count: number };
export type Only = "late" | "week" | "unowned" | "undated";

const WEEK_DAYS = 7;
/** From this many measures alike, one line stands for them all. */
export const JOIN_FROM = 4;
/** What the catalog writes: Spanish official text stays Spanish. The rest are the customer's own words. */
const CATALOG = new Set(["measure", "control_review"]);

const time = (iso: string) => Date.parse(`${iso}T00:00:00Z`);
/** The first day of the month `months` away from the one `day` is in. */
export function monthStart(day: string, months = 0): string {
  const count = Number(day.slice(0, 4)) * 12 + Number(day.slice(5, 7)) - 1 + months;
  return `${Math.floor(count / 12)}-${String((count % 12) + 1).padStart(2, "0")}-01`;
}

export const isLate = (i: PlanItem, today: string) => Boolean(i.overdue || (i.due_on && i.due_on < today));
const TESTS: Record<Only, (i: PlanItem, today: string) => boolean> = {
  late: isLate,
  week: (i, today) => Boolean(i.due_on && i.due_on >= today && !i.overdue && i.due_on <= addDays(today, WEEK_DAYS)),
  unowned: (i) => !i.owner_user_id,
  undated: (i) => !i.due_on,
};
export const ONLY = Object.keys(TESTS) as Only[];
export const fits = (i: PlanItem, only: Only, today: string) => TESTS[only](i, today);

/** Who the list is about: everybody, a person, nobody in charge, or what `me` gave to somebody else. */
export function isFor(i: PlanItem, person: string, me: string): boolean {
  if (person === "all") return true;
  if (person === "none") return !i.owner_user_id;
  if (person === "given") return Boolean(i.owner_user_id) && i.owner_user_id !== me && i.given_by === me;
  return i.owner_user_id === person;
}

export function titleOf(i: PlanItem): { text: string; lang?: "es" } {
  if (i.title_en) return { text: i.title_en };
  return { text: i.title_es, lang: CATALOG.has(i.kind) ? "es" : undefined };
}

const itemKey = (i: PlanItem) => [i.kind, i.action_id ?? i.record?.id ?? i.owned_in?.id ?? i.framework_key ?? "", i.code ?? i.title_es, i.due_at ?? i.due_on ?? "", i.clock?.en ?? ""].join(":");

/** Items in order, with the measures that share framework, person and date in one line when they are many. */
export function join(items: PlanItem[]): PlanLine[] {
  const alike = new Map<string, PlanItem[]>();
  const keyOf = (i: PlanItem) => i.kind === "measure" ? `measures:${i.framework_key}:${i.owner_user_id}:${i.due_on}` : null;
  for (const i of items) {
    const key = keyOf(i);
    if (key) alike.set(key, [...(alike.get(key) ?? []), i]);
  }
  const lines: PlanLine[] = [];
  const placed = new Set<string>();
  items.forEach((i, at) => {
    const key = keyOf(i);
    const same = key ? alike.get(key)! : [];
    if (!key || same.length < JOIN_FROM) lines.push({ key: `${itemKey(i)}:${at}`, items: [i] });
    else if (!placed.has(key)) { placed.add(key); lines.push({ key, items: same }); }
  });
  return lines;
}

const grouped = (items: PlanItem[], keyOf: (i: PlanItem) => string) => {
  const groups = new Map<string, PlanItem[]>();
  for (const i of items) groups.set(keyOf(i), [...(groups.get(keyOf(i)) ?? []), i]);
  return [...groups].map(([key, list]) => ({ key, lines: join(list), count: list.length }));
};

/** "late", then each month as its first day, then "undated". */
export function byMonth(items: PlanItem[], today: string): Group[] {
  const rank = (key: string) => key === "late" ? "0" : key === "undated" ? "9" : `1${key}`;
  return grouped(items, (i) => !i.due_on ? "undated" : isLate(i, today) ? "late" : monthStart(i.due_on)).sort((a, b) => rank(a.key).localeCompare(rank(b.key)));
}

/** Whoever is looking first, the others by name, and at the end what nobody has ("none"). */
export function byPerson(items: PlanItem[], me: string, nameOf: (id: string) => string): Group[] {
  const rank = (key: string) => key === me ? "0" : key === "none" ? "2" : `1${nameOf(key)}`;
  return grouped(items, (i) => i.owner_user_id ?? "none").sort((a, b) => rank(a.key).localeCompare(rank(b.key)));
}

/** The months drawn: from this one, or the one before when something from it is late. */
export type Span = { start: string; end: string; months: string[] };
export function spanOf(items: PlanItem[], today: string, months: number): Span {
  const early = items.some((i) => i.due_on && i.due_on < monthStart(today)) ? -1 : 0;
  const start = monthStart(today, early);
  return { start, end: monthStart(today, months), months: Array.from({ length: months - early }, (_, n) => monthStart(start, n)) };
}

/** Where a day falls, as a percentage of the months drawn; outside them it stays at the edge. */
export function at(day: string, span: Span): number {
  const part = (time(day) - time(span.start)) / (time(span.end) - time(span.start));
  return Math.round(Math.min(1, Math.max(0, part)) * 10_000) / 100;
}

/** A bar from when the work starts, or was given, to its date; a mark where only the date is known. */
export type Mark = { left: number; width: number; beyond: boolean };
export function markOf(i: PlanItem, span: Span): Mark | null {
  if (!i.due_on) return null;
  const from = i.starts_on ?? i.since ?? null;
  const beyond = i.due_on >= span.end;
  if (from !== null && from >= span.end) return { left: 100, width: 0, beyond };
  const right = at(i.due_on < span.end ? addDays(i.due_on, 1) : i.due_on, span); // the due day counts whole
  if (from === null || from > i.due_on || i.due_on < span.start) return { left: beyond ? 100 : at(i.due_on, span), width: 0, beyond };
  const left = at(from, span);
  return { left, width: Math.round((right - left) * 100) / 100, beyond };
}

const PAGES = { policy: orgPolicy, access_review: orgAccessReview, training: orgTrainingCampaign, supplier: orgSupplier, internal_audit: orgAudit,
  continuity: orgContinuityService, risk_analysis: orgRiskAnalysis, incident: orgIncident,
  meeting: orgMeeting, privacy_request: orgPrivacyRequest, processing_activity: orgActivityRecord, client_questionnaire: orgClientQuestionnaire, ai_system: orgAiSystem };
/** A record's own page. */
export const recordPage = (orgId: string, kind: keyof typeof PAGES, id: string): string => PAGES[kind](orgId, id);

/** Where a piece of work is done. */
export function placeOf(orgId: string, i: PlanItem): string | null {
  if (i.owned_in) {
    const { kind, id } = i.owned_in;
    return kind === "risk" ? orgRisk(orgId, id) : kind === "objective" ? orgObjective(orgId, id) : `${orgSupplier(orgId, id)}#followups`;
  }
  if (i.record) return recordPage(orgId, i.record.kind, i.record.id);
  if (i.kind === "measure") return orgMeasure(orgId, i.framework_key!, i.code!);
  if (i.risk_id) return `${orgRisk(orgId, i.risk_id)}#tasks`;
  if (i.framework_key) return `${orgFramework(orgId, i.framework_key)}#corrective-actions`;
  const places: Record<string, (orgId: string) => string> = { control_review: orgFrameworks, law_change: orgLawChanges, privacy_register_review: orgPrivacy, evidence_renewal: (org) => `${orgConnections(org)}#by-hand` };
  return places[i.kind]?.(orgId) ?? null;
}
