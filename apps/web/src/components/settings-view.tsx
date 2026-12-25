"use client";

import { useTranslations } from "next-intl";
import { PageHeader, Panel } from "@atesta/ui/page-frame";
import { orgHome as homeOf } from "@/lib/org";
import { useId, useState } from "react";
import { useSetOrganizationLocale } from "@/lib/api/hooks";
import type { Membership } from "@/lib/org";
import { ErrorMessage } from "@atesta/ui/error-message";
import type { Locale } from "@atesta/ui/i18n/locale";
import { BrandPanel } from "./brand";
import { BillingDetails } from "./billing-details";
import { LeaveAtesta, TakeAway } from "./leaving";

/** Owner settings (organization-closure spec): take the data, pause or close the organization. */
export function SettingsView({ org }: { org: Membership }) {
  const t = useTranslations("settings");
  if (org.role !== "owner") return <p className="text-muted">{t("ownersOnly")}</p>;
  return <div className="panel-grid">
    <PageHeader crumbs={[{ label: org.organization_name, href: homeOf(org.organization_id) }, { label: t("crumb") }]} title={t("crumb")} />

    {org.suspended ? null : <LanguagePanel org={org} />}

    {org.suspended ? null : <BrandPanel org={org} />}

    <BillingDetails orgId={org.organization_id} />

    <TakeAway org={org} />

    <LeaveAtesta org={org} />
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
