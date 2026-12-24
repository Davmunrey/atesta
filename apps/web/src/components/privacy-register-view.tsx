"use client";

import { useLocale, useTranslations } from "next-intl";
import { type PrivacyRules, type ProcessingRegister, registerCsvUrl, usePrivacyRules, useProcessingRegister } from "@/lib/api/privacy";
import { type Membership, orgHome, orgPrivacy } from "@/lib/org";
import { LoadError, Loading, PageHeader } from "@atesta/ui/page-frame";
import { ruleOf, useDay, useRule } from "./privacy-rules";

/** The record of processing on paper (privacy-register spec): what an authority may ask for. */
export function PrivacyRegisterView({ org }: { org: Membership }) {
  const t = useTranslations("privacy");
  const locale = useLocale();
  const orgId = org.organization_id;
  const register = useProcessingRegister(orgId);
  const rules = usePrivacyRules(orgId);
  return <div className="dossier">
    <div className="dossier-toolbar">
      <PageHeader crumbs={[{ label: org.organization_name, href: orgHome(orgId) }, { label: t("title"), href: orgPrivacy(orgId) }, { label: t("paper.title") }]} title={t("paper.title")} description={t("paper.help")}
        actions={<><a href={registerCsvUrl(orgId, locale)} className="dashboard-button" download>{t("csv")}</a>
          <button type="button" className="button-primary" onClick={() => window.print()} disabled={!register.data || !rules.data}>{t("paper.print")}</button></>} />
    </div>
    {register.isPending || rules.isPending ? <Loading /> : register.isError ? <LoadError error={register.error} onRetry={() => void register.refetch()} />
      : rules.isError ? <LoadError error={rules.error} onRetry={() => void rules.refetch()} /> : <Paper register={register.data} rules={rules.data} orgName={org.organization_name} />}
  </div>;
}

function Paper({ register, rules, orgName }: { register: ProcessingRegister; rules: PrivacyRules; orgName: string }) {
  const t = useTranslations("privacy");
  const f = useTranslations("privacy.activity");
  const h = useTranslations("privacy.holder");
  const s = useTranslations("routines.suppliers");
  const read = useRule();
  const day = useDay();
  const p = register.profile;
  const suppliers = new Map(register.processors.map((x) => [x.supplier_id, x.name]));
  const option = (list: PrivacyRules["legal_bases"], key: string | null) => { const r = ruleOf(list, key); return r ? `${read(r).title} (${read(r).cite})` : ""; };
  const last = register.reviews[0];
  return <>
    <section className="dossier-section" aria-labelledby="record-cover">
      <h2 id="record-cover" className="page-title">{p?.controller ?? orgName}</h2>
      <dl className="record-facts">{(["contact", "representative", "officer", "officer_contact"] as const).map((k) => <div key={k}><dt>{h(k)}</dt><dd className={p?.[k] ? undefined : "text-muted"}>{p?.[k] || s("notRecorded")}</dd></div>)}
        <div><dt>{t("paper.confirmed")}</dt><dd className={last ? undefined : "text-muted"}>{last ? day(last.reviewed_on) : t("paper.neverConfirmed")}</dd></div></dl>
      <p className="notice">{rules.reviewed_by ? t("reviewedBy", { name: rules.reviewed_by }) : t("pendingReview")}</p>
    </section>
    {register.activities.length === 0 ? <p className="text-muted">{t("noActivities")}</p> : register.activities.map((a) => {
      const names = a.supplier_ids.map((x) => suppliers.get(x)).filter(Boolean).join("; ");
      const rows: [string, string][] = [
        [f("role"), `${t(`roles.${a.role}`)}${a.others ? ` (${a.others})` : ""}`], [f("purpose"), a.purpose], [f("people"), a.people], [f("data"), a.data],
        [f("special_data"), a.special_data ? option(rules.special_bases, a.special_basis) || s("yes") : s("no")], [f("criminal_data"), s(a.criminal_data ? "yes" : "no")],
        [f("legal_basis"), [option(rules.legal_bases, a.legal_basis), a.basis_detail].filter(Boolean).join(". ")],
        [f("recipients"), a.recipients], [f("supplier_ids"), names], [f("transfers"), a.transfers ? [a.transfers, option(rules.safeguards, a.safeguard)].filter(Boolean).join(". ") : f("noTransfers")],
        [f("retention"), a.retention], [f("security"), a.security], [t("paper.updated"), day(a.updated_at)],
      ];
      return <section key={a.id} className="paper-activity" aria-labelledby={`activity-${a.id}`}>
        <h2 id={`activity-${a.id}`}>{a.name}{a.ended_on ? <span className="text-muted"> · {t("ended", { date: day(a.ended_on) })}</span> : null}</h2>
        <dl className="record-facts">{rows.map(([k, v]) => <div key={k}><dt>{k}</dt><dd className={v ? undefined : "text-muted"}>{v || s("notRecorded")}</dd></div>)}</dl>
      </section>;
    })}
  </>;
}
