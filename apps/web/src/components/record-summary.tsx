"use client";

import { useFormatter, useTranslations } from "next-intl";
import type { ApiToken } from "@/lib/api/tokens";
import type { AccessReviewSummary, Incident, Policy, TrainingCampaign } from "@/lib/api/routines";
import type { SupplierSummary } from "@/lib/api/suppliers";
import { incidentSummary, lastClosed, overdueTrainings, policySummary, reviewSummary, supplierSummary, tokenSummary } from "@/lib/summaries";
import { Badge, ClockBadge } from "@atesta/ui/badge";

/** What a register needs now: the figures that need action (written), or why nothing does.
 *  `late` when something is past its date; `clock` is the soonest running legal deadline, when one
 *  runs and nothing is overdue. */
export type RecordState = { needs: string[]; late: boolean; calm: string; clock?: string | null };

/** The one reading of each register, shared by its page and the home's Registros (console-unification spec). */
export function useRecordStates() {
  const t = useTranslations("summary");
  const format = useFormatter();
  const day = (iso: string) => format.dateTime(new Date(iso), { dateStyle: "medium" });
  const today = new Date().toISOString().slice(0, 10);
  const some = (...parts: (string | false)[]) => parts.filter((p): p is string => Boolean(p));
  return {
    policies: (list: Policy[]): RecordState => {
      const s = policySummary(list, today);
      return { needs: some(s.overdue > 0 && t("policies.overdue", { count: s.overdue }), s.unapproved > 0 && t("policies.unapproved", { count: s.unapproved })), late: s.overdue > 0, calm: t("policies.calm") };
    },
    access: (list: AccessReviewSummary[]): RecordState => {
      const s = reviewSummary(list, today);
      return { needs: some(s.late > 0 && t("access.late", { count: s.late }), s.pending > 0 && t("access.pending", { count: s.pending })), late: s.late > 0, calm: s.open > 0 || !s.lastClosed ? t("access.calmOpen") : t("access.calm", { date: day(s.lastClosed) }) };
    },
    training: (list: TrainingCampaign[]): RecordState => {
      const late = overdueTrainings(list, today);
      const closed = lastClosed(list);
      return { needs: some(late > 0 && t("training.late", { count: late })), late: late > 0, calm: closed === null || list.some((c) => !c.closed_at) ? t("training.calmOpen") : t("training.calm", { date: day(closed) }) };
    },
    incidents: (list: Pick<Incident, "closed_at" | "overdue" | "next_due_at">[]): RecordState => {
      const s = incidentSummary(list);
      return { needs: some(s.overdue > 0 && t("incidents.overdue", { count: s.overdue }), s.running > 0 && t("incidents.running", { count: s.running })), late: s.overdue > 0,
        calm: t("incidents.calm"), clock: s.overdue > 0 ? null : s.nextDue };
    },
    suppliers: (list: SupplierSummary[]): RecordState => {
      const s = supplierSummary(list, today);
      return { needs: some(s.rejected > 0 && t("suppliers.rejected", { count: s.rejected }), s.overdue > 0 && t("suppliers.overdue", { count: s.overdue }), s.expired > 0 && t("suppliers.expired", { count: s.expired }),
        s.unreviewed > 0 && t("suppliers.unreviewed", { count: s.unreviewed }), s.uncovered > 0 && t("suppliers.uncovered", { count: s.uncovered })), late: s.overdue > 0 || s.expired > 0,
        calm: t(s.active === 0 ? "suppliers.calmNone" : "suppliers.calm") };
    },
    tokens: (list: ApiToken[]): RecordState => {
      const s = tokenSummary(list, new Date());
      return { needs: some(s.active === 0 && t("tokens.none")), late: false, calm: t("tokens.calm") };
    },
  };
}

/** The state of a register as one badge: needs action (red only when something is late), a running
 *  clock's countdown, or nothing pending. It never says that the register is complete or recent: the sentence gives the date. */
export function RecordBadge({ state }: { state: RecordState }) {
  const c = useTranslations("console.kpi");
  if (state.clock) return <ClockBadge dueAt={state.clock} />;
  return state.needs.length > 0 ? <Badge state={state.late ? "recordsLate" : "recordsAct"}>{c("act")}</Badge> : <Badge state="recordsClear">{c("clear")}</Badge>;
}

/** The sentence: the figures that need action, inline, or why nothing does. */
export function useRecordSentence() {
  const t = useTranslations("summary");
  const format = useFormatter();
  return (state: RecordState) => state.needs.length > 0 ? t("needs", { list: format.list(state.needs, { type: "conjunction" }) }) : state.calm;
}

/** The records-page pattern (DESIGN.md): one sentence with only what needs action, then the register. */
export function RecordSummary({ state }: { state: RecordState }) {
  const sentence = useRecordSentence();
  return <p className="record-summary"><RecordBadge state={state} /> <span>{sentence(state)}</span></p>;
}
