"use client";

import { useFormatter, useTranslations } from "next-intl";
import { useId, useState } from "react";
import type { ReviewFigures } from "@/lib/api/governance";
import { Badge } from "@atesta/ui/badge";
import { Panel } from "@atesta/ui/page-frame";
import { ObjectivesTable, RiskSection } from "./management-facts";
import { RecordFacts, useDay } from "./record-facts";

const ACTION_STATE = { open: "actionOpen", done: "actionDone", dropped: "actionDropped" } as const;

/** What the records say to a management review (governance spec): live until the minutes are approved,
 *  then as they were that day. Every input is listed, also the ones with nothing to report. */
export function ReviewFiguresPanel({ figures: f, kept }: { figures: ReviewFigures; kept: boolean }) {
  const t = useTranslations("governance.review");
  const a = useTranslations("routines.audits");
  const s = useTranslations("routines.continuity");
  const c = useTranslations("correctiveActions");
  const format = useFormatter();
  const day = useDay();
  const id = useId();
  const [open, setOpen] = useState(false); // on a phone only: there the figures would push the minutes five screens down
  const stamp = format.dateTime(new Date(f.generated_at), { dateStyle: "medium", timeStyle: "short" });
  return <Panel title={t("title")} description={`${t(f.first ? "sinceFirst" : "since", { date: day(f.since) })} ${kept ? t("kept", { date: stamp }) : t("live")}`} className="review-figures">
    <button type="button" className="dashboard-button figures-toggle" aria-expanded={open} aria-controls={id} onClick={() => setOpen(!open)}>{t(open ? "hide" : "show")}</button>
    <div id={id} className="figures" data-open={open}>
    <h3>{t("decisions")}</h3>
    {f.earlier_decisions.length === 0 ? <p className="text-muted">{t(f.first ? "noReview" : "noDecisions")}</p>
      : <ul className="dossier-list">{f.earlier_decisions.map((d, i) => <li key={i}>{d.title}{" "}
        {d.status ? <Badge state={ACTION_STATE[d.status]}>{c(`status.${d.status}`)}</Badge> : <span className="text-muted">{t("noAction")}</span>}
        {d.status === "open" && d.due_on ? <span className="text-sm text-muted"> {t("dueBy", { date: day(d.due_on) })}</span> : null}</li>)}</ul>}
    <h3>{t("frameworks")}</h3>
    {f.frameworks.length === 0 ? <p className="text-muted">{t("noFrameworks")}</p>
      : <div className="table-region" role="region" aria-label={t("frameworks")} tabIndex={0}><table className="w-full text-left">
        <thead><tr><th scope="col">{t("framework")}</th><th scope="col">{t("assessed")}</th><th scope="col">{t("implemented")}</th><th scope="col">{t("overdueMeasures")}</th></tr></thead>
        <tbody>{f.frameworks.map((x) => <tr key={x.key}><td data-label={t("framework")}>{x.name}</td><td data-label={t("assessed")} className="tabular-nums">{t("ofTotal", { done: x.assessed, total: x.total })}</td>
          <td data-label={t("implemented")} className="tabular-nums">{format.number(x.implemented)}</td><td data-label={t("overdueMeasures")} className="tabular-nums">{format.number(x.overdue)}</td></tr>)}</tbody>
      </table></div>}
    <h3>{t("records")}</h3>
    <RecordFacts facts={[
      [t("actions"), t("actionCounts", f.actions)],
      [t("incidents"), t("incidentCounts", f.incidents)],
      [t("suppliers"), t("supplierCounts", f.suppliers)],
    ]} />
    <h3>{t("audits")}</h3>
    {f.audits.length === 0 ? <p className="text-muted">{t("noAudits")}</p>
      : <ul className="dossier-list">{f.audits.map((x, i) => <li key={i}><strong>{x.title}</strong> ({day(x.finished_on)}): {a("findingCounts", { major: x.major, minor: x.minor, observations: x.observations })}
        {x.without_action > 0 ? <> · {a("withoutAction", { count: x.without_action })}</> : null}</li>)}</ul>}
    <h3>{t("risks")}</h3>
    {f.risks.length === 0 && !f.register_risks ? <p className="text-muted">{t("noRisks")}</p> : <RiskSection register={f.register_risks ?? null} risks={f.risks} />}
    {f.continuity.length > 0 ? <><h3>{t("continuity")}</h3><ul className="dossier-list">{f.continuity.map((x, i) => <li key={i}><strong>{x.name}</strong>: {t(x.approved ? "planApproved" : "planUnapproved")} · {x.tested_on && x.outcome
      ? s("testedOn", { date: day(x.tested_on), outcome: s(`outcomes.${x.outcome}`) }) : t("untested")}</li>)}</ul></> : null}
    <h3>{t("objectives")}</h3>
    {f.objectives.length === 0 ? <p className="text-muted">{t("noObjectives")}</p> : <ObjectivesTable objectives={f.objectives} label={t("objectives")} live={!kept} />}
    </div>
  </Panel>;
}
