"use client";

import Link from "next/link";
import { Empty, LoadError, Loading, PageHeader, Panel } from "@atesta/ui/page-frame";
import { orgHome as homeOf } from "@/lib/org";
import { useFormatter, useLocale, useTranslations } from "next-intl";
import { useMyCorrectiveActions } from "@/lib/api/corrective-actions";
import { isMyWorkOverdue, useMyWork, useReadiness } from "@/lib/api/register-hooks";
import { useMyId } from "@/lib/api/hooks";
import { useRoutinesDue } from "@/lib/api/routines";
import { type Membership, orgFrameworks, orgMeasure, orgPlan } from "@/lib/org";
import { canReviewControls } from "@/lib/permissions";
import { GettingStarted } from "./getting-started";
import { AttentionItems, open, orderTasks, useRoutineTasks } from "./readiness";
import { Badge } from "@atesta/ui/badge";
import { QuestionsToAnswer } from "./audit-questions";
import { isoToday } from "@/lib/today";

/** Mi trabajo (rbac spec): what the signed-in person has to do, soonest first. */
export function MyWorkView({ org }: { org: Membership }) {
  const t = useTranslations("myWork");
  const states = useTranslations("register.states");
  const format = useFormatter();
  const english = useLocale() === "en";
  const me = useMyId();
  const query = useMyWork(org.organization_id);
  const readiness = (useReadiness(org.organization_id).data ?? []).filter((r) => r.followed !== false);
  const work = (query.data ?? []).filter(open);
  const routines = orderTasks(useRoutineTasks(org.organization_id)).filter((r) => !r.owner || r.owner === me);
  const due = useRoutinesDue(org.organization_id); // the same request: an empty list must be an answer, not a wait or a failure
  const today = isoToday();
  return <>
    <PageHeader crumbs={[{ label: org.organization_name, href: homeOf(org.organization_id) }, { label: t("title") }]} title={t("title")} help={t("intro")} />
    <div className="panel-grid"><QuestionsToAnswer org={org} />
    <GettingStarted org={org} readiness={readiness} line />
    <Panel title={t("measures")}>
    {query.isPending ? <Loading label={t("loading")} />
      : query.isError ? <LoadError error={query.error} onRetry={() => void query.refetch()} />
      // Role-correct: whoever can assign gets the way to do it (console-unification spec).
      : work.length === 0 ? (canReviewControls(org.role)
        ? <Empty>{t("emptyAdmin")} <Link href={orgFrameworks(org.organization_id)} className="text-link underline">{t("assign")}</Link></Empty>
        : <Empty>{t("empty")}</Empty>)
      : <div className="table-region" role="region" aria-label={t("title")} tabIndex={0}>
        <table className="w-full text-left">
          <thead className="text-sm text-muted"><tr>
            <th scope="col">{t("measure")}</th><th scope="col">{t("framework")}</th>
            <th scope="col">{t("due")}</th><th scope="col">{t("state")}</th>
          </tr></thead>
          <tbody>
            {work.map((item) => {
              const overdue = isMyWorkOverdue(item, today);
              const state = item.applicability === "not_applicable" ? "not_applicable" : item.implementation ?? null;
              return <tr key={`${item.framework_key}:${item.code}`} className="border-t border-border">
                <td data-label={t("measure")} className="py-3 pr-4">
                  <Link href={orgMeasure(org.organization_id, item.framework_key, item.code)}
                    aria-label={t("open", { code: item.code })} className="text-link underline">
                    <span className="requirement-code">{item.code}</span>
                  </Link>{" "}
                  <span lang={english && !item.title_en ? "es" : undefined}>{english ? item.title_en ?? item.title_es : item.title_es}</span>
                </td>
                <td data-label={t("framework")} className="py-3 pr-4 whitespace-nowrap">{item.framework_name}</td>
                <td data-label={t("due")} className="py-3 pr-4 whitespace-nowrap">{item.due_on ? format.dateTime(new Date(`${item.due_on}T00:00:00Z`), { dateStyle: "medium", timeZone: "UTC" }) : t("noDue")}
                  {overdue ? <> <Badge state="measureOverdue">{t("overdue")}</Badge></> : null}</td>
                <td data-label={t("state")} className="py-3">{state ? states(state) : t("pending")}</td>
              </tr>;
            })}
          </tbody>
        </table>
      </div>}
  </Panel>
  <MyActions org={org} today={today} />
    {/* What somebody else is in charge of is theirs; without anyone, everyone sees it (work-plan spec). */}
    <Panel title={t("routines")} help={t("routinesHelp")}>
      {due.isPending ? <Loading /> : due.isError ? <LoadError error={due.error} onRetry={() => void due.refetch()} />
        : routines.length === 0 ? <Empty>{t("routinesEmpty")}</Empty> : <AttentionItems items={routines} />}
    </Panel></div></>;
}

/** The corrective actions this person owns; nothing is shown when there are none. */
function MyActions({ org, today }: { org: Membership; today: string }) {
  const t = useTranslations("myWork");
  const format = useFormatter();
  const query = useMyCorrectiveActions(org.organization_id);
  if (query.isPending) return null;
  if (query.isError) return <Panel title={t("actions")}><LoadError error={query.error} onRetry={() => void query.refetch()} /></Panel>;
  if (query.data.length === 0) return null;
  return <Panel title={t("actions")} help={t("actionsHelp")}>
    <div className="table-region" role="group" aria-label={t("actions")} tabIndex={0}>
      <table className="w-full text-left">
        <thead className="text-sm text-muted"><tr><th scope="col">{t("action")}</th><th scope="col">{t("belongsTo")}</th><th scope="col">{t("due")}</th></tr></thead>
        <tbody>{query.data.map((a) => <tr key={a.id} className="border-t border-border">
          <td data-label={t("action")} className="py-3 pr-4"><Link className="text-link underline" href={orgPlan(org.organization_id, a.id)}>{a.title}</Link></td>
          <td data-label={t("belongsTo")} className="py-3 pr-4">{a.framework_name ?? (a.risk_title ? t("ofRisk", { title: a.risk_title }) : t("general"))}{a.requirement_code ? <> · <span className="requirement-code">{a.requirement_code}</span></> : null}</td>
          <td data-label={t("due")} className="py-3 pr-4 whitespace-nowrap">{a.due_on ? format.dateTime(new Date(`${a.due_on}T00:00:00Z`), { dateStyle: "medium", timeZone: "UTC" }) : t("noDue")}
            {a.due_on && a.due_on < today ? <> <Badge state="actionOverdue">{t("overdue")}</Badge></> : null}</td>
        </tr>)}</tbody>
      </table>
    </div>
  </Panel>;
}
