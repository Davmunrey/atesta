"use client";

import { useFormatter, useTranslations } from "next-intl";
import { SidePanel } from "@atesta/ui/overlay";
import { PageHeader, Panel } from "@atesta/ui/page-frame";
import { orgHome as homeOf } from "@/lib/org";
import { useId, useState } from "react";
import { useCancelClosure, useRequestClosure, useSetOrganizationLocale } from "@/lib/api/hooks";
import type { Membership } from "@/lib/org";
import { ErrorMessage } from "@atesta/ui/error-message";
import type { Locale } from "@atesta/ui/i18n/locale";
import { legalEntity } from "@/content/legal-entity";
import { BrandPanel } from "./brand";
import { BillingDetails } from "./billing-details";

/** Owner settings (organization-closure spec): take the data, or close the organization. */
export function SettingsView({ org }: { org: Membership }) {
  const t = useTranslations("settings");
  const format = useFormatter();
  const id = useId();
  const request = useRequestClosure(org.organization_id);
  const cancel = useCancelClosure(org.organization_id);
  const [typed, setTyped] = useState("");
  const [confirming, setConfirming] = useState(false);
  if (org.role !== "owner") return <p className="text-muted">{t("ownersOnly")}</p>;
  const closing = org.closure_erase_after;
  const day = (iso: string) => format.dateTime(new Date(iso), { dateStyle: "long" });
  return <div className="panel-grid">
    <PageHeader crumbs={[{ label: org.organization_name, href: homeOf(org.organization_id) }, { label: t("crumb") }]} title={t("crumb")} />

    {org.suspended ? null : <LanguagePanel org={org} />}

    {org.suspended ? null : <BrandPanel org={org} />}

    <BillingDetails orgId={org.organization_id} />

    <Panel title={t("exportTitle")} help={t("exportHelp")} className="panel-flow">
      <p className="flex flex-wrap gap-3">
        <a className="dashboard-button action-link" href={`/api/v1/orgs/${encodeURIComponent(org.organization_id)}/export`} download>{t("exportAction")}</a>
        <a className="dashboard-button action-link" href={`/api/v1/orgs/${encodeURIComponent(org.organization_id)}/export/files`} download>{t("exportFiles")}</a>
      </p>
    </Panel>

    <Panel title={t("closeTitle")} className="danger-zone panel-flow">
      {closing ? <>
        <p role="status">{t("closing", { date: day(closing) })}</p>
        {org.closure_origin === "operator" ? <p className="text-muted">{t("closingByAtesta", { email: legalEntity.email })}</p> : <>
          {cancel.isError ? <ErrorMessage error={cancel.error} /> : null}
          <p><button type="button" className="dashboard-button" disabled={cancel.isPending} onClick={() => cancel.mutate()}>{t("cancelAction")}</button></p>
        </>}
      </> : <p><button type="button" className="dashboard-button" aria-haspopup="dialog" onClick={() => setConfirming(true)}>{t("closeAction")}</button></p>}
      {confirming && !closing ? <SidePanel title={t("closeTitle")} onClose={() => setConfirming(false)}><div className="grid gap-4">
        <p>{t("closeHelp")}</p>
        <form className="grid justify-items-start gap-3" onSubmit={(e) => { e.preventDefault(); request.mutate(typed, { onSuccess: () => { setConfirming(false); setTyped(""); } }); }}>
          <span className="flex flex-col gap-1">
            <label htmlFor={`${id}-name`}>{t("confirmLabel", { org: org.organization_name })}</label>
            <input id={`${id}-name`} value={typed} onChange={(e) => setTyped(e.target.value)} autoComplete="off" className="rounded-md border border-border bg-bg px-3 py-2" />
          </span>
          <button type="submit" disabled={typed !== org.organization_name || request.isPending} className="rounded-md bg-danger px-4 py-2 font-medium text-danger-fg">{t("closeAction")}</button>
        </form>
        {request.isError ? <ErrorMessage error={request.error} /> : null}
      </div></SidePanel> : null}
    </Panel>
  </div>;
}

const LANGUAGES: Record<Locale, string> = { es: "Español", en: "English" };

/** The organization's email language (notifications spec PR 2): owner only, like the rest. */
function LanguagePanel({ org }: { org: Membership }) {
  const t = useTranslations("settings");
  const id = useId();
  const save = useSetOrganizationLocale(org.organization_id);
  const [locale, setLocale] = useState<Locale>(org.organization_locale ?? "es");
  return <Panel title={t("languageTitle")} help={t("languageHelp")} className="panel-flow">
    <form className="flex flex-wrap items-end gap-3" onSubmit={(e) => { e.preventDefault(); save.mutate(locale); }}>
      <span className="flex flex-col gap-1">
        <label htmlFor={`${id}-locale`}>{t("languageLabel")}</label>
        <select id={`${id}-locale`} value={locale} onChange={(e) => setLocale(e.target.value as Locale)} className="rounded-md border border-border bg-bg px-3 py-2">
          {(Object.keys(LANGUAGES) as Locale[]).map((l) => <option key={l} value={l} lang={l}>{LANGUAGES[l]}</option>)}
        </select>
      </span>
      <button type="submit" className="dashboard-button" disabled={save.isPending}>{t("languageSave")}</button>
    </form>
    {save.isSuccess ? <p role="status">{t("languageSaved", { language: LANGUAGES[save.data.locale] })}</p> : null}
    {save.isError ? <ErrorMessage error={save.error} /> : null}
  </Panel>;
}
