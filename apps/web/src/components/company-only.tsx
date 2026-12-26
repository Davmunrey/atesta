"use client";

import { useTranslations } from "next-intl";
import { useState } from "react";
import { LOGOUT_URL } from "@atesta/ui/auth";
import { ErrorMessage } from "@atesta/ui/error-message";
import { SidePanel } from "@atesta/ui/overlay";
import { LoadError, Loading, PageHeader, Panel } from "@atesta/ui/page-frame";
import { useCompanyOnly, useMembers, useSignInProviders } from "@/lib/api/hooks";
import { signOutDrafts } from "@/lib/measure-draft";
import type { Membership } from "@/lib/org";
import { useMe } from "./auth-gate";
import { LeaveOrganization } from "./departure-panel";

/** In Settings: an owner lets in only who signs in with Microsoft or Google (company-sign-in spec). */
export function CompanyOnlyPanel({ org }: { org: Membership }) {
  const t = useTranslations("companyOnly");
  const providers = useSignInProviders().data;
  const set = useCompanyOnly(org.organization_id);
  const [asking, setAsking] = useState(false);
  const on = Boolean(org.company_sign_in_only);
  if (!on && !providers?.microsoft && !providers?.google) return null; // nothing to require in this installation
  return <Panel title={t("title")} help={t("help")} className="panel-flow">
    <p>{t(on ? "on" : "off")}</p>
    <p>{on ? <button type="button" className="dashboard-button" disabled={set.isPending} onClick={() => set.mutate(false)}>{t("accept")}</button>
      : <button type="button" className="dashboard-button" aria-haspopup="dialog" onClick={() => setAsking(true)}>{t("require")}</button>}</p>
    {set.isError && !asking ? <ErrorMessage error={set.error} /> : null}
    {asking && !on ? <SidePanel title={t("panelTitle")} onClose={() => setAsking(false)}><Consequences org={org} set={set} onDone={() => setAsking(false)} /></SidePanel> : null}
  </Panel>;
}

/** Who is left out, by name, before anything changes. */
function Consequences({ org, set, onDone }: { org: Membership; set: ReturnType<typeof useCompanyOnly>; onDone: () => void }) {
  const t = useTranslations("companyOnly");
  const me = useMe();
  const members = useMembers(org.organization_id);
  if (me.sign_in === "email") return <p>{t("selfFirst")}</p>;
  if (members.isPending) return <Loading />;
  if (members.isError) return <LoadError error={members.error} onRetry={() => void members.refetch()} />;
  const out = members.data.filter((m) => m.sign_in === "email");
  return <div className="grid gap-4">
    <p>{t("leftOut", { count: out.length })}</p>
    {out.length > 0 ? <>
      <ul className="grid list-disc gap-2 ps-5">{out.map((m) => <li key={m.user_id} className="break-words">{m.display_name ? `${m.display_name} (${m.email})` : m.email}</li>)}</ul>
      <p>{t("invite")}</p>
    </> : null}
    <ul className="grid list-disc gap-2 ps-5">{(["auditors", "keys", "mail", "invitations", "links"] as const).map((k) => <li key={k}>{t(`also.${k}`)}</li>)}</ul>
    <p><button type="button" className="button-primary" disabled={set.isPending} onClick={() => set.mutate(true, { onSuccess: onDone })}>{t("confirm")}</button></p>
    {set.isError ? <ErrorMessage error={set.error} /> : null}
  </div>;
}

/** In place of every page of the organization, for an account that it does not let in. */
export function CompanyOnlyView({ org }: { org: Membership }) {
  const t = useTranslations("companyOnly");
  const { email, id } = useMe();
  return <div className="panel-grid">
    <PageHeader title={t("blockedTitle")} description={<p>{t("blocked", { org: org.organization_name, email })}</p>} />
    <Panel className="panel-flow">
      <p>{t("blockedHow", { org: org.organization_name })}</p>
      <p className="flex flex-wrap gap-3">
        <a className="button-primary" href={LOGOUT_URL} onClick={signOutDrafts}>{t("signOut")}</a>
        <LeaveOrganization org={org} userId={id} />
      </p>
    </Panel>
  </div>;
}
