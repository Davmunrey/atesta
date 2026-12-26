"use client";

import { useInfiniteQuery } from "@tanstack/react-query";
import Link from "next/link";
import { useFormatter, useTranslations } from "next-intl";
import { api } from "@/lib/api/client";
import { unwrap } from "@atesta/ui/api-error";
import type { components } from "@/lib/api/schema";
import { type Membership, orgHome, shutOut } from "@/lib/org";
import { type ReactNode, useEffect } from "react";
import { Badge } from "@atesta/ui/badge";
import { PageHeader, Panel } from "@atesta/ui/page-frame";

type Summary = components["schemas"]["PortfolioSummary"];
type Row = { id: string; name: string; role: Membership["role"]; summary: Summary | null };

/** How many organizations a request reads. Up to 25 come in one; beyond that the first part is small,
 *  so its figures show at once, and the others are larger, so the whole is not slower. */
const partSize = (offset: number, organizations: number) => (offset > 0 ? 50 : organizations > 25 ? 10 : 25);

/** The order of `urgency` in packages/core, for rows that came in several parts: the most overdue,
 *  then the most pending, then by name; a row that could not be read goes last. */
function byUrgency(a: Row, b: Row): number {
  if (!a.summary || !b.summary) return Number(!a.summary) - Number(!b.summary) || a.name.localeCompare(b.name);
  const overdue = (x: Summary) => x.overdue + x.pending_overdue;
  return overdue(b.summary) - overdue(a.summary) || b.summary.pending - a.summary.pending || a.name.localeCompare(b.name);
}

/**
 * The portfolio (consultancy-portfolio spec). The API reads each organization in its own tenant
 * context, so there is no cross-tenant query (ADR-012 amendment 10, issue 228), and answers in
 * parts: figures fill in where each organization already is, and the order by urgency is applied
 * once, when all are read (issue 634). Counts only (ADR-005).
 */
export function Portfolio({ memberships, signIn, actions }: { memberships: Membership[]; signIn?: string; actions?: ReactNode }) {
  const t = useTranslations("portfolio");
  const r = useTranslations("roles");
  const format = useFormatter();
  const portfolio = useInfiniteQuery({
    queryKey: ["portfolio"], retry: false, initialPageParam: 0,
    queryFn: ({ pageParam }) => unwrap(api.GET("/api/v1/portfolio", { params: { query: { offset: pageParam, limit: partSize(pageParam, memberships.length) } } })),
    getNextPageParam: (part) => part.next_offset,
  });
  const { hasNextPage, isFetching, isError, fetchNextPage } = portfolio;
  useEffect(() => { if (hasNextPage && !isFetching && !isError) void fetchNextPage(); }, [hasNextPage, isFetching, isError, fetchNextPage]);
  const parts = portfolio.data?.pages ?? [];
  const read: Row[] = parts.flatMap((part) => part.rows.map((x) => ({ id: x.organization_id, name: x.organization_name, role: x.role, summary: x.summary })));
  const complete = parts.length > 0 && !hasNextPage;
  const loading = !complete && !isError;
  const shut = new Set(memberships.filter((m) => shutOut(m, signIn)).map((m) => m.organization_id));
  // Until every answer arrives, the organizations the session already knows, each in its place.
  const known = new Map(read.map((x) => [x.id, x]));
  const rows: Row[] = !complete ? memberships.map((m) => known.get(m.organization_id) ?? { id: m.organization_id, name: m.organization_name, role: m.role, summary: null })
    : parts.length === 1 ? read : read.sort(byUrgency);
  const loaded = rows.flatMap((x) => (x.summary ? [x.summary] : []));
  const withOverdue = loaded.filter((x) => x.overdue + x.pending_overdue > 0).length;
  const notStarted = loaded.filter((x) => x.frameworks_in_progress === 0).length;
  const notShown = complete ? parts[0]!.not_shown : 0;
  // On the console page grid: the page header, then the register in a panel (console-unification spec).
  return <div className="panel-grid">
    <PageHeader title={t("title")} actions={actions} description={<ul className="portfolio-summary" aria-label={t("summary")}>
      <li>{t("organizations", { count: rows.length + notShown })}</li>
      {/* A count over organizations not read yet would be false: it says how far the reading is instead. */}
      {complete ? <>
        <li data-severity={withOverdue > 0 ? "overdue" : undefined}>{t("withOverdue", { count: withOverdue })}</li>
        <li>{t("notStarted", { count: notStarted })}</li>
      </> : loading ? <li>{t("reading", { read: read.length, total: rows.length })}</li> : null}
      {notShown > 0 && <li>{t("notShown", { count: notShown })}</li>}
    </ul>} />
    <Panel><div className="table-region" role="region" aria-label={t("title")} tabIndex={0}><table className="w-full text-left">
      <thead><tr>
        <th scope="col">{t("organization")}</th><th scope="col">{t("assessed")}</th><th scope="col">{t("overdue")}</th>
        <th scope="col">{t("routines")}</th><th scope="col">{t("lastAssessed")}</th>
      </tr></thead>
      <tbody>{rows.map(({ id, name, role, summary: x }) => <tr key={id}>
        <td data-label={t("organization")}><Link href={orgHome(id)} className="text-link underline">{name}</Link>
          <span className="block text-sm text-muted">{r(role)}{x ? <> · {t("frameworks", { count: x.frameworks_in_progress })}</> : null}</span></td>
        {!x ? <td colSpan={4} data-label={t("assessed")} className="text-muted">{loading && !known.has(id) ? t("loading") : shut.has(id) ? t("companySignIn") : t("failed")}</td>
          : <>
            <td data-label={t("assessed")} className="tabular-nums">{x.frameworks_in_progress === 0 ? t("notStartedCell") : t("ofTotal", { assessed: x.assessed, total: x.total })}</td>
            <td data-label={t("overdue")} data-none={x.overdue === 0 || undefined} className="tabular-nums">{x.overdue > 0 ? <Badge state="measureOverdue">{format.number(x.overdue)}</Badge> : format.number(0)}</td>
            <td data-label={t("routines")} data-none={x.pending === 0 || undefined} className="tabular-nums">{x.pending === 0 ? t("noRoutines") : x.pending_overdue > 0 ? t("pendingWithOverdue", { count: x.pending, overdue: x.pending_overdue }) : t("pending", { count: x.pending })}</td>
            <td data-label={t("lastAssessed")} className="tabular-nums">{x.last_assessed_at ? format.dateTime(new Date(x.last_assessed_at), { dateStyle: "medium" }) : t("never")}</td>
          </>}
      </tr>)}</tbody>
    </table></div></Panel>
  </div>;
}
