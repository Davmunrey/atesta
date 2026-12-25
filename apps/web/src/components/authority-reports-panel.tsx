"use client";

import Link from "next/link";
import { useFormatter, useTranslations } from "next-intl";
import { useRef } from "react";
import { type ReportOffer, type ReportSummary, useAuthorityReports, useStartReport } from "@/lib/api/authority-reports";
import { goTo } from "@/lib/navigation";
import { type Membership, orgAuthorityReport } from "@/lib/org";
import { isContributor } from "@/lib/permissions";
import { Badge } from "@atesta/ui/badge";
import { ErrorMessage } from "@atesta/ui/error-message";
import { Panel } from "@atesta/ui/page-frame";
import { useTitle } from "./option-name";

/** The reports to an authority (incident-reports spec): those of one incident, or the threats that
 *  belong to none. Without a framework that asks for one, there is nothing to show. */
export function AuthorityReportsPanel({ org, incidentId }: { org: Membership; incidentId: string | null }) {
  const t = useTranslations("authorityReport");
  const reports = useAuthorityReports(org.organization_id);
  const offers = (reports.data?.offers ?? []).filter((o) => (o.about === "incident") === (incidentId !== null));
  if (reports.isError) return <Panel title={t(incidentId ? "panel.incident" : "panel.threat")}><ErrorMessage error={reports.error} /></Panel>;
  if (offers.length === 0) return null;
  return <>{offers.map((offer) => <Offer key={`${offer.framework_key}:${offer.report}`} org={org} offer={offer} incidentId={incidentId}
    records={reports.data!.records.filter((r) => r.framework_key === offer.framework_key && r.report === offer.report && r.incident_id === incidentId)} />)}</>;
}

function Offer({ org, offer, incidentId, records }: { org: Membership; offer: ReportOffer; incidentId: string | null; records: ReportSummary[] }) {
  const t = useTranslations("authorityReport");
  const title = useTitle();
  const format = useFormatter();
  const start = useStartReport(org.organization_id);
  const started = useRef(false); // a double click must not start two
  function begin() {
    if (started.current) return;
    started.current = true;
    start.mutate({ framework_key: offer.framework_key, report: offer.report, incident_id: incidentId },
      { onSuccess: (made) => goTo(href(made.id)), onError: () => { started.current = false; } });
  }
  const time = (value: string) => format.dateTime(new Date(value), { dateStyle: "medium", timeStyle: "short" });
  const href = (id: string) => orgAuthorityReport(org.organization_id, offer.framework_key, id);
  const canStart = isContributor(org.role) && (incidentId === null || records.length === 0);
  return <Panel title={title(offer)} description={t(incidentId ? "panel.incidentHelp" : "panel.threatHelp")}>
    {records.length > 0 ? <ul className="policy-list">{records.map((r) => <li key={r.id}><div className="policy-row">
      <div className="min-w-0"><Link className="text-link underline" href={href(r.id)}>{t(incidentId ? "panel.open" : "panel.openThreat", { time: time(r.created_at) })}</Link>
        <p className="text-sm text-muted">{t("panel.recorded", { time: time(r.recorded_at) })}</p></div>
      {r.missing > 0 ? <Badge state="formIncomplete">{t("missing", { count: r.missing })}</Badge> : <Badge state="formComplete">{t("panel.complete")}</Badge>}
    </div></li>)}</ul> : isContributor(org.role) ? null : <p className="text-muted">{t("panel.none")}</p>}
    {canStart ? <div className="form-actions"><button type="button" className="dashboard-button" disabled={start.isPending} onClick={begin}>{t(incidentId ? "panel.start" : "panel.startThreat")}</button></div> : null}
    {start.isError ? <ErrorMessage error={start.error} /> : null}
  </Panel>;
}
