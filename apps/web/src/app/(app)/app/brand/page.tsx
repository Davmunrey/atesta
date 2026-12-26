"use client";

import { useTranslations } from "next-intl";
import { ErrorMessage } from "@atesta/ui/error-message";
import { PageHeader } from "@atesta/ui/page-frame";
import { ApiError } from "@atesta/ui/api-error";
import { useMe } from "@/components/auth-gate";
import { BrandForClients } from "@/components/brand";
import { administered } from "@/lib/org";

/** The consultancy's name and logo for several clients at once (consultancy-brand spec). */
export default function BrandPage() {
  const t = useTranslations();
  const me = useMe();
  const clients = administered(me.memberships, me.sign_in);
  if (clients.length === 0) return <ErrorMessage error={new ApiError(403, "identity.forbidden")} />;
  return <div className="panel-grid">
    <PageHeader crumbs={[{ label: t("home.title"), href: "/app" }, { label: t("consultancyBrand.title") }]} title={t("consultancyBrand.title")} />
    <BrandForClients clients={clients} /></div>;
}
