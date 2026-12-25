"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useFormatter, useLocale, useTranslations } from "next-intl";
import { type FormEvent, useId, useState } from "react";
import { type Policy, type PolicyTemplate, useCreatePolicy, usePolicies, usePolicyTemplates, useRetiredPolicies, useSingleMutate } from "@/lib/api/routines";
import { type Membership, orgHome, orgPolicy, orgReadDocument } from "@/lib/org";
import { canReviewControls } from "@/lib/permissions";
import { hasUnapprovedChanges } from "@/lib/summaries";
import { Badge } from "@atesta/ui/badge";
import { ErrorMessage } from "@atesta/ui/error-message";
import { Empty, LoadError, Loading, PageHeader, Panel } from "@atesta/ui/page-frame";
import { ReadDocumentLink } from "./document-reader";
import { ApproveForm } from "./policy-approval";
import { PolicyDocument } from "./policy-document";
import { CreateButton, CreateFrom, CreatePanel, type CreateState, useCreatePanel } from "./create-panel";
import { RecordSummary, useRecordStates } from "./record-summary";
import { isoToday } from "@/lib/today";

/** Policies (written-policies spec): the register, and three ways to start one. */
export function PoliciesView({ org }: { org: Membership }) {
  const t = useTranslations("routines.policies");
  const list = usePolicies(org.organization_id);
  const admin = canReviewControls(org.role);
  const states = useRecordStates();
  const form = useCreatePanel();
  return <div className="panel-grid">
    <PageHeader crumbs={[{ label: org.organization_name, href: orgHome(org.organization_id) }, { label: t("title") }]} title={t("title")} help={t("intro")}
      actions={admin ? <CreateButton panel={form}>{t("create")}</CreateButton> : null} />
    {admin ? <CreatePolicy orgId={org.organization_id} panel={form} /> : null}
    {list.data?.length ? <RecordSummary state={states.policies(list.data)} /> : null}
    <Panel title={t("list")}>
      {list.isPending ? <Loading label={t("loading")} /> : list.isError ? <LoadError error={list.error} onRetry={() => void list.refetch()} />
        : list.data.length === 0 ? <Empty><strong className="empty-title">{t("empty")}</strong> {t("emptyHelp")}</Empty>
        : <ul className="policy-list">{list.data.map((p) => <PolicyRow key={p.id} policy={p} orgId={org.organization_id} admin={admin} />)}</ul>}
      <Retired orgId={org.organization_id} />
    </Panel>
    {admin ? <Templates orgId={org.organization_id} used={list.data ?? []} /> : null}
  </div>;
}

/** Where a policy stands: its approval first, then its review date, then changes still to approve. */
export function PolicyStatus({ policy }: { policy: Policy }) {
  const t = useTranslations("routines.policies");
  const format = useFormatter();
  if (!policy.latest || !policy.next_review_on) return <Badge state="policyUnapproved">{t("unapproved")}</Badge>;
  const due = new Date(`${policy.next_review_on}T00:00:00Z`);
  const date = format.dateTime(due, { dateStyle: "medium", timeZone: "UTC" });
  const today = isoToday();
  if (policy.next_review_on < today) return <Badge state="policyReviewOverdue">{t("reviewOverdue", { date })}</Badge>;
  if (hasUnapprovedChanges(policy)) return <Badge state="policyChanges">{t("changes")}</Badge>;
  return <Badge state="policyCurrent">{t("reviewBy", { date })}</Badge>;
}

function PolicyRow({ policy, orgId, admin }: { policy: Policy; orgId: string; admin: boolean }) {
  const t = useTranslations("routines.policies");
  const format = useFormatter();
  const [open, setOpen] = useState(false);
  const linked = !policy.text_number && policy.location_url;
  return <li>
    <div className="policy-row">
      <div className="min-w-0">
        <p className="row-name"><Link href={orgPolicy(orgId, policy.id)}>{policy.title}</Link></p>
        <p className="text-sm text-muted">{policy.latest
          ? t("latest", { version: policy.latest.version, approver: policy.latest.approver_name, date: format.dateTime(new Date(`${policy.latest.approved_on}T00:00:00Z`), { dateStyle: "medium", timeZone: "UTC" }) })
          : t("never")}{linked ? <> · <a href={linked} className="text-link underline" rel="noopener noreferrer" target="_blank">{t("openDocument")}</a></> : null}</p>
      </div>
      <PolicyStatus policy={policy} />
      {/* A linked document is approved here; a text is approved on its page, where it can be read. */}
      {admin && linked ? <button type="button" className="dashboard-button" aria-expanded={open} onClick={() => setOpen(!open)}>{t("approve")}</button>
        : linked ? null : <Link href={orgPolicy(orgId, policy.id)} className="dashboard-button">{t("open")}<span className="sr-only">{t("useTemplateWhich", { title: policy.title })}</span></Link>}
    </div>
    {open ? <ApproveForm policyId={policy.id} orgId={orgId} onDone={() => setOpen(false)} /> : null}
  </li>;
}

function Retired({ orgId }: { orgId: string }) {
  const t = useTranslations("routines.policies");
  const format = useFormatter();
  const { data } = useRetiredPolicies(orgId);
  if (!data?.length) return null;
  return <details className="policy-texts"><summary>{t("retiredList")} ({data.length})</summary>
    <ul className="policy-history">{data.map((p) => <li key={p.id}><p className="row-name"><Link href={orgPolicy(orgId, p.id)}>{p.title}</Link></p>
      {p.retired ? <p className="text-sm text-muted">{t("retiredOn", { date: format.dateTime(new Date(p.retired.retired_at), { dateStyle: "medium" }), reason: p.retired.reason })}</p> : null}</li>)}</ul>
  </details>;
}

function Templates({ orgId, used }: { orgId: string; used: Policy[] }) {
  const t = useTranslations("routines.policies");
  const interfaceLocale = useLocale() === "en" ? "en" : "es";
  const [locale, setLocale] = useState<"es" | "en">(interfaceLocale);
  const templates = usePolicyTemplates(orgId, locale);
  const router = useRouter();
  const create = useCreatePolicy(orgId);
  const send = useSingleMutate(create);
  const id = useId();
  const start = (template: PolicyTemplate) => send({ template_key: template.key, locale, review_months: template.review_months },
    { onSuccess: (policy) => router.push(orgPolicy(orgId, policy.id)) });
  const unreviewed = !templates.data || templates.data.some((x) => !x.reviewed_by);
  return <Panel title={t("templates")} description={unreviewed ? t("templatesHelp") : undefined} help={unreviewed ? undefined : t("templatesReviewedHelp")}
    actions={<span className="template-language"><label htmlFor={id}>{t("templateLanguage")}</label>
      <select id={id} className="field" value={locale} onChange={(e) => setLocale(e.target.value === "en" ? "en" : "es")}><option value="es">{t("langEs")}</option><option value="en">{t("langEn")}</option></select></span>}>
    {create.isError ? <ErrorMessage error={create.error} /> : null}
    {templates.isPending ? <Loading label={t("loading")} /> : templates.isError ? <LoadError error={templates.error} onRetry={() => void templates.refetch()} />
      : <ul className="policy-list" lang={locale === interfaceLocale ? undefined : locale}>{templates.data.map((x) => <li key={x.key}>
        <div className="policy-row template-row">
          <div className="min-w-0"><h3>{x.title}</h3><p className="text-sm text-muted">{x.purpose}</p></div>
          {used.some((p) => p.template_key === x.key) ? <span className="text-sm text-muted" lang={interfaceLocale}>{t("templateUsed")}</span> : <span />}
          <button type="button" className="dashboard-button" lang={interfaceLocale} disabled={create.isPending || create.isSuccess} onClick={() => start(x)}>{t("useTemplate")}<span className="sr-only">{t("useTemplateWhich", { title: x.title })}</span></button>
        </div>
        <details className="policy-texts"><summary lang={interfaceLocale}>{t("preview")}<span className="sr-only">{t("useTemplateWhich", { title: x.title })}</span></summary><PolicyDocument body={x.body} /></details>
      </li>)}</ul>}
  </Panel>;
}

function CreatePolicy({ orgId, panel }: { orgId: string; panel: CreateState }) {
  const t = useTranslations("routines.policies");
  const router = useRouter();
  const create = useCreatePolicy(orgId);
  const send = useSingleMutate(create);
  const [link, setLink] = useState(false);
  const ids = { title: useId(), url: useId(), months: useId(), atesta: useId(), link: useId() };
  function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const data = new FormData(e.currentTarget);
    send({ title: String(data.get("title") ?? ""), location_url: link ? String(data.get("location_url") ?? "") : null, locale: "es", review_months: Number(data.get("review_months") ?? 12) },
      { onSuccess: (policy) => { if (link) panel.close(); else router.push(orgPolicy(orgId, policy.id)); } });
  }
  return <CreatePanel panel={panel} title={t("create")} description={t("createHelp")}>
    <CreateFrom><ReadDocumentLink href={orgReadDocument(orgId, { policy: true })}>{t("readDocument")}</ReadDocumentLink></CreateFrom>
    <form onSubmit={submit} className="routine-form">
      <fieldset className="routine-form-wide policy-where"><legend>{t("where")}</legend>
        <span className="checkbox-row"><input id={ids.atesta} type="radio" name="where" checked={!link} onChange={() => setLink(false)} /><label htmlFor={ids.atesta}>{t("whereAtesta")}</label></span>
        <span className="checkbox-row"><input id={ids.link} type="radio" name="where" checked={link} onChange={() => setLink(true)} /><label htmlFor={ids.link}>{t("whereLink")}</label></span>
      </fieldset>
      <span><label htmlFor={ids.title}>{t("policyTitle")}</label><input id={ids.title} name="title" required maxLength={200} /></span>
      {link ? <span><label htmlFor={ids.url}>{t("location")}</label><input id={ids.url} name="location_url" type="url" required pattern="https://.+" maxLength={2000} /></span> : null}
      <span><label htmlFor={ids.months}>{t("reviewMonths")}</label><input id={ids.months} name="review_months" type="number" min={1} max={36} defaultValue={12} required /></span>
      <div className="form-actions"><button type="submit" className="button-primary" disabled={create.isPending}>{t("add")}</button></div>
      {create.isError ? <ErrorMessage error={create.error} /> : null}
    </form>
  </CreatePanel>;
}
