"use client";

import Link from "next/link";
import { useFormatter, useTranslations } from "next-intl";
import { useState } from "react";
import { type ActivityDetail, type PrivacyRules, useActivityRecord, useCreateActivity, usePrivacyRules, useUpdateActivity } from "@/lib/api/privacy";
import { useSuppliers } from "@/lib/api/suppliers";
import { goTo } from "@/lib/navigation";
import { type Membership, orgActivityRecord, orgHome, orgPrivacy, orgSupplier } from "@/lib/org";
import { isContributor } from "@/lib/permissions";
import { ApiError } from "@atesta/ui/api-error";
import { ErrorMessage } from "@atesta/ui/error-message";
import { LoadError, Loading, PageHeader, Panel } from "@atesta/ui/page-frame";
import { ActivityForm } from "./activity-form";
import { ImpactPanels } from "./impact-panels";
import { LegalNotice, OfficialText, ruleOf, useRule } from "./privacy-rules";
import { ActivityStatus } from "./privacy-view";

function useCrumbs(org: Membership) {
  const t = useTranslations("privacy");
  return [{ label: org.organization_name, href: orgHome(org.organization_id) }, { label: t("title"), href: orgPrivacy(org.organization_id) }];
}

/** A new processing activity: the form alone, because it is the whole task. */
export function NewActivityView({ org }: { org: Membership }) {
  const t = useTranslations("privacy");
  const crumbs = useCrumbs(org);
  const orgId = org.organization_id;
  const rules = usePrivacyRules(orgId);
  const suppliers = useSuppliers(orgId);
  const create = useCreateActivity(orgId);
  const contributor = isContributor(org.role);
  return <div className="panel-grid">
    <PageHeader crumbs={[...crumbs, { label: t("newActivity") }]} title={t("newActivity")} description={t("newActivityHelp")} />
    {!contributor ? <ErrorMessage error={new ApiError(403, "identity.forbidden")} /> : rules.isError ? <LoadError error={rules.error} onRetry={() => void rules.refetch()} />
      : suppliers.isError ? <LoadError error={suppliers.error} onRetry={() => void suppliers.refetch()} />
      : !rules.data || !suppliers.data ? <Loading /> : <>
        <LegalNotice rules={rules.data} />
        <Panel title={t("record")}>
          <ActivityForm rules={rules.data} suppliers={suppliers.data} pending={create.isPending} error={create.error} submitLabel={t("activity.add")}
            onSubmit={(body) => create.mutate(body, { onSuccess: (a) => goTo(orgActivityRecord(orgId, a.id)) })} />
        </Panel></>}
  </div>;
}

/** One processing activity (privacy-register spec): what it does, what is missing, its impact
 *  assessment and its history. */
export function ActivityRecordView({ org, activityId }: { org: Membership; activityId: string }) {
  const t = useTranslations("privacy");
  const crumbs = useCrumbs(org);
  const orgId = org.organization_id;
  const query = useActivityRecord(orgId, activityId);
  const rules = usePrivacyRules(orgId);
  if (query.isPending || rules.isPending) return <><PageHeader crumbs={crumbs} title={t("activityColumn")} /><Loading /></>;
  if (query.isError) return <><PageHeader crumbs={crumbs} title={t("activityColumn")} /><LoadError error={query.error} onRetry={() => void query.refetch()} /></>;
  if (rules.isError) return <><PageHeader crumbs={crumbs} title={t("activityColumn")} /><LoadError error={rules.error} onRetry={() => void rules.refetch()} /></>;
  const a = query.data;
  return <div className="panel-grid">
    <PageHeader crumbs={[...crumbs, { label: a.name }]} title={a.name} description={a.purpose} actions={<ActivityStatus activity={a} />} />
    <LegalNotice rules={rules.data} />
    <Record activity={a} rules={rules.data} org={org} />
    <ImpactPanels activity={a} rules={rules.data} org={org} />
    <Panel title={t("history")}><History activity={a} /></Panel>
  </div>;
}

function Record({ activity: a, rules, org }: { activity: ActivityDetail; rules: PrivacyRules; org: Membership }) {
  const t = useTranslations("privacy");
  const f = useTranslations("privacy.activity");
  const s = useTranslations("routines.suppliers");
  const format = useFormatter();
  const read = useRule();
  const orgId = org.organization_id;
  const suppliers = useSuppliers(orgId);
  const update = useUpdateActivity(orgId, a.id);
  const [editing, setEditing] = useState(false);
  const option = (list: PrivacyRules["legal_bases"], key: string | null) => {
    const rule = ruleOf(list, key);
    return rule ? <>{read(rule).title} ({read(rule).cite})<OfficialText rule={rule} /></> : null;
  };
  const facts = [
    ["role", t(`roles.${a.role}`)],
    ...(a.others ? [[a.role === "joint" ? "othersJoint" : "othersProcessor", a.others] as const] : []),
    ["people", a.people], ["data", a.data],
    ["special_data", s(a.special_data ? "yes" : "no")], ["criminal_data", s(a.criminal_data ? "yes" : "no")],
    ["legal_basis", option(rules.legal_bases, a.legal_basis)], ["basis_detail", a.basis_detail],
    ...(a.special_data ? [["special_basis", option(rules.special_bases, a.special_basis)] as const] : []),
    ["recipients", a.recipients],
    ["supplier_ids", a.processor_names.length > 0 ? <ul>{a.processor_names.map((name, i) => <li key={a.supplier_ids[i]}><Link href={orgSupplier(orgId, a.supplier_ids[i]!)} className="text-link underline">{name}</Link></li>)}</ul> : null],
    ["transfers", a.transfers || f("noTransfers")],
    ...(a.transfers ? [["safeguard", option(rules.safeguards, a.safeguard)] as const] : []),
    ["retention", a.retention], ["security", a.security],
  ] as const;
  return <Panel title={t("record")} actions={isContributor(org.role) && !editing ? <button type="button" className="dashboard-button" onClick={() => setEditing(true)}>{s("edit")}</button> : null}>
    {a.missing.length > 0 && !editing ? <p className="missing-line">{t("missingList", { list: format.list(a.missing.map((m) => t(`missing.${m}`)), { type: "conjunction" }) })}</p> : null}
    {editing ? suppliers.isError ? <><LoadError error={suppliers.error} onRetry={() => void suppliers.refetch()} /><button type="button" className="dashboard-button" onClick={() => setEditing(false)}>{s("cancel")}</button></> : suppliers.data ? <ActivityForm activity={a} rules={rules} suppliers={suppliers.data} pending={update.isPending} error={update.error} submitLabel={s("save")}
      onSubmit={(body) => update.mutate(body, { onSuccess: () => setEditing(false) })}
      cancel={<button type="button" className="dashboard-button" onClick={() => { update.reset(); setEditing(false); }}>{s("cancel")}</button>} /> : <Loading />
      : <dl className="record-facts">{facts.map(([key, value]) => <div key={key}><dt>{f(key)}</dt><dd className={value ? undefined : "text-muted"}>{value || s("notRecorded")}</dd></div>)}</dl>}
    {editing ? null : <div className="rule-list"><OfficialText rule={a.role === "processor" ? rules.register_processor : rules.register_controller} summary={t("whatRecordHolds")} /></div>}
  </Panel>;
}

const FIELDS = { name: "name", role: "role", others: "others", purpose: "purpose", people: "people", data: "data", special_data: "special_data", criminal_data: "criminal_data",
  legal_basis: "legal_basis", basis_detail: "basis_detail", special_basis: "special_basis", recipients: "recipients", supplier_ids: "supplier_ids", transfers: "transfers",
  safeguard: "safeguard", retention: "retention", security: "security", ended_on: "ended_on" } as const;

/** Each version against the one before it: what changed, latest first. */
function History({ activity }: { activity: ActivityDetail }) {
  const t = useTranslations("privacy");
  const f = useTranslations("privacy.activity");
  const format = useFormatter();
  return <ol className="update-list">{activity.versions.map((v, i) => {
    const before = activity.versions[i + 1];
    const changed = before ? (Object.keys(FIELDS) as (keyof typeof FIELDS)[]).filter((k) => String(v[k]) !== String(before[k])).map((k) => f(FIELDS[k])) : [];
    return <li key={v.recorded_at}>
      <span className="text-sm text-muted tabular-nums">{format.dateTime(new Date(v.recorded_at), { dateStyle: "medium", timeStyle: "short" })}</span>
      <span>{before ? t("changed", { fields: format.list(changed, { type: "conjunction" }) }) : t("firstVersion")}</span>
    </li>;
  })}</ol>;
}
