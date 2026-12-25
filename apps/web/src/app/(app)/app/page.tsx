"use client";

import Link from "next/link";
import { useTranslations } from "next-intl";
import { useMe } from "@/components/auth-gate";
import { CreateOrgForm } from "@/components/create-org-form";
import { brandable } from "@/lib/org";
import { Portfolio } from "@/components/portfolio";

/** First login without memberships lands on the create form; otherwise, the portfolio. */
export default function AppHome() {
  const t = useTranslations();
  const me = useMe();
  const { memberships } = me;
  if (memberships.length === 0) return <CreateOrgForm account={me} />;
  return <Portfolio memberships={memberships}
    actions={<>{brandable(memberships).length > 1 ? <Link href="/app/brand" className="dashboard-button action-link">{t("consultancyBrand.title")}</Link> : null}
      <Link href="/app/new" className="dashboard-button action-link">{t("home.createAnother")}</Link></>} />;
}
