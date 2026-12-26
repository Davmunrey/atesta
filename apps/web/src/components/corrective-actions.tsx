"use client";

import { useFormatter, useTranslations } from "next-intl";
import type { UseMutationResult } from "@tanstack/react-query";
import { type FormEvent, type ReactNode, useId, useState } from "react";
import { type ActionChange, type ActionParent, type CorrectiveAction, type TaskProposal, useChangeCorrectiveAction, useCorrectiveActions, useCreateCorrectiveAction } from "@/lib/api/corrective-actions";
import { useMembers } from "@/lib/api/hooks";
import { type Role, canAssess, isContributor } from "@/lib/permissions";
import { Badge } from "@atesta/ui/badge";
import { ErrorMessage } from "@atesta/ui/error-message";
import { LoadError, Loading } from "@atesta/ui/page-frame";
import { isoToday } from "@/lib/today";

type Who = { orgId: string; canEdit: boolean; role: Role; userId: string };
type Ctx = Who & { parent: ActionParent };
type Field = { id: string; owner: string; start?: string; due: string };
type Editing = "plan" | "hand_on" | "close" | "reopen" | null;

/** A task with its history: a corrective action of a framework, or what is pending from a supplier. */
export type Tracked = Pick<CorrectiveAction, "id" | "title" | "detail" | "status" | "owner_user_id" | "due_on" | "history"> & { starts_on?: string | null };

const text = (form: HTMLFormElement, name: string) => String(new FormData(form).get(name) ?? "");

/** What the reviewer asked to be corrected, as tasks with an owner and a date (requirement-register spec). */
export function CorrectiveActions({ codes, frameworkKey, ...who }: Who & { frameworkKey: string; codes: string[] }) {
  const t = useTranslations("correctiveActions");
  const query = useCorrectiveActions(who.orgId, frameworkKey);
  return <div className="corrective-actions">
    <p className="text-sm text-muted">{t("help")}</p>
    {query.isPending ? <Loading label={t("loading")} />
      : query.isError ? <LoadError error={query.error} onRetry={() => void query.refetch()} />
      : <ActionList actions={query.data} empty={t("empty")} addLabel={t("add")} whatLabel={t("what")} codes={codes} parent={{ framework: frameworkKey }} {...who} />}
  </div>;
}

/** The actions of a framework or of a risk, with what this person may do to each. */
export function ActionList({ actions, empty, addLabel, whatLabel, codes = [], ...ctx }: Ctx & { actions: CorrectiveAction[]; empty: string; addLabel: string; whatLabel: string; codes?: string[] }) {
  const [adding, setAdding] = useState(false);
  return <>
    {actions.length === 0 ? <p className="text-sm">{empty}</p>
      : <ul className="action-list">{actions.map((action) => <ActionItem key={action.id} action={action} {...ctx} />)}</ul>}
    {!ctx.canEdit ? null : adding ? <AddAction label={addLabel} whatLabel={whatLabel} codes={codes} close={() => setAdding(false)} {...ctx} />
      : <button type="button" className="dashboard-button" onClick={() => setAdding(true)}>{addLabel}</button>}
  </>;
}

/** Who has it. `except` leaves a person out: whoever hands it on does not keep it. */
export function OwnerField({ orgId, id, owner, except, required = false }: { orgId: string; id: string; owner: string; except?: string; required?: boolean }) {
  const t = useTranslations("correctiveActions");
  const members = useMembers(orgId);
  const listed = members.data ?? [];
  return <span><label htmlFor={`${id}-owner`}>{t("owner")}</label>
      <select key={members.isSuccess ? "loaded" : "loading"} id={`${id}-owner`} name="owner" defaultValue={owner} required={required}>
        <option value="" disabled={required}>{t(required ? "choose" : "noOwner")}</option>
        {owner && !listed.some((m) => m.user_id === owner) ? <option value={owner}>{members.isSuccess ? t("formerMember") : t("assigned")}</option> : null}
        {listed.filter((m) => (isContributor(m.role) || m.user_id === owner) && m.user_id !== except).map((m) => <option key={m.user_id} value={m.user_id}>{m.display_name ?? m.email}</option>)}
      </select></span>;
}

/** Who, from when and by when: the same fields to add an action and to change it. Without `start`, it has none. */
export function PlanFields({ orgId, owner, start, due, id, required = false }: Field & { orgId: string; required?: boolean }) {
  const t = useTranslations("correctiveActions");
  return <>
    <OwnerField orgId={orgId} id={id} owner={owner} required={required} />
    <div className="form-row form-dates">
      {start === undefined ? null : <span><label htmlFor={`${id}-start`}>{t("start")}</label><input id={`${id}-start`} name="start" type="date" defaultValue={start} /></span>}
      <span><label htmlFor={`${id}-due`}>{t("due")}</label><input id={`${id}-due`} name="due" type="date" defaultValue={due} required={required} /></span>
    </div>
  </>;
}

export const planOf = (form: HTMLFormElement) => ({ owner_user_id: text(form, "owner") || null, ...(form.elements.namedItem("start") ? { starts_on: text(form, "start") || null } : {}), due_on: text(form, "due") || null });

/** The form of a new action or task, wherever it opens. */
export function AddAction({ orgId, parent, label, whatLabel, codes = [], failure, title = "", detail = "", close }: {
  orgId: string; parent: ActionParent; label: string; whatLabel: string; codes?: string[]; close: () => void;
  failure?: TaskProposal; title?: string; detail?: string; // what a failure proposes, for the person to change
}) {
  const t = useTranslations("correctiveActions");
  const id = useId();
  const create = useCreateCorrectiveAction(orgId, parent, failure);
  const submit = (e: FormEvent<HTMLFormElement>) => {
    e.preventDefault();
    const form = e.currentTarget;
    create.mutate({ title: text(form, "title"), detail: text(form, "detail"), requirement_code: text(form, "code") || null, ...planOf(form) }, { onSuccess: close });
  };
  return <form onSubmit={submit} className="register-form" aria-label={label}>
    <label htmlFor={`${id}-title`}>{whatLabel}</label><input id={`${id}-title`} name="title" required maxLength={200} defaultValue={title} autoFocus />
    <label htmlFor={`${id}-detail`}>{t("detail")}</label><textarea id={`${id}-detail`} name="detail" maxLength={2000} rows={3} defaultValue={detail} />
    {codes.length > 0 ? <><label htmlFor={`${id}-code`}>{t("measure")}</label>
      <select id={`${id}-code`} name="code" defaultValue=""><option value="">{t("noMeasure")}</option>{codes.map((c) => <option key={c}>{c}</option>)}</select></> : null}
    <PlanFields orgId={orgId} id={id} owner="" start="" due="" />
    {create.isError ? <ErrorMessage error={create.error} /> : null}
    <div className="form-actions"><button type="submit" className="button-primary" disabled={create.isPending}>{t("save")}</button>
      <button type="button" className="dashboard-button" onClick={close}>{t("cancel")}</button></div>
  </form>;
}

/** One action: who has it, its dates, its history and what this person may do to it. */
export function ActionItem({ action, orgId, parent, canEdit, role, userId, measureHref = (code) => `#req-${encodeURIComponent(code)}` }: Ctx & {
  action: CorrectiveAction; measureHref?: (code: string) => string; // by default, the measure is on this page
}) {
  const t = useTranslations("correctiveActions");
  const change = useChangeCorrectiveAction(orgId, parent, action.id);
  return <TrackedItem item={action} change={change} orgId={orgId} canEdit={canEdit} role={role} userId={userId} planned
    origin={action.requirement_code ? <>{t("measure")}: <a className="text-link underline" href={measureHref(action.requirement_code)}>{action.requirement_code}</a></> : null} />;
}

type Change = UseMutationResult<unknown, Error, ActionChange>;

/** One task: its state, owner and date, what can be done with it, and every change it had. */
export function TrackedItem({ item: action, change, origin, orgId, canEdit, role, userId, planned = false }: {
  item: Tracked; change: Change; origin: ReactNode; orgId: string; canEdit: boolean; role: Role; userId: string;
  planned?: boolean; // it also has a start, and whoever has it may hand it on (work-plan spec)
}) {
  const t = useTranslations("correctiveActions");
  const format = useFormatter();
  const members = useMembers(orgId);
  const [editing, setEditing] = useState<Editing>(null);
  const day = (value: string) => format.dateTime(new Date(`${value}T00:00:00Z`), { dateStyle: "medium", timeZone: "UTC" });
  const person = (id: string | null) => {
    if (!id) return t("noOwner");
    const found = members.data?.find((m) => m.user_id === id);
    return found ? found.display_name ?? found.email : members.isSuccess ? t("formerMember") : t("assigned"); // auditors see no names
  };
  const open = action.status === "open";
  // Its state has changed and the rest of the page is still being read again: the form goes at once, or what the
  // panel offers next would move up from under the person about to press it. Only hidden: somebody else may have
  // made the change and this one be refused, and then the note is still there.
  const changed = change.isPending && (editing === "reopen" ? open : editing !== null && !open);
  const overdue = open && action.due_on !== null && action.due_on < isoToday();
  const button = (kind: Exclude<Editing, null>) => <button type="button" className="dashboard-button" aria-label={`${t(`do.${kind}`)}: ${action.title}`}
    onClick={() => { change.reset(); setEditing(kind); }}>{t(`do.${kind}`)}</button>;
  return <li>
    <p className="action-title"><span>{action.title}</span>
      <Badge state={overdue ? "actionOverdue" : open ? "actionOpen" : action.status === "done" ? "actionDone" : "actionDropped"}>{t(`status.${overdue ? "overdue" : action.status}`)}</Badge></p>
    <p className="text-sm text-muted">{t("owner")}: {person(action.owner_user_id)}
      {action.starts_on ? <> · {t("start")}: {day(action.starts_on)}</> : null}
      {action.due_on ? <> · {t("due")}: {day(action.due_on)}</> : null}
      {origin ? <> · {origin}</> : null}</p>
    {action.detail ? <p className="action-text text-sm">{action.detail}</p> : null}
    {action.history[0]?.note ? <p className="action-text text-sm">{action.history[0].note}</p> : null}
    {editing ? <div hidden={changed}><ChangeAction key={editing} kind={editing} action={action} change={change} orgId={orgId} userId={userId} planned={planned} canDrop={canEdit} close={() => setEditing(null)} /></div> : null}
    {editing && !changed ? null : <div className="form-actions">
      {open && (canEdit || canAssess(role, action.owner_user_id, userId)) ? button("close") : null}
      {open && canEdit ? button("plan") : null}
      {open && planned && !canEdit && isContributor(role) && action.owner_user_id === userId ? button("hand_on") : null}
      {!open && canEdit ? button("reopen") : null}
    </div>}
    {action.history.length > 1 ? <details className="action-history"><summary>{t("history", { count: action.history.length })}</summary>
      <ol className="update-list">{action.history.map((h) => <li key={`${h.recorded_at}:${h.status}`}>
        <span className="text-sm text-muted tabular-nums">{format.dateTime(new Date(h.recorded_at), { dateStyle: "medium", timeStyle: "short" })}</span>
        <span className="text-sm">{t("change", { status: t(`status.${h.status}`), owner: person(h.owner_user_id), due: h.due_on ? day(h.due_on) : t("noDue"), by: person(h.recorded_by) })}{h.starts_on ? ` · ${t("start")}: ${day(h.starts_on)}` : null}
          {h.note ? <span className="action-text block">{h.note}</span> : null}</span>
      </li>)}</ol></details> : null}
  </li>;
}

function ChangeAction({ kind, action, change, orgId, userId, planned, canDrop, close }: {
  kind: Exclude<Editing, null>; action: Tracked; change: Change; orgId: string; userId: string; planned: boolean; canDrop: boolean; close: () => void;
}) {
  const t = useTranslations("correctiveActions");
  const id = useId();
  const explained = kind === "close" || kind === "reopen"; // these two say why, always
  const submit = (e: FormEvent<HTMLFormElement>) => {
    e.preventDefault();
    const form = e.currentTarget;
    const input: ActionChange = kind === "plan" ? { kind, body: { ...planOf(form), note: text(form, "note") } }
      // Whoever has it gives it to somebody else, with its dates as they are.
      : kind === "hand_on" ? { kind: "plan", body: { owner_user_id: text(form, "owner"), note: text(form, "note") } }
      : kind === "close" ? { kind, body: { outcome: text(form, "outcome") === "dropped" ? "dropped" : "done", note: text(form, "note") } }
      : { kind, body: { note: text(form, "note") } };
    change.mutate(input, { onSuccess: close });
  };
  return <form onSubmit={submit} className="register-form" aria-label={`${t(`do.${kind}`)}: ${action.title}`}>
    {kind === "plan" ? <PlanFields orgId={orgId} id={id} owner={action.owner_user_id ?? ""} start={planned ? action.starts_on ?? "" : undefined} due={action.due_on ?? ""} /> : null}
    {kind === "hand_on" ? <OwnerField orgId={orgId} id={id} owner="" except={userId} required /> : null}
    {kind === "close" && canDrop ? <fieldset><legend>{t("outcome")}</legend>
      <label className="radio"><input type="radio" name="outcome" value="done" defaultChecked />{t("status.done")}</label>
      <label className="radio"><input type="radio" name="outcome" value="dropped" />{t("status.dropped")}</label></fieldset> : null}
    {explained || planned ? <><label htmlFor={`${id}-note`}>{t(kind === "close" ? "closeNote" : kind === "reopen" ? "reopenNote" : "planNote")}</label>
    <textarea id={`${id}-note`} name="note" required={explained} maxLength={2000} rows={3} autoFocus={explained} /></> : null}
    {change.isError ? <ErrorMessage error={change.error} /> : null}
    <div className="form-actions"><button type="submit" className="button-primary" disabled={change.isPending}>{t(kind === "plan" ? "save" : `do.${kind}`)}</button>
      <button type="button" className="dashboard-button" onClick={close}>{t("cancel")}</button></div>
  </form>;
}
