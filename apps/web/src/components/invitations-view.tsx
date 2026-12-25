"use client";

import { useFormatter, useTranslations } from "next-intl";
import { Empty, LoadError, Loading, PageHeader, Panel } from "@atesta/ui/page-frame";
import { orgHome as homeOf, orgMembers } from "@/lib/org";
import { useId, useState } from "react";
import { useCreateInvitation, useInvitations, useRevokeInvitation } from "@/lib/api/hooks";
import type { Membership } from "@/lib/org";
import { type Role, auditorWindow, invitableRoles } from "@/lib/permissions";
import { ErrorMessage } from "@atesta/ui/error-message";

export function InvitationsView({ org }: { org: Membership }) {
  const t = useTranslations();
  const format = useFormatter();
  const id = useId();
  const list = useInvitations(org.organization_id);
  const create = useCreateInvitation(org.organization_id);
  const revoke = useRevokeInvitation(org.organization_id);
  const [confirming, setConfirming] = useState<string | null>(null);
  const [role, setRole] = useState<Role>("member");
  const range = auditorWindow();

  function onSubmit(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = event.currentTarget;
    const data = new FormData(form);
    create.mutate(
      {
        email: String(data.get("email") ?? "").trim(),
        role,
        access_expires_on: role === "auditor" ? String(data.get("access_expires_on") ?? "") : null,
      },
      { onSuccess: () => { form.reset(); setRole("member"); } },
    );
  }

  return (
    <div className="panel-grid">
      <PageHeader crumbs={[{ label: org.organization_name, href: homeOf(org.organization_id) }, { label: t("org.members"), href: orgMembers(org.organization_id) }, { label: t("org.invitations") }]}
        title={t("org.invitations")} help={t("org.invitationsHelp")} />
      <Panel title={t("invitations.invite")}>
      <form onSubmit={onSubmit} className="flex flex-wrap items-end gap-3">
        <span className="flex flex-col gap-1">
          <label htmlFor={`${id}-email`}>{t("invitations.email")}</label>
          <input id={`${id}-email`} name="email" type="email" required maxLength={320} className="rounded-md border border-border bg-bg px-3 py-2" />
        </span>
        <span className="flex flex-col gap-1">
          <label htmlFor={`${id}-role`}>{t("invitations.role")}</label>
          <select id={`${id}-role`} name="role" value={role} onChange={(event) => setRole(event.target.value as Role)} className="rounded-md border border-border bg-bg px-2 py-2">
            {invitableRoles(org.role).map((role) => (
              <option key={role} value={role}>
                {t(`roles.${role}`)}
              </option>
            ))}
          </select>
        </span>
        {role === "auditor" ? <span className="flex flex-col gap-1">
          <label htmlFor={`${id}-until`}>{t("invitations.accessUntil")}</label>
          <input id={`${id}-until`} name="access_expires_on" type="date" required min={range.min} max={range.max}
            aria-describedby={`${id}-until-help`} className="rounded-md border border-border bg-bg px-3 py-2" />
        </span> : null}
        <button type="submit" disabled={create.isPending} className="rounded-md bg-primary px-4 py-2 font-medium text-primary-fg">
          {t("invitations.invite")}
        </button>
      </form>
      {role === "auditor" ? <p id={`${id}-until-help`} className="text-sm text-muted">{t("invitations.accessHelp")}</p> : null}
      {create.isError ? <ErrorMessage error={create.error} /> : null}
      {create.data ? <CreatedLink email={create.data.email} link={create.data.accept_link} byEmail={create.data.by_email} /> : null}
      </Panel>

      <Panel title={t("invitations.pending")}>
      {revoke.isError ? <ErrorMessage error={revoke.error} /> : null}
      {list.isPending ? (
        <Loading />
      ) : list.isError ? (
        <LoadError error={list.error} onRetry={() => void list.refetch()} />
      ) : list.data.length === 0 ? (
        <Empty>{t("invitations.none")}</Empty>
      ) : (
        <ul className="flex flex-col gap-2">
          {list.data.map((i) => (
            <li key={i.id} className="flex flex-wrap items-center gap-3 border-t border-border pt-2">
              <span>{i.email}</span>
              <span className="text-sm text-muted">{t(`roles.${i.role}`)}</span>
              {i.access_expires_on ? <span className="text-sm text-muted">
                {t("invitations.accessOn", { date: format.dateTime(new Date(`${i.access_expires_on}T00:00:00Z`), { dateStyle: "medium", timeZone: "UTC" }) })}
              </span> : null}
              <span className="text-sm text-muted">
                {t("invitations.expires", { date: format.dateTime(new Date(i.expires_at), { dateStyle: "medium" }) })}
              </span>
              {i.emailed_at ? <span className="text-sm text-muted">
                {t("invitations.emailed", { date: format.dateTime(new Date(i.emailed_at), { dateStyle: "medium" }) })}
              </span> : null}
              {confirming === i.id ? (
                <span className="flex gap-2">
                  <button type="button" onClick={() => revoke.mutate(i.id, { onSettled: () => setConfirming(null) })} className="rounded-md bg-danger px-3 py-1 text-danger-fg">
                    {t("members.confirm")}
                  </button>
                  <button type="button" onClick={() => setConfirming(null)} className="underline">
                    {t("members.cancel")}
                  </button>
                </span>
              ) : (
                <button type="button" onClick={() => setConfirming(i.id)} className="underline">
                  {t("invitations.revoke")}
                </button>
              )}
            </li>
          ))}
        </ul>
      )}
      </Panel>
    </div>
  );
}

/** The API keeps only a hash of the token: this is the only time the link exists in full. */
function CreatedLink({ email, link, byEmail }: { email: string; link: string; byEmail: boolean }) {
  const t = useTranslations("invitations");
  const [copied, setCopied] = useState(false);
  return (
    <div className="mt-4 flex flex-col gap-2 rounded-md border border-border bg-surface p-4">
      <p>{t(byEmail ? "created" : "createdNoEmail", { email })}</p>
      <p className="font-medium">{t("shownOnce")}</p>
      <input readOnly value={link} aria-label={t("link")} onFocus={(e) => e.currentTarget.select()} className="rounded-md border border-border bg-bg px-3 py-2 font-mono text-sm" />
      <button
        type="button"
        onClick={() => void navigator.clipboard.writeText(link).then(() => setCopied(true))}
        className="self-start rounded-md bg-primary px-3 py-1 text-primary-fg"
      >
        {t("copy")}
      </button>
      <span role="status" className="text-sm text-muted">
        {copied ? t("copied") : ""}
      </span>
    </div>
  );
}
