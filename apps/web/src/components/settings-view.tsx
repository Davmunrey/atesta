"use client";

import { useTranslations } from "next-intl";
import { useState } from "react";
import { ErrorMessage } from "@atesta/ui/error-message";
import { PageHeader, Panel } from "@atesta/ui/page-frame";
import { orgHome as homeOf } from "@/lib/org";
import type { Membership } from "@/lib/org";
import { useSetOrganizationLocale } from "@/lib/api/hooks";
import { AiPanel } from "./ai-settings";
import { BrandPanel } from "./brand";
import { BillingDetails } from "./billing-details";
import { CompanyOnlyPanel } from "./company-only";
import { LeaveAtesta, TakeAway } from "./leaving";
import { LanguageSelect, type OutgoingLanguage } from "./outgoing";

/** Owner settings (organization-closure spec): take the data, pause or close the organization. */
export function SettingsView({ org }: { org: Membership }) {
  const t = useTranslations("settings");
  if (org.role !== "owner") return <p className="text-muted">{t("ownersOnly")}</p>;
  return <div className="panel-grid">
    <PageHeader crumbs={[{ label: org.organization_name, href: homeOf(org.organization_id) }, { label: t("crumb") }]} title={t("crumb")} />

    {org.suspended ? null : <LanguagePanel org={org} />}

    {org.suspended ? null : <BrandPanel org={org} />}

    {org.suspended ? null : <CompanyOnlyPanel org={org} />}

    {org.suspended ? null : <AiPanel org={org} />}

    <BillingDetails orgId={org.organization_id} />

    <TakeAway org={org} />

    <LeaveAtesta org={org} />
  </div>;
}

/** The language of what leaves Atesta (english-only spec): owner only, like the rest. */
function LanguagePanel({ org }: { org: Membership }) {
  const t = useTranslations("settings");
  const o = useTranslations("outgoing.names");
  const save = useSetOrganizationLocale(org.organization_id);
  const [language, setLanguage] = useState<OutgoingLanguage>(org.organization_locale ?? "en");
  return <Panel title={t("languageTitle")} help={t("languageHelp")} className="panel-flow">
    <form className="flex flex-wrap items-end gap-3" onSubmit={(e) => { e.preventDefault(); save.mutate(language); }}>
      <LanguageSelect label={t("languageLabel")} value={language} onChange={setLanguage} />
      <button type="submit" className="dashboard-button" disabled={save.isPending}>{t("languageSave")}</button>
    </form>
    {save.isSuccess ? <p role="status">{t("languageSaved", { language: o(save.data.locale) })}</p> : null}
    {save.isError ? <ErrorMessage error={save.error} /> : null}
  </Panel>;
}
