import type { AuditQuestion } from "@/lib/api/audit-questions";

/** The conclusion that stands on a measure of a sample: asking again after it opens the measure. */
export function conclusionOf(q: AuditQuestion) {
  const last = q.messages.at(-1);
  return q.status === "resolved" && last?.conclusion ? last : null;
}

export function concludedOf(questions: AuditQuestion[]): { closed: number; insufficient: number } {
  const all = questions.map(conclusionOf).filter((c) => c !== null);
  return { closed: all.length, insufficient: all.filter((c) => c.conclusion === "insufficient").length };
}
