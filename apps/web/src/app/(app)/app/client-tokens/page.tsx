"use client";

import { useTranslations } from "next-intl";
import { ErrorMessage } from "@atesta/ui/error-message";
import { PageHeader } from "@atesta/ui/page-frame";
import { ApiError } from "@atesta/ui/api-error";
import { useMe } from "@/components/auth-gate";
import { ClientTokens } from "@/components/client-tokens";
import { administered } from "@/lib/org";

/** A token for each of several clients, made in one step (api-integrators spec, part D). */
export default function ClientTokensPage() {
  const t = useTranslations();
  const me = useMe();
  const clients = administered(me.memberships, me.sign_in);
  if (clients.length === 0) return <ErrorMessage error={new ApiError(403, "identity.forbidden")} />;
  return <div className="panel-grid">
    <PageHeader crumbs={[{ label: t("home.title"), href: "/app" }, { label: t("clientTokens.title") }]} title={t("clientTokens.title")} />
    <ClientTokens clients={clients} /></div>;
}
