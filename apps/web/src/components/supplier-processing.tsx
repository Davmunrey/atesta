"use client";

import { useFormatter, useTranslations } from "next-intl";
import { type FormEvent, useId, useState } from "react";
import { type PrivacyRules, SUBCONTRACTING, SUPPLIER_ROLES, type SupplierProcessing, type SupplierProcessingInput, usePrivacyRules, useProcessingRegister, useSaveSupplierProcessing, useSupplierProcessing } from "@/lib/api/privacy";
import type { Supplier } from "@/lib/api/suppliers";
import type { Membership } from "@/lib/org";
import { isContributor } from "@/lib/permissions";
import { ErrorMessage } from "@atesta/ui/error-message";
import { LoadError, Loading, Panel } from "@atesta/ui/page-frame";
import { OfficialText, useRule } from "./privacy-rules";

/** What this supplier is in the processing of personal data (privacy-register spec, issue 608): a part
 *  of the supplier's page, never a second list of processors. */
export function SupplierProcessingPanel({ supplier: s, org }: { supplier: Supplier; org: Membership }) {
  const t = useTranslations("privacy.supplier");
  const c = useTranslations("routines.suppliers");
  const query = useSupplierProcessing(org.organization_id, s.id);
  const rules = usePrivacyRules(org.organization_id);
  const register = useProcessingRegister(org.organization_id);
  const [editing, setEditing] = useState(false);
  const named = register.data?.processors.some((x) => x.supplier_id === s.id); // an activity says it processes data
  if (!s.personal_data && !query.data && !named) return null;
  if (query.isPending || rules.isPending) return <Panel title={t("title")}><Loading /></Panel>;
  if (query.isError || rules.isError) return <Panel title={t("title")}><LoadError error={query.error ?? rules.error} onRetry={() => { void query.refetch(); void rules.refetch(); }} /></Panel>;
  const now = query.data;
  return <Panel title={t("title")} description={t("help")} actions={isContributor(org.role) && !editing ? <button type="button" className="dashboard-button" onClick={() => setEditing(true)}>{t(now ? "edit" : "record")}</button> : null}>
    {editing ? <ProcessingForm supplier={s} now={now} rules={rules.data} orgId={org.organization_id} done={() => setEditing(false)} />
      : now ? <Recorded supplier={s} now={now} rules={rules.data} /> : <p className="text-muted">{c("notRecorded")}</p>}
  </Panel>;
}

function Recorded({ supplier, now, rules }: { supplier: Supplier; now: SupplierProcessing; rules: PrivacyRules }) {
  const t = useTranslations("privacy.supplier");
  const p = useTranslations("privacy");
  const c = useTranslations("routines.suppliers");
  const format = useFormatter();
  const read = useRule();
  const contract = supplier.documents.find((d) => d.id === now.document_id);
  const has = rules.processor_terms.filter((r) => now.terms.includes(r.key));
  const missing = rules.processor_terms.filter((r) => !now.terms.includes(r.key));
  const names = (list: typeof has) => format.list(list.map((r) => read(r).title), { type: "conjunction" });
  return <>
    <dl className="record-facts">
      <div><dt>{t("role")}</dt><dd>{p(`supplierRoles.${now.role}`)}</dd></div>
      <div><dt>{t("contract")}</dt><dd className={contract ? undefined : "text-muted"}>{contract?.title ?? c("notRecorded")}</dd></div>
      {now.role === "processor" ? <>
        <div><dt>{t("subcontracting")}</dt><dd className={now.subcontracting ? undefined : "text-muted"}>{now.subcontracting ? t(`subcontractingOptions.${now.subcontracting}`) : c("notRecorded")}</dd></div>
        <div><dt>{t("terms")}</dt><dd>{has.length > 0 ? <span className="block">{names(has)}.</span> : null}{missing.length > 0 ? <span className="block text-muted">{c("notCovered", { list: names(missing) })}</span> : null}</dd></div>
      </> : null}
    </dl>
    {contract?.withdrawn_at ? <p className="missing-line">{t("contractWithdrawn")}</p> : null}
  </>;
}

function ProcessingForm({ supplier, now, rules, orgId, done }: { supplier: Supplier; now: SupplierProcessing | null | undefined; rules: PrivacyRules; orgId: string; done: () => void }) {
  const t = useTranslations("privacy.supplier");
  const p = useTranslations("privacy");
  const c = useTranslations("routines.suppliers");
  const read = useRule();
  const id = useId();
  const save = useSaveSupplierProcessing(orgId, supplier.id);
  const [role, setRole] = useState<SupplierProcessingInput["role"]>(now?.role ?? "processor");
  const contracts = supplier.documents.filter((d) => d.kind === "contract" && !d.withdrawn_at);
  const processor = role === "processor";
  function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const data = new FormData(e.currentTarget);
    save.mutate({ role, document_id: String(data.get("document_id") ?? "") || null, terms: data.getAll("terms").map(String), subcontracting: (String(data.get("subcontracting") ?? "") || null) as SupplierProcessingInput["subcontracting"] }, { onSuccess: done });
  }
  return <form onSubmit={submit} className="routine-form">
    <span className="routine-form-wide"><label htmlFor={`${id}-role`}>{t("role")}</label>
      <select id={`${id}-role`} value={role} onChange={(e) => setRole(e.target.value as SupplierProcessingInput["role"])}>{SUPPLIER_ROLES.map((r) => <option key={r} value={r}>{t(`roleHelp.${r}`)}</option>)}</select></span>
    <span><label htmlFor={`${id}-contract`}>{t("contract")}</label>
      <select id={`${id}-contract`} name="document_id" defaultValue={contracts.some((d) => d.id === now?.document_id) ? now?.document_id ?? "" : ""} aria-describedby={contracts.length === 0 ? `${id}-contract-help` : undefined}>
        <option value="">{c("notRecorded")}</option>{contracts.map((d) => <option key={d.id} value={d.id}>{d.title}</option>)}</select>
      {contracts.length === 0 ? <span id={`${id}-contract-help`} className="text-sm text-muted">{t("noContracts")}</span> : null}</span>
    {processor ? <>
      <span><label htmlFor={`${id}-sub`}>{t("subcontracting")}</label>
        <select id={`${id}-sub`} name="subcontracting" defaultValue={now?.subcontracting ?? ""}><option value="">{c("notRecorded")}</option>{SUBCONTRACTING.map((o) => <option key={o} value={o}>{t(`subcontractingOptions.${o}`)}</option>)}</select></span>
      <fieldset className="routine-form-wide" aria-describedby={`${id}-terms-help`}><legend>{t("terms")}</legend>
        <p id={`${id}-terms-help`} className="text-sm text-muted">{t("termsHelp")}</p>
        <div className="criteria-choices">{rules.processor_terms.map((r) => <div key={r.key}><span className="checkbox-row"><input id={`${id}-${r.key}`} name="terms" value={r.key} type="checkbox" defaultChecked={now?.terms.includes(r.key)} /><label htmlFor={`${id}-${r.key}`}>{read(r).title}</label></span><OfficialText rule={r} /></div>)}</div>
      </fieldset></> : null}
    <p className="routine-form-wide text-sm text-muted">{rules.reviewed_by ? p("reviewedBy", { name: rules.reviewed_by }) : p("pendingReview")}</p>
    <div className="form-actions"><button type="submit" className="button-primary" disabled={save.isPending}>{c("save")}</button><button type="button" className="dashboard-button" onClick={done}>{c("cancel")}</button></div>
    {save.isError ? <ErrorMessage error={save.error} /> : null}
  </form>;
}
