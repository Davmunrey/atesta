"use client";

import { useTranslations } from "next-intl";
import { type FormEvent, useEffect, useId, useRef, useState } from "react";
import { useMembers } from "@/lib/api/hooks";
import { type RegisterItem, useRecordAssignments } from "@/lib/api/register-hooks";
import { ErrorMessage } from "@atesta/ui/error-message";

type Group = { prefix: string; title: string; codes: string[] };

const finished = (i: RegisterItem) => i.assessment?.applicability === "not_applicable" || i.assessment?.implementation === "implemented";

/**
 * One owner and one due date for many measures (guided-work spec): the ones shown, or one of
 * their groups. Finished measures never change; the ones with an owner only when asked.
 */
export function BulkAssign({ orgId, frameworkKey, groups, items, startOpen = false }: {
  orgId: string; frameworkKey: string; groups: Group[]; items: Map<string, RegisterItem>; startOpen?: boolean;
}) {
  const t = useTranslations("register.bulk");
  const r = useTranslations("register");
  const members = useMembers(orgId);
  const save = useRecordAssignments(orgId, frameworkKey);
  const [open, setOpen] = useState(startOpen);
  const [group, setGroup] = useState("");
  const [owner, setOwner] = useState("");
  const [due, setDue] = useState("");
  const [replace, setReplace] = useState(false);
  const [assigned, setAssigned] = useState<number | null>(null);
  const ids = { group: useId(), owner: useId(), due: useId(), replace: useId(), heading: useId() };
  const form = useRef<HTMLFormElement>(null);
  const button = useRef<HTMLButtonElement>(null);
  const returning = useRef(false); // closed by the person: focus goes back to the button once it is drawn
  useEffect(() => {
    if (!open) {
      if (returning.current) button.current?.focus();
      returning.current = false;
      return;
    }
    form.current?.scrollIntoView({ block: "start" });
    form.current?.querySelector("select")?.focus({ preventScroll: true });
  }, [open]);
  const close = (count: number | null) => { returning.current = true; setOpen(false); setAssigned(count); };
  const targets = groups.filter((g) => !group || g.prefix === group).flatMap((g) => g.codes)
    .filter((code) => { const item = items.get(code); return item && !finished(item); });
  const owned = targets.filter((code) => items.get(code)!.assignment?.owner_user_id).length;
  const codes = replace ? targets : targets.filter((code) => !items.get(code)!.assignment?.owner_user_id);
  if (!open) return <div className="bulk-assign">
    <button ref={button} type="button" className="dashboard-button" onClick={() => { setAssigned(null); setOpen(true); }}>{t("open")}</button>
    <span role="status">{assigned === null ? null : t("done", { count: assigned })}</span>
  </div>;
  const submit = (e: FormEvent) => {
    e.preventDefault();
    if (codes.length === 0) return;
    save.mutate({ requirement_codes: codes, owner_user_id: owner, due_on: due || null }, { onSuccess: (result) => close(result.assigned) });
  };
  return <form ref={form} onSubmit={submit} className="register-form bulk-assign-form" aria-labelledby={ids.heading}>
    <h3 id={ids.heading}>{t("title")}</h3>
    <div className="form-row">
      <span><label htmlFor={ids.group}>{t("which")}</label>
        <select id={ids.group} value={group} onChange={(e) => setGroup(e.target.value)}>
          <option value="">{t("shown")}</option>
          {groups.map((g) => <option key={g.prefix} value={g.prefix}>{g.title}</option>)}
        </select></span>
      <span><label htmlFor={ids.owner}>{r("owner")}</label>
        <select id={ids.owner} required value={owner} onChange={(e) => setOwner(e.target.value)}>
          <option value="" disabled>{t("choose")}</option>
          {(members.data ?? []).filter((m) => m.role !== "auditor").map((m) => <option key={m.user_id} value={m.user_id}>{m.display_name ?? m.email}</option>)}
        </select></span>
      <span><label htmlFor={ids.due}>{t("due")}</label><input id={ids.due} type="date" value={due} onChange={(e) => setDue(e.target.value)} /></span>
    </div>
    {owned > 0 ? <label className="checkbox" htmlFor={ids.replace}><input id={ids.replace} type="checkbox" checked={replace} onChange={(e) => setReplace(e.target.checked)} />{t("replace", { count: owned })}</label> : null}
    <p className="text-sm text-muted" role="status">{t("effect", { count: codes.length })}</p>
    {save.isError ? <ErrorMessage error={save.error} /> : null}
    <div className="form-actions"><button type="submit" className="button-primary" disabled={save.isPending || codes.length === 0}>{t("save", { count: codes.length })}</button>
      <button type="button" className="dashboard-button" onClick={() => close(null)}>{r("cancel")}</button></div>
  </form>;
}
