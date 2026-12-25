import { type OutgoingLanguage, outgoing } from "@/components/outgoing";
import type { AuditQuestion, AuditSample } from "@/lib/api/audit-questions";
import type { Block, Cell, DocumentFile } from "@/lib/document";
import { localDay } from "@/lib/document/dates";
import { concludedOf, conclusionOf } from "@/lib/samples";
import { isoToday } from "@/lib/today";

/** The auditor's working paper of one sample: what was asked, what was answered and what they concluded (issue 816). */
export function sampleDocument(s: AuditSample, questions: AuditQuestion[], organization: string, language: OutgoingLanguage, timeZone: string | undefined): DocumentFile {
  const all = outgoing(language);
  const t = (key: Parameters<typeof words>[0], values?: Record<string, string | number>) => words(key, values);
  const format = new Intl.DateTimeFormat(language === "es" ? "es" : "en-GB", { dateStyle: "medium", timeStyle: "short", timeZone });
  const titleOf = (q: AuditQuestion) => (language === "es" ? q.title_es : q.title_en ?? q.title_es) ?? "";
  const { closed, insufficient } = concludedOf(questions);
  const rows: Cell[][] = questions.map((q) => {
    const conclusion = conclusionOf(q);
    return [q.requirement_code, titleOf(q), t(`state.${q.status}`), conclusion?.conclusion ? t(`conclusion.${conclusion.conclusion}`) : "", conclusion?.body ?? "",
      conclusion ? { date: localDay(conclusion.written_at, timeZone) } : null];
  });
  const table = { name: t("sheet"), columns: [t("measure"), t("measureTitle"), t("stateColumn"), t("conclusionColumn"), t("note"), t("closedOn")], rows };
  const turns = { name: t("thread"), columns: [t("measure"), t("when"), t("who"), t("text")],
    rows: questions.flatMap((q) => q.messages.map((m): Cell[] => [q.requirement_code, format.format(new Date(m.written_at)), t(`turn.${m.turn}`),
      [m.conclusion ? t(`conclusion.${m.conclusion}`) : "", m.body].filter(Boolean).join(": ")])) };
  const how = t(s.method, { count: questions.length, of: s.population.length });
  const facts: [string, string | number][] = [[t("framework"), s.framework_name], [t("requestedOn"), format.format(new Date(s.created_at))], [t("reason"), s.reason], [t("how"), how],
    ...(s.seed ? [[t("seed"), s.seed] as [string, string]] : []), [t("progress"), t("progressValue", { closed, count: questions.length, insufficient })]];
  const blocks: Block[] = [{ kind: "facts", items: facts }, { kind: "heading", level: 2, text: t("results") }, { kind: "table", table },
    { kind: "heading", level: 2, text: t("thread") }, { kind: "table", table: turns },
    { kind: "heading", level: 2, text: t("population") }, { kind: "text", text: s.population.join(", ") },
    { kind: "signature", labels: [t("signer"), t("signature")] }];
  return { name: `${t("fileName")} ${s.title}`, stamp: isoToday(), title: s.title, subtitle: t("subtitle", { organization }), notice: t("notice"), notes: [], lang: language,
    blocks, sheets: [table, turns, { name: t("facts"), columns: [t("fact"), t("value")], rows: facts }], flat: table };

  function words(key: string, values?: Record<string, string | number>): string {
    return all(`auditSample.${key}` as Parameters<typeof all>[0], values as never);
  }
}
