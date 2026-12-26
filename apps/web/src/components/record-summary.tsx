"use client";

import { useFormatter, useTranslations } from "next-intl";
import type { ApiToken } from "@/lib/api/tokens";
import type { AccessReviewSummary, Incident, Policy, TrainingCampaign } from "@/lib/api/routines";
import type { AiSystem } from "@/lib/api/ai-systems";
import type { AssetInventory } from "@/lib/api/assets";
import type { AuditSummary } from "@/lib/api/audits";
import type { ContinuitySummary } from "@/lib/api/continuity";
import type { MeetingSummary, ObjectiveSummary } from "@/lib/api/governance";
import type { PrivacyRequestSummary, ProcessingRegister } from "@/lib/api/privacy";
import type { RiskAnalysisSummary } from "@/lib/api/risk";
import type { RiskRegister } from "@/lib/api/risk-register";
import type { SupplierSummary } from "@/lib/api/suppliers";
import { auditSummary, continuitySummary, governanceSummary, incidentSummary, lastClosed, overdueTrainings, policySummary, privacySummary, registerSummary, reviewSummary, riskSummary, sentenceCase, supplierSummary, tokenSummary } from "@/lib/summaries";
import { Badge, ClockBadge } from "@atesta/ui/badge";
import { isoToday } from "@/lib/today";

/** What a register needs now: the figures that need action (written), or why nothing does.
 *  `late` when something is past its date; `clock` is the soonest running legal deadline, when one
 *  runs and nothing is overdue; `open` when work is under way within its dates. */
export type RecordState = { needs: string[]; late: boolean; calm: string; clock?: string | null; open?: boolean };

/** The one reading of each register, shared by its page and the home's Registros (console-unification spec). */
export function useRecordStates() {
  const t = useTranslations("summary");
  const format = useFormatter();
  const day = (iso: string) => format.dateTime(new Date(iso), { dateStyle: "medium" });
  const today = isoToday();
  const some = (...parts: (string | false)[]) => parts.filter((p): p is string => Boolean(p));
  return {
    policies: (list: Policy[]): RecordState => {
      const s = policySummary(list, today);
      return { needs: some(s.overdue > 0 && t("policies.overdue", { count: s.overdue }), s.unapproved > 0 && t("policies.unapproved", { count: s.unapproved }), s.changed > 0 && t("policies.changed", { count: s.changed })), late: s.overdue > 0, calm: t("policies.calm") };
    },
    access: (list: AccessReviewSummary[], changed = 0): RecordState => { // systems with changes that nobody confirmed
      const s = reviewSummary(list, today);
      return { needs: some(s.late > 0 && t("access.late", { count: s.late }), s.pending > 0 && t("access.pending", { count: s.pending }), s.contradicted > 0 && t("access.contradicted", { count: s.contradicted }), s.unproved > 0 && t("access.unproved", { count: s.unproved }), changed > 0 && t("access.changed", { count: changed })), late: s.late > 0, open: s.open > 0, calm: s.open > 0 || !s.lastClosed ? t("access.calmOpen") : t("access.calm", { date: day(s.lastClosed) }) };
    },
    training: (list: TrainingCampaign[]): RecordState => {
      const late = overdueTrainings(list, today);
      const closed = lastClosed(list);
      return { needs: some(late > 0 && t("training.late", { count: late })), late: late > 0, open: list.some((c) => !c.closed_at), calm: closed === null || list.some((c) => !c.closed_at) ? t("training.calmOpen") : t("training.calm", { date: day(closed) }) };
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
    lawChanges: (pending: number): RecordState => ({ needs: some(pending > 0 && t("lawChanges.pending", { count: pending })), late: false, calm: t("lawChanges.calm") }),
    audits: (list: AuditSummary[]): RecordState => {
      const s = auditSummary(list, today);
      return { needs: some(s.overdue > 0 && t("audits.overdue", { count: s.overdue }), s.unanswered > 0 && t("audits.unanswered", { count: s.unanswered }), s.toCheck > 0 && t("audits.toCheck", { count: s.toCheck })), late: s.overdue > 0,
        calm: t(s.planned === 0 ? "audits.calmNone" : "audits.calm") };
    },
    continuity: (list: ContinuitySummary[]): RecordState => {
      const s = continuitySummary(list, today);
      return { needs: some(s.unapproved > 0 && t("continuity.unapproved", { count: s.unapproved }), s.reviews > 0 && t("continuity.reviews", { count: s.reviews }),
        s.untested > 0 && t("continuity.untested", { count: s.untested }), s.tests > 0 && t("continuity.tests", { count: s.tests }),
        s.failed > 0 && t("continuity.failed", { count: s.failed }), s.problems > 0 && t("continuity.problems", { count: s.problems })), late: s.reviews > 0 || s.tests > 0,
        calm: t(s.active === 0 ? "continuity.calmNone" : "continuity.calm") };
    },
    risks: (list: RiskAnalysisSummary[]): RecordState => {
      const s = riskSummary(list, today);
      return { needs: some(s.overdue > 0 && t("risks.overdue", { count: s.overdue }), s.open > 0 && t("risks.open", { count: s.open })), late: s.overdue > 0, calm: t("risks.calm") };
    },
    register: (r: RiskRegister): RecordState => {
      const s = registerSummary(r);
      return { needs: some(s.overdue > 0 && t("register.overdue", { count: s.overdue }), s.above > 0 && t("register.above", { count: s.above }),
        s.unevaluated > 0 && t("register.unevaluated", { count: s.unevaluated })), late: s.overdue > 0, calm: t("register.calm") };
    },
    governance: (objectives: ObjectiveSummary[], meetings: MeetingSummary[]): RecordState => {
      const s = governanceSummary(objectives, meetings, today);
      return { needs: some(s.late > 0 && t("governance.late", { count: s.late }), s.offTarget > 0 && t("governance.offTarget", { count: s.offTarget }), s.unmeasured > 0 && t("governance.unmeasured", { count: s.unmeasured }),
        s.unapproved > 0 && t("governance.unapproved", { count: s.unapproved })), late: s.late > 0, calm: t("governance.calm") };
    },
    privacy: (register: ProcessingRegister, requests: PrivacyRequestSummary[]): RecordState => {
      const s = privacySummary(register, requests, today);
      return { needs: some(s.overdue > 0 && t("privacy.overdue", { count: s.overdue }), s.confirmationOverdue && t("privacy.confirmationOverdue"),
        s.unconfirmed && t("privacy.unconfirmed"), s.incomplete > 0 && t("privacy.incomplete", { count: s.incomplete }),
        s.held > 0 && t("privacy.held", { count: s.held }), s.reviewOverdue > 0 && t("privacy.reviewOverdue", { count: s.reviewOverdue })), late: s.overdue > 0 || s.confirmationOverdue || s.reviewOverdue > 0,
        open: s.open > 0, calm: s.open > 0 ? t("privacy.calmOpen", { count: s.open }) : t("privacy.calm") };
    },
    assets: ({ assets }: AssetInventory): RecordState => {
      const unowned = assets.filter((a) => !a.ended_on && !a.owner).length;
      return { needs: some(unowned > 0 && t("assets.unowned", { count: unowned })), late: false, calm: t("assets.calm") };
    },
    aiSystems: (list: AiSystem[]): RecordState => {
      const used = list.filter((s) => s.use === "in_use");
      const count = (state: AiSystem["state"]) => used.filter((s) => s.state === state).length;
      const late = list.filter((s) => !s.ended_on && s.next_review_on !== null && s.next_review_on < today).length;
      const unowned = list.filter((s) => !s.ended_on && !s.owner).length;
      const [stopped, unassessed, changed] = [count("stop"), count("unassessed"), count("changed")];
      return { needs: some(stopped > 0 && t("aiSystems.stopped", { count: stopped }), unassessed > 0 && t("aiSystems.unassessed", { count: unassessed }), changed > 0 && t("aiSystems.changed", { count: changed }),
        late > 0 && t("aiSystems.late", { count: late }), unowned > 0 && t("aiSystems.unowned", { count: unowned })), late: stopped > 0 || late > 0, calm: t(used.length === 0 ? "aiSystems.calmNone" : "aiSystems.calm") };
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
  return (state: RecordState) => state.needs.length > 0 ? sentenceCase(t("needs", { list: format.list(state.needs, { type: "conjunction" }) })) : state.calm;
}

/** The records-page pattern (DESIGN.md): one sentence with only what needs action, then the register. */
export function RecordSummary({ state }: { state: RecordState }) {
  const sentence = useRecordSentence();
  return <p className="record-summary"><RecordBadge state={state} /> <span>{sentence(state)}</span></p>;
}
