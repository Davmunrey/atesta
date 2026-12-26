"use client";

import Link from "next/link";
import { useFormatter, useTranslations } from "next-intl";
import { type RecordKey, useRecordUse } from "@/lib/api/register-hooks";
import { type Membership, orgHome } from "@/lib/org";
import { Loading, PageHeader, Panel } from "@atesta/ui/page-frame";
import { type RecordRow, useRecordRows } from "./record-rows";
import { RecordBadge, type RecordState, RecordSummary, useRecordSentence } from "./record-summary";

/** In the order of the menu, whatever their state: a register is always in the same place. */
const SHELVES: { group: "compliance" | "risks" | "people" | "audit"; keys: RecordKey[] }[] = [
  { group: "compliance", keys: ["policies", "governance", "privacy"] },
  { group: "risks", keys: ["risks", "assets", "ai_systems", "suppliers", "continuity", "incidents"] },
  { group: "people", keys: ["training", "access_reviews"] },
  { group: "audit", keys: ["audits"] },
];

/** Every register and how it stands (queue spec, part 2). */
export function RecordsView({ org }: { org: Membership }) {
  const t = useTranslations("recordsPage");
  const c = useTranslations("console.groups");
  const s = useTranslations("summary.glance");
  const id = org.organization_id;
  const rows = useRecordRows(id);
  const use = useRecordUse(id, true, {});
  // One that has answered with something in it is never put aside, whatever the other request says.
  const spare = new Set((use.data ?? []).filter((u) => !u.needed && !u.used && rows.find((r) => r.key === u.key)?.state === "empty").map((u) => u.key));
  // Used, with none of what the row counts: a committee with no objective, a privacy profile with no activity.
  const used = new Set((use.data ?? []).filter((u) => u.used).map((u) => u.key));
  const asked = new Set((use.data ?? []).filter((u) => u.needed && !u.used).map((u) => u.key));
  const shelves = [
    ...SHELVES.map(({ group, keys }) => ({ group: c(group), rows: keys.filter((k) => !spare.has(k)).map((k) => rows.find((r) => r.key === k)!) })),
    { group: t("spare"), rows: SHELVES.flatMap(({ keys }) => keys).filter((k) => spare.has(k)).map((k) => rows.find((r) => r.key === k)!) },
  ].filter((shelf) => shelf.rows.length > 0);
  return <div className="panel-grid">
    <PageHeader crumbs={[{ label: org.organization_name, href: orgHome(id) }, { label: t("title") }]} title={t("title")} help={t("help")} />
    <Panel>
      <Standing rows={rows} asked={use.isError ? null : asked} />
      {use.isPending ? <Loading /> : <div className="table-region" role="group" aria-label={t("title")} tabIndex={0}><table className="w-full text-left records-glance" aria-label={t("title")}>
        <thead><tr><th scope="col">{s("record")}</th><th scope="col">{s("summary")}</th><th scope="col">{s("state")}</th></tr></thead>
        {shelves.map((shelf) => <tbody key={shelf.group}>
          <tr className="records-shelf"><th scope="rowgroup" colSpan={3}>{shelf.group}</th></tr>
          {shelf.rows.map((row) => <Row key={row.key} row={row} empty={used.has(row.key) ? "started" : asked.has(row.key) ? "emptyAsked" : "empty"} />)}
        </tbody>)}
      </table></div>}
    </Panel>
  </div>;
}

/** `empty`: what it says when it lists nothing. */
function Row({ row, empty }: { row: RecordRow; empty: "started" | "emptyAsked" | "empty" }) {
  const t = useTranslations("recordsPage");
  const s = useTranslations("summary.glance");
  const app = useTranslations("app");
  const sentence = useRecordSentence();
  const { state } = row;
  const says = row.pending ? app("loading") : row.failed ? s("failed") : state === "empty" ? t(empty) : sentence(state!);
  return <tr>
    <th scope="row"><Link href={row.href} className="text-link underline">{row.name}</Link></th>
    <td data-label={s("summary")} className={state === null || state === "empty" ? "text-muted" : undefined}>{says}</td>
    <td data-label={s("state")}>{state && state !== "empty" ? <RecordBadge state={state} /> : null}</td>
  </tr>;
}

/** How many registers need something, once all have answered: a figure without one of them would be wrong.
 *  `asked`: those a framework may ask for and hold nothing, or null when nobody knows. */
function Standing({ rows, asked }: { rows: RecordRow[]; asked: Set<RecordKey> | null }) {
  const t = useTranslations("recordsPage");
  const app = useTranslations("app");
  const format = useFormatter();
  if (rows.some((r) => r.pending)) return <p className="record-summary text-muted">{app("loading")}</p>;
  if (asked === null || rows.some((r) => r.failed)) return <p className="record-summary">{t("partial")}</p>;
  const read = rows.flatMap((r) => (r.state && r.state !== "empty" ? [r.state] : []));
  const act = read.filter((r) => r.needs.length > 0).length;
  const empty = rows.filter((r) => r.state === "empty" && asked.has(r.key)).length;
  const parts = [act > 0 && t("act", { count: act }), empty > 0 && t("toStart", { count: empty })].filter((p): p is string => Boolean(p));
  const state: RecordState = { needs: parts.length > 0 ? [format.list(parts, { type: "conjunction" })] : [], late: read.some((r) => r.late), calm: t("calm") };
  return <RecordSummary state={state} />;
}
