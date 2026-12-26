"use client";

import Link from "next/link";
import { useTranslations } from "next-intl";
import { useMe } from "@/components/auth-gate";
import { CreateOrgForm } from "@/components/create-org-form";
import { MyInvitation } from "@/components/invite-offer";
import { useMyInvitations } from "@/lib/api/hooks";
import { Loading, PageHeader } from "@atesta/ui/page-frame";
import { administered } from "@/lib/org";
import { Portfolio } from "@/components/portfolio";

/** First login without memberships lands on the create form; otherwise, the portfolio. */
export default function AppHome() {
  const t = useTranslations();
  const me = useMe();
  const { memberships } = me;
  const invited = useMyInvitations();
  const offers = (invited.data ?? []).map((offer) => <MyInvitation key={offer.id} offer={offer} name={me.display_name} />);
  if (memberships.length === 0) {
    // Whoever was invited must not meet the form to create an organization first (issue 716).
    if (invited.isPending) return <Loading />;
    if (offers.length === 0) return <CreateOrgForm account={me} />;
    return <div className="panel-grid"><PageHeader title={t("invite.yours", { count: offers.length })} />{offers}
      <p><Link href="/app/new" className="underline">{t("invite.ownInstead")}</Link></p></div>;
  }
  return <>{offers.length ? <div className="panel-grid mb-6">{offers}</div> : null}<Portfolio memberships={memberships} signIn={me.sign_in}
    actions={<>{administered(memberships, me.sign_in).length > 1 ? <><Link href="/app/client-tokens" className="dashboard-button action-link">{t("clientTokens.title")}</Link>
      <Link href="/app/brand" className="dashboard-button action-link">{t("consultancyBrand.title")}</Link></> : null}
      <Link href="/app/new" className="dashboard-button action-link">{t("home.createAnother")}</Link></>} /></>;
}
