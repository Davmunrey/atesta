"use client";

import { useFormatter, useTranslations } from "next-intl";
import { useState } from "react";
import { useAccessReview, useCloseReview, useDecide } from "@/lib/api/routines";
import { type Membership, orgAccessReviews, orgHome } from "@/lib/org";
import { canReviewControls, isContributor } from "@/lib/permissions";
import { Badge } from "@atesta/ui/badge";
import { ErrorMessage } from "@atesta/ui/error-message";
import { Icon } from "@atesta/ui/icons";
import { LoadError, Loading, PageHeader, Panel } from "@atesta/ui/page-frame";
import { RecordRemovals, Removal } from "./access-removals";

/** One access review: decide keep or revoke per account, close it, and then record what became of
 *  each account to remove (recorded-routines spec, issue 815). */
export function AccessReviewView({ org, reviewId }: { org: Membership; reviewId: string }) {
  const t = useTranslations("routines.access");
  const format = useFormatter();
  const query = useAccessReview(org.organization_id, reviewId);
  const decide = useDecide(org.organization_id, reviewId);
  const close = useCloseReview(org.organization_id, reviewId);
  const [recording, setRecording] = useState<string | null>(null); // an account, or "" for the pending ones
  const crumbs = [{ label: org.organization_name, href: orgHome(org.organization_id) }, { label: t("title"), href: orgAccessReviews(org.organization_id) }];
  if (query.isPending) return <><PageHeader crumbs={crumbs} title={t("title")} /><Loading label={t("loading")} /></>;
  if (query.isError) return <><PageHeader crumbs={crumbs} title={t("title")} /><LoadError error={query.error} onRetry={() => void query.refetch()} /></>;
  const review = query.data;
  const open = review.closed_at === null;
  const canDecide = open && isContributor(org.role);
  const toRemove = open ? [] : review.entries.filter((e) => e.decision === "revoke");
  const canRecord = toRemove.length > 0 && isContributor(org.role);
  return <div className="panel-grid">
    <PageHeader crumbs={[...crumbs, { label: review.title }]} title={review.title}
      description={<>{review.system} · {t("decided", { decided: review.total - review.pending, total: review.total })}</>}
      actions={open && canReviewControls(org.role)
        ? <button type="button" className="button-primary" disabled={review.pending > 0 || close.isPending} onClick={() => close.mutate()}
          title={review.pending > 0 ? t("closeBlocked", { count: review.pending }) : undefined}>{t("close")}</button>
        : review.closed_at ? <><Badge state="reviewClosed">{t("closedOn", { date: format.dateTime(new Date(review.closed_at), { dateStyle: "medium" }) })}</Badge>
          {canRecord && review.removals_pending > 0 ? <button type="button" className="button-primary" onClick={() => setRecording("")}>{t("removals.record")}</button> : null}</> : null} />
    {review.removals_contradicted > 0 ? <p className="notice" role="status">{t("removals.contradictedCount", { count: review.removals_contradicted })}</p> : null}
    {review.removals_pending > 0 ? <p className="notice" role="status">{t(review.from_reading ? "removals.pendingRead" : "removals.pending", { count: review.removals_pending })}</p> : null}
    {open && review.pending > 0 ? <p className="text-sm text-muted">{t("closeBlocked", { count: review.pending })}</p> : null}
    {decide.isError ? <ErrorMessage error={decide.error} /> : null}
    {close.isError ? <ErrorMessage error={close.error} /> : null}
    {close.isSuccess ? <p role="status" className="notice"><Icon name="done" />{t("closedEvidence")}</p> : null}
    <Panel title={t("accounts")}>
      <div className="table-region" role="group" aria-label={t("accounts")} tabIndex={0}><table className="w-full text-left">
        <thead><tr><th scope="col">{t("account")}</th><th scope="col">{t("decision")}</th>{toRemove.length > 0 ? <th scope="col">{t("removals.column")}</th> : null}</tr></thead>
        <tbody>{review.entries.map((e) => <tr key={e.id}>
          <td data-label={t("account")}>{e.account}{e.detail ? <span className="block text-sm text-muted">{e.detail}</span> : null}</td>
          <td data-label={t("decision")}>{canDecide
            ? <div role="group" aria-label={t("decisionFor", { account: e.account })} className="decision-group">
              {(["keep", "revoke"] as const).map((d) => <button key={d} type="button" className="dashboard-button" aria-pressed={e.decision === d}
                disabled={decide.isPending} onClick={() => decide.mutate({ entry_id: e.id, decision: d, note: "" })}>{t(d)}</button>)}
            </div>
            : e.decision ? t(e.decision) : <span className="text-muted">{t("pending")}</span>}</td>
          {toRemove.length > 0 ? <td data-label={t("removals.column")}>{e.decision === "revoke" ? <Removal entry={e} onRecord={canRecord && e.fate !== "pending" ? () => setRecording(e.id) : undefined} /> : null}</td> : null}
        </tr>)}</tbody>
      </table></div>
    </Panel>
    {recording === null ? null : <RecordRemovals orgId={org.organization_id} reviewId={reviewId} onClose={() => setRecording(null)}
      entries={recording ? toRemove.filter((e) => e.id === recording) : toRemove.filter((e) => e.fate === "pending")} />}
  </div>;
}
