"use client";

import { useTranslations } from "next-intl";
import { type FormEvent, useId, useState } from "react";
import { useMe } from "@/components/auth-gate";
import { LeaveOrganization } from "@/components/departure-panel";
import { ChangeName } from "@/components/person-name";
import { useDeleteAccount } from "@/lib/api/hooks";
import { signOutDrafts } from "@/lib/measure-draft";
import { goTo } from "@/lib/navigation";
import { LOGOUT_URL } from "@atesta/ui/auth";
import { ErrorMessage } from "@atesta/ui/error-message";
import { SidePanel } from "@atesta/ui/overlay";
import { PageHeader, Panel } from "@atesta/ui/page-frame";

/** A person's own account (account-deletion spec): who they are here, and the way to delete it. */
export function AccountView() {
  const t = useTranslations("account");
  const home = useTranslations("home");
  const me = useMe();
  return <div className="panel-grid">
    <PageHeader crumbs={[{ label: home("title"), href: "/app" }, { label: t("title") }]} title={t("title")} />
    <Panel title={t("whoTitle")} className="panel-flow">
      <p>{t("signIn", { email: me.email, method: me.sign_in })}</p>
      <p>{me.display_name ? t("name", { name: me.display_name }) : t("noName")}</p>
      <p><ChangeName current={me.display_name} /></p>
    </Panel>
    <Panel title={t("deleteTitle")} className="danger-zone panel-flow">
      <p className="text-muted">{t("deleteWhat")}</p>
      {me.memberships.length > 0 ? <>
        <p>{t("leaveFirst", { count: me.memberships.length })}</p>
        <ul className="take-list">{me.memberships.map((org) => <li key={org.organization_id}>
          <strong>{org.organization_name}</strong><LeaveOrganization org={org} userId={me.id} /></li>)}</ul>
      </> : <DeleteAccount email={me.email} />}
    </Panel>
  </div>;
}

function DeleteAccount({ email }: { email: string }) {
  const t = useTranslations("account");
  const id = useId();
  const request = useDeleteAccount();
  const [open, setOpen] = useState(false);
  const [typed, setTyped] = useState("");
  const matches = typed.trim().toLowerCase() === email.toLowerCase();
  const submit = (e: FormEvent) => {
    e.preventDefault();
    request.mutate(typed, { onSuccess: () => { signOutDrafts(); goTo(LOGOUT_URL); } });
  };
  return <>
    <p><button type="button" className="dashboard-button" aria-haspopup="dialog" onClick={() => setOpen(true)}>{t("deleteAction")}</button></p>
    {open ? <SidePanel title={t("deleteTitle")} onClose={() => setOpen(false)}>
      <form className="register-form" onSubmit={submit}>
        <p>{t("deleteHelp")}</p>
        <p className="text-muted">{t("deleteKept")}</p>
        <span><label htmlFor={id}>{t("confirmLabel", { email })}</label>
          <input id={id} type="email" value={typed} onChange={(e) => setTyped(e.target.value)} autoComplete="off" /></span>
        {request.isError ? <ErrorMessage error={request.error} /> : null}
        <div className="form-actions"><button type="submit" className="button-danger" disabled={!matches || request.isPending || request.isSuccess}>{t("deleteAction")}</button>
          <button type="button" className="dashboard-button" onClick={() => setOpen(false)}>{t("cancel")}</button></div>
      </form>
    </SidePanel> : null}
  </>;
}
