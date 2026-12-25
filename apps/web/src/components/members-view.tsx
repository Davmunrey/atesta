"use client";

import { useFormatter, useTranslations } from "next-intl";
import { LoadError, Loading, PageHeader, Panel } from "@atesta/ui/page-frame";
import { orgHome as homeOf, orgInvitations } from "@/lib/org";
import Link from "next/link";
import { useState } from "react";
import { useChangeRole, useMembers, useRemoveMember } from "@/lib/api/hooks";
import type { components } from "@/lib/api/schema";
import type { Membership } from "@/lib/org";
import { ROLES, type Role, auditorWindow, canChangeRoles, canInvite, canRemove } from "@/lib/permissions";
import { useMe } from "./auth-gate";
import { ErrorMessage } from "@atesta/ui/error-message";

/** Two members can share an email, one per way to sign in (company-sign-in spec): say which. */
const companyOf = (m: components["schemas"]["MemberOut"]) => (m.sign_in === "microsoft" || m.sign_in === "google" ? m.sign_in : null);

export function MembersView({ org }: { org: Membership }) {
  const t = useTranslations();
  const me = useMe();
  const list = useMembers(org.organization_id);
  const changeRole = useChangeRole(org.organization_id);
  const remove = useRemoveMember(org.organization_id);
  const [confirming, setConfirming] = useState<string | null>(null);
  const [auditorFor, setAuditorFor] = useState<string | null>(null); // the end date comes first
  const format = useFormatter();
  const range = auditorWindow();

  const header = <PageHeader crumbs={[{ label: org.organization_name, href: homeOf(org.organization_id) }, { label: t("org.members") }]}
    title={t("org.members")} help={t("org.membersHelp")}
    actions={canInvite(org.role) ? <Link href={orgInvitations(org.organization_id)} className="dashboard-button">{t("org.invitations")}</Link> : null} />;
  if (list.isPending) return <>{header}<Loading /></>;
  if (list.isError) return <>{header}<LoadError error={list.error} onRetry={() => void list.refetch()} /></>;
  // The API refuses to leave an organization without an owner, so the button is not offered.
  const owners = list.data.filter((m) => m.role === "owner").length;
  const removable = (m: (typeof list.data)[number]) => canRemove(org.role, m.role) && (m.role !== "owner" || owners > 1);
  const failure = changeRole.error ?? remove.error;

  return (
    <>
      {header}
      {failure ? <ErrorMessage error={failure} /> : null}
      <Panel>
      <div className="table-region" role="region" aria-label={t("org.members")} tabIndex={0}>
      <table className="w-full text-left">
        <thead className="text-sm text-muted">
          <tr>
            <th scope="col">{t("members.member")}</th>
            <th scope="col">{t("members.role")}</th>
            <th scope="col">{t("members.actions")}</th>
          </tr>
        </thead>
        <tbody>
          {list.data.map((m) => (
            <tr key={m.user_id}>
              <td data-label={t("members.member")} className="py-2 pr-4">
                <span>{m.email}</span>
                {companyOf(m) ? <span className="ml-2 text-sm text-muted">{t("members.with", { method: companyOf(m)! })}</span> : null}
                {m.display_name ? <span className="ml-2 text-muted">{m.display_name}</span> : null}
                {m.user_id === me.id ? <span className="ml-2 text-sm text-muted">{t("members.you")}</span> : null}
              </td>
              <td data-label={t("members.role")} className="py-2 pr-4">
                {canChangeRoles(org.role) ? (
                  <select
                    aria-label={t("members.roleOf", { email: m.email })}
                    value={auditorFor === m.user_id ? "auditor" : m.role}
                    disabled={changeRole.isPending}
                    onChange={(event) => {
                      const role = event.target.value as Role;
                      if (role === "auditor") { setAuditorFor(m.user_id); return; }
                      setAuditorFor(null);
                      changeRole.mutate({ userId: m.user_id, role });
                    }}
                    className="field"
                  >
                    {ROLES.map((role) => (
                      <option key={role} value={role}>
                        {t(`roles.${role}`)}
                      </option>
                    ))}
                  </select>
                ) : (
                  t(`roles.${m.role}`)
                )}
                {auditorFor === m.user_id ? (
                  <form className="mt-2 flex flex-wrap items-end gap-2" onSubmit={(event) => {
                    event.preventDefault();
                    const until = String(new FormData(event.currentTarget).get("until") ?? "");
                    changeRole.mutate({ userId: m.user_id, role: "auditor", accessExpiresOn: until }, { onSuccess: () => setAuditorFor(null) });
                  }}>
                    <label className="flex flex-col gap-1 text-sm">{t("members.accessUntil", { email: m.email })}
                      <input name="until" type="date" required min={range.min} max={range.max} className="field" />
                    </label>
                    <button type="submit" disabled={changeRole.isPending} className="button-primary">{t("members.apply")}</button>
                    <button type="button" onClick={() => setAuditorFor(null)} className="dashboard-button">{t("members.cancel")}</button>
                  </form>
                ) : m.access_expires_on ? (
                  <span className="ml-2 text-sm text-muted">
                    {t("members.accessOn", { date: format.dateTime(new Date(`${m.access_expires_on}T00:00:00Z`), { dateStyle: "medium", timeZone: "UTC" }) })}
                  </span>
                ) : null}
              </td>
              <td data-label={t("members.actions")} className="py-2">
                {!removable(m) ? null : confirming === m.user_id ? (
                  <span className="confirm-row">
                    <span>{t("members.confirmRemove", { email: companyOf(m) ? `${m.email} (${t("members.with", { method: companyOf(m)! })})` : m.email })}</span>
                    <button
                      type="button"
                      onClick={() => remove.mutate(m.user_id, { onSettled: () => setConfirming(null) })}
                      className="button-danger"
                    >
                      {t("members.confirm")}
                    </button>
                    <button type="button" onClick={() => setConfirming(null)} className="dashboard-button">
                      {t("members.cancel")}
                    </button>
                  </span>
                ) : (
                  <button type="button" onClick={() => setConfirming(m.user_id)} className="dashboard-button">
                    {t("members.remove")}
                  </button>
                )}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
      </div>
      </Panel>
    </>
  );
}
