"use client";

import { useTranslations } from "next-intl";
import { type FormEvent, useId, useState } from "react";
import { useDeparture, useMembers, useMemberWork, useRemoveMember, type WorkKind } from "@/lib/api/hooks";
import { goTo } from "@/lib/navigation";
import type { Membership } from "@/lib/org";
import { canInvite } from "@/lib/permissions";
import { ErrorMessage } from "@atesta/ui/error-message";
import { SidePanel } from "@atesta/ui/overlay";
import { LoadError, Loading } from "@atesta/ui/page-frame";

const KINDS: WorkKind[] = ["measures", "tasks", "records", "risks", "objectives", "followups"];

/** Who takes the work of a person who goes, asked before they go (issue 715). `name` tells apart two people with one email. */
export function DeparturePanel({ org, userId, name, onClose }: { org: Membership; userId: string; name: string; onClose: () => void }) {
  const t = useTranslations("departure");
  const id = useId();
  const work = useMemberWork(org.organization_id, userId);
  const members = useMembers(org.organization_id);
  const remove = useDeparture(org.organization_id);
  const [to, setTo] = useState<Partial<Record<WorkKind, string>>>({});
  const held = KINDS.filter((kind) => (work.data?.[kind] ?? 0) > 0);
  const others = (members.data ?? []).filter((m) => m.role !== "auditor" && m.user_id !== userId);
  const submit = (e: FormEvent) => {
    e.preventDefault();
    const handTo = Object.fromEntries(held.map((kind) => [kind, to[kind] || null]));
    remove.mutate({ userId, handTo }, { onSuccess: onClose });
  };
  return <SidePanel title={t("title", { name })} onClose={onClose}>
    {work.isPending || members.isPending ? <Loading /> : work.isError ? <LoadError error={work.error} onRetry={() => void work.refetch()} />
      : members.isError ? <LoadError error={members.error} onRetry={() => void members.refetch()} />
      : <form onSubmit={submit} className="register-form" aria-label={t("title", { name })}>
        <p>{held.length ? t("holds") : t("nothing")}</p>
        {held.map((kind) => <span key={kind}><label htmlFor={`${id}-${kind}`}>{t(`kinds.${kind}`, { count: work.data[kind] })}</label>
          <select id={`${id}-${kind}`} value={to[kind] ?? ""} onChange={(e) => setTo({ ...to, [kind]: e.target.value })}>
            <option value="">{t("nobody")}</option>
            {others.map((m) => <option key={m.user_id} value={m.user_id}>{m.display_name ?? m.email}</option>)}
          </select></span>)}
        <p className="text-sm text-muted">{t("kept")}</p>
        {remove.isError ? <ErrorMessage error={remove.error} /> : null}
        <div className="form-actions"><button type="submit" className="button-danger" disabled={remove.isPending}>{t("remove")}</button>
          <button type="button" className="dashboard-button" onClick={onClose}>{t("cancel")}</button></div>
      </form>}
  </SidePanel>;
}

/** Leaving on one's own. An administrator chooses who takes their work; for anyone else it is left for them to give. */
export function LeaveOrganization({ org, userId }: { org: Membership; userId: string }) {
  const t = useTranslations("departure");
  const leave = useRemoveMember(org.organization_id);
  const [open, setOpen] = useState(false);
  const close = () => setOpen(false);
  return <>
    <button type="button" className="dashboard-button" aria-haspopup="dialog" onClick={() => setOpen(true)}>{t("leave")}</button>
    {open ? <SidePanel title={t("leaveTitle", { org: org.organization_name })} onClose={close}>
      <div className="register-form">
        <p>{t(org.role === "auditor" ? "leaveAuditor" : canInvite(org.role) ? "leaveAdmin" : "leaveMember")}</p>
        {org.role === "auditor" ? null : <p className="text-sm text-muted">{t("keptMine")}</p>}
        {leave.isError ? <ErrorMessage error={leave.error} /> : null}
        <div className="form-actions">
          <button type="button" className="button-danger" disabled={leave.isPending} onClick={() => leave.mutate(userId, { onSuccess: () => goTo("/app") })}>{t("leave")}</button>
          <button type="button" className="dashboard-button" onClick={close}>{t("cancel")}</button></div>
      </div>
    </SidePanel> : null}
  </>;
}
