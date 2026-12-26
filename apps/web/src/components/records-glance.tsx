"use client";

import Link from "next/link";
import { useTranslations } from "next-intl";
import { type Membership, orgRecords } from "@/lib/org";
import { Panel } from "@atesta/ui/page-frame";
import { useRecordRows } from "./record-rows";
import { RecordBadge, useRecordSentence } from "./record-summary";

/** Records at a glance (ui-polish spec, issue 287): the records an auditor asks for, in a fixed
 *  order, each with the sentence its own page leads with (console-unification spec). */
export function RecordsGlance({ org }: { org: Membership }) {
  const t = useTranslations("summary");
  const app = useTranslations("app");
  const sentence = useRecordSentence();
  // Optional: governance joins the table once an objective or a meeting is recorded (governance spec).
  const rows = useRecordRows(org.organization_id, { assets: false }).filter((row) => row.key !== "governance" || (row.state !== null && row.state !== "empty"));
  // Only what needs something or is under way takes a row; a badge marks what is late or on a legal clock (issue 756).
  const listed = rows.filter((row) => row.state === null || (row.state !== "empty" && (row.state.needs.length > 0 || row.state.clock || row.state.open)));
  const quiet = { clear: rows.filter((row) => row.state !== null && row.state !== "empty" && !listed.includes(row)), none: rows.filter((row) => row.state === "empty") };
  return <Panel title={t("glance.title")} help={t("glance.help")} actions={<Link href={orgRecords(org.organization_id)} className="text-link text-sm action-link">{t("glance.all")}</Link>}>
    {listed.length > 0 ? <div className="table-region" role="group" aria-label={t("glance.title")} tabIndex={0}><table className="w-full text-left records-glance" aria-label={t("glance.title")}>
      <thead><tr><th scope="col">{t("glance.record")}</th><th scope="col">{t("glance.summary")}</th><th scope="col">{t("glance.state")}</th></tr></thead>
      <tbody>{listed.map(({ state, ...row }) => <tr key={row.href}>
        <th scope="row"><Link href={row.href} className="text-link underline">{row.name}</Link></th>
        <td data-label={t("glance.summary")} className={state ? undefined : "text-muted"}>
          {row.pending ? app("loading") : row.failed ? t("glance.failed") : state && state !== "empty" ? sentence(state) : null}</td>
        <td data-label={t("glance.state")}>{state && state !== "empty" && (state.late || state.clock) ? <RecordBadge state={state} /> : null}</td>
      </tr>)}</tbody>
    </table></div> : null}
    {(["clear", "none"] as const).filter((k) => quiet[k].length > 0).map((k) => <div key={k} className="records-quiet">
      <span id={`records-${k}`}>{t(`glance.${k}`)}</span>
      <ul aria-labelledby={`records-${k}`}>{quiet[k].map((row) => <li key={row.href}><Link href={row.href} className="text-link">{row.name}</Link></li>)}</ul>
    </div>)}
  </Panel>;
}
