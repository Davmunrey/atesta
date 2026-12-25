"use client";

import Link from "next/link";
import { useTranslations } from "next-intl";
import type { UseQueryResult } from "@tanstack/react-query";
import { useAccessReviews, useIncidents, usePolicies, useTrainingCampaigns } from "@/lib/api/routines";
import { useAudits } from "@/lib/api/audits";
import { useContinuity } from "@/lib/api/continuity";
import { useMeetings, useObjectives } from "@/lib/api/governance";
import { usePrivacyRequests, useProcessingRegister } from "@/lib/api/privacy";
import { useRiskRegister } from "@/lib/api/risk-register";
import { useSuppliers } from "@/lib/api/suppliers";
import { type Membership, orgAccessReviews, orgAudits, orgContinuity, orgGovernance, orgIncidents, orgPolicies, orgPrivacy, orgRisks, orgSuppliers, orgTraining } from "@/lib/org";
import { Badge } from "@atesta/ui/badge";
import { Panel } from "@atesta/ui/page-frame";
import { RecordBadge, type RecordState, useRecordSentence, useRecordStates } from "./record-summary";

type Row = { name: string; href: string; query: Pick<UseQueryResult, "isPending" | "isError">; none: boolean; empty: string; read: () => RecordState };

/** Records at a glance (ui-polish spec, issue 287): the records an auditor asks for, in a fixed
 *  order, each with the badge and the sentence its own page leads with (console-unification spec). */
export function RecordsGlance({ org }: { org: Membership }) {
  const t = useTranslations("summary");
  const r = useTranslations("routines");
  const p = useTranslations("privacy");
  const app = useTranslations("app");
  const states = useRecordStates();
  const sentence = useRecordSentence();
  const id = org.organization_id;
  const policies = usePolicies(id);
  const reviews = useAccessReviews(id);
  const training = useTrainingCampaigns(id);
  const incidents = useIncidents(id);
  const suppliers = useSuppliers(id);
  const audits = useAudits(id);
  const continuity = useContinuity(id);
  const risks = useRiskRegister(id);
  const k = useTranslations("risks");
  const objectives = useObjectives(id);
  const meetings = useMeetings(id);
  const governance = [...(objectives.data ?? []), ...(meetings.data ?? [])];
  const g = useTranslations("governance");
  const register = useProcessingRegister(id);
  const requests = usePrivacyRequests(id);
  const privacy = { isPending: register.isPending || requests.isPending, isError: register.isError || requests.isError };
  const rows: Row[] = [
    { name: r("policies.title"), href: orgPolicies(id), query: policies, none: !policies.data?.length, empty: r("policies.empty"), read: () => states.policies(policies.data ?? []) },
    { name: r("access.title"), href: orgAccessReviews(id), query: reviews, none: !reviews.data?.length, empty: r("access.empty"), read: () => states.access(reviews.data ?? []) },
    { name: r("training.title"), href: orgTraining(id), query: training, none: !training.data?.length, empty: r("training.empty"), read: () => states.training(training.data ?? []) },
    { name: r("incidents.title"), href: orgIncidents(id), query: incidents, none: !incidents.data?.length, empty: r("incidents.empty"), read: () => states.incidents(incidents.data ?? []) },
    { name: r("suppliers.title"), href: orgSuppliers(id), query: suppliers, none: !suppliers.data?.length, empty: r("suppliers.empty"), read: () => states.suppliers(suppliers.data ?? []) },
    { name: r("audits.title"), href: orgAudits(id), query: audits, none: !audits.data?.length, empty: r("audits.empty"), read: () => states.audits(audits.data ?? []) },
    { name: r("continuity.title"), href: orgContinuity(id), query: continuity, none: !continuity.data?.length, empty: r("continuity.empty"), read: () => states.continuity(continuity.data ?? []) },
    { name: k("title"), href: orgRisks(id), query: risks, none: !risks.data || risks.data.risks.length + risks.data.analyses.length === 0, empty: k("empty"), read: () => states.register(risks.data ?? { risks: [], analyses: [], supplier_candidates: [], appetite: null }) },
    { name: p("title"), href: orgPrivacy(id), query: privacy, none: !register.data?.activities.length && !requests.data?.length, empty: p("empty"), read: () => states.privacy(register.data!, requests.data ?? []) },
    // Optional: it joins the table once an objective or a meeting is recorded (governance spec).
    ...(objectives.isSuccess && meetings.isSuccess && governance.length > 0 ? [{ name: g("title"), href: orgGovernance(id), query: objectives, none: false, empty: "",
      read: () => states.governance(objectives.data, meetings.data) }] : []),
  ];
  return <Panel title={t("glance.title")} description={t("glance.help")}>
    <div className="table-region" role="group" aria-label={t("glance.title")} tabIndex={0}><table className="w-full text-left records-glance" aria-label={t("glance.title")}>
      <thead><tr><th scope="col">{t("glance.record")}</th><th scope="col">{t("glance.state")}</th><th scope="col">{t("glance.summary")}</th></tr></thead>
      <tbody>{rows.map((row) => {
        const state = row.query.isPending || row.query.isError ? null : row.none ? "empty" : row.read();
        return <tr key={row.href}>
          <th scope="row"><Link href={row.href} className="text-link underline">{row.name}</Link></th>
          <td data-label={t("glance.state")}>{state === null ? "—" : state === "empty" ? <Badge state="recordsEmpty">{t("glance.none")}</Badge> : <RecordBadge state={state} />}</td>
          <td data-label={t("glance.summary")} className={state && state !== "empty" ? undefined : "text-muted"}>
            {row.query.isPending ? app("loading") : row.query.isError ? t("glance.failed") : state === "empty" ? row.empty : state ? sentence(state) : null}</td>
        </tr>;
      })}</tbody>
    </table></div>
  </Panel>;
}
