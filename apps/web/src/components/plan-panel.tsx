"use client";

import Link from "next/link";
import { type FormEvent, useId } from "react";
import { useTranslations } from "next-intl";
import type { ActionParent } from "@/lib/api/corrective-actions";
import { type Handover, type TaskDetail, useHandover, useTask } from "@/lib/api/plan";
import { type Membership, orgContinuityService, orgMeasure } from "@/lib/org";
import { canReviewControls } from "@/lib/permissions";
import { type PlanItem, type PlanLine, placeOf, titleOf } from "@/lib/plan";
import { ErrorMessage } from "@atesta/ui/error-message";
import { Fact, Facts } from "@atesta/ui/facts";
import { SidePanel } from "@atesta/ui/overlay";
import { LoadError, Loading } from "@atesta/ui/page-frame";
import { useMe } from "./auth-gate";
import { ActionItem, OwnerField } from "./corrective-actions";
import { useDates, useLineText } from "./plan-view";
import { useNextTask, useOpenFromQueue } from "./queue-place";
import { usePerson } from "./risks-view";

/** What the panel shows: a line of the plan, or a task by its id (a link from Mi trabajo). */
export type Opened = { line: PlanLine } | { task: string };

/** One line of the plan at the side: what it is, who has it, and the changes this person may make (work-plan spec). */
export function PlanPanel({ org, opened, close }: { org: Membership; opened: Opened; close: () => void }) {
  const task = "task" in opened ? opened.task : opened.line.items[0]!.action_id;
  if (task) return <TaskPanel org={org} id={task} close={close} />;
  return "line" in opened ? <LinePanel org={org} line={opened.line} close={close} /> : null;
}

function TaskPanel({ org, id, close }: { org: Membership; id: string; close: () => void }) {
  const t = useTranslations("plan");
  const q = useTranslations("queue");
  const next = useNextTask();
  const open = useOpenFromQueue();
  const me = useMe().id;
  const query = useTask(org.organization_id, id);
  const task = query.data;
  const general = !(task?.framework_key || task?.risk_id); // also what a failure proposed: whoever added it changes it
  const kind = task?.risk_id ? "risk_task" : task?.framework_key || task?.control_key || task?.service_id ? "corrective_action" : "task";
  const parent: ActionParent = task?.framework_key ? { framework: task.framework_key } : task?.risk_id ? { risk: task.risk_id } : { task: true };
  const place = task ? placeOf(org.organization_id, { ...task, kind, title_es: task.title, may: null, overdue: false }) : null;
  const decides = canReviewControls(org.role) || (general && task?.created_by === me);
  return <SidePanel title={t(`kinds.${kind}`)} onClose={close}>
    {!task ? query.isError ? <LoadError error={query.error} onRetry={() => void query.refetch()} /> : <Loading label={t("loading")} />
      // Shown as long as there is a task: a failed refresh does not take away the note somebody is writing.
      : <ul className="action-list plan-task"><ActionItem action={task} orgId={org.organization_id} parent={parent} canEdit={decides} role={org.role} userId={me}
        measureHref={(code) => orgMeasure(org.organization_id, task.framework_key!, code)} /></ul>}
    {task && task.status !== "open" && next ? <p><Link href={next.href} className="button-primary" onClick={open(next)}>{q("go")}</Link> <span className="text-sm">{next.text}</span></p> : null}
    {task?.control_key || task?.service_id ? <Origin orgId={org.organization_id} task={task} /> : null}
    {place ? <p><Link href={place} className="text-link underline">{t("openPlace", { place: task?.framework_name ?? task?.risk_title ?? "" })}</Link></p> : null}
  </SidePanel>;
}

/** The failure that proposed the task, and whether it still fails (linked-records spec). */
function Origin({ orgId, task }: { orgId: string; task: TaskDetail }) {
  const t = useTranslations("plan.origin");
  const { control_framework_key: framework, control_requirement_code: code } = task;
  return <Facts>
    {task.control_key ? <>
      <Fact label={t("control")}><span lang={task.control_title_en ? undefined : "es"}>{task.control_title_en ?? task.control_title_es}</span></Fact>
      <Fact label={t("now")}>{t(task.control_now ?? "unknown")}</Fact>
      {framework && code ? <Fact label={t("checks")}><Link href={orgMeasure(orgId, framework, code)} className="text-link underline">{t("measure", { code })}</Link></Fact> : null}</> : null}
    {task.service_id ? <Fact label={t("service")}><Link href={orgContinuityService(orgId, task.service_id)} className="text-link underline">{task.service_name}</Link></Fact> : null}
  </Facts>;
}

function LinePanel({ org, line, close }: { org: Membership; line: PlanLine; close: () => void }) {
  const t = useTranslations("plan");
  const orgId = org.organization_id;
  const nameOf = usePerson(orgId);
  const dates = useDates();
  const { title, kind } = useLineText()(line);
  const item = line.items[0]!;
  const place = placeOf(orgId, item);
  const many = line.items.length > 1;
  return <SidePanel title={many ? t("measures", { count: line.items.length, framework: item.framework_name ?? "" }) : t(`kinds.${item.kind}` as "kinds.measure")} onClose={close}>
    {many ? null : <p className="plan-title">{title}</p>}
    <Facts>
      <Fact label={t("owner")}>{nameOf(item.owner_user_id)}</Fact>
      <Fact label={t("due")}>{dates(item)}</Fact>
      {item.framework_name ? <Fact label={t("framework")}>{item.framework_name}</Fact> : null}
    </Facts>
    {many ? <ul className="plan-measures" aria-label={kind}>{line.items.map((i) => {
      const { text, lang } = titleOf(i);
      return <li key={i.code}><Link href={orgMeasure(orgId, i.framework_key!, i.code!)} className="text-link underline"><span className="requirement-code">{i.code}</span> <span lang={lang}>{text}</span></Link></li>;
    })}</ul> : place ? <p><Link href={place} className="text-link underline">{t(item.kind === "measure" ? "openMeasure" : "openRecord")}</Link></p> : null}
    {item.may ? <Give orgId={orgId} items={line.items} close={close} />
      : <p className="text-sm text-muted">{t(item.owned_in ? "ownerInRecord" : item.kind !== "measure" && !item.record ? "ownerNone" : "ownerByAdmin")}</p>}
  </SidePanel>;
}

/** Who has some measures, or is in charge of a record. Whoever only has them gives them to somebody else, with their date. */
function Give({ orgId, items, close }: { orgId: string; items: PlanItem[]; close: () => void }) {
  const t = useTranslations("plan");
  const c = useTranslations("correctiveActions");
  const id = useId();
  const me = useMe().id;
  const save = useHandover(orgId);
  const item = items[0]!;
  const sets = item.may === "set";
  const label = t(sets ? "change" : "handOn");
  const submit = (e: FormEvent<HTMLFormElement>) => {
    e.preventDefault();
    const form = new FormData(e.currentTarget);
    const owner_user_id = String(form.get("owner") ?? "") || null;
    const change: Handover = item.record ? { body: { kind: item.record.kind, record_id: item.record.id, owner_user_id } }
      : { framework: item.framework_key!, body: { requirement_codes: items.map((i) => i.code!), owner_user_id, ...(sets ? { due_on: String(form.get("due") ?? "") || null } : {}) } };
    save.mutate(change, { onSuccess: close });
  };
  return <form onSubmit={submit} className="register-form" aria-label={label}>
    <h3>{label}</h3>
    <OwnerField orgId={orgId} id={id} owner={sets ? item.owner_user_id ?? "" : ""} except={sets ? undefined : me} required={!sets} />
    {sets && !item.record ? <span><label htmlFor={`${id}-due`}>{c("due")}</label><input id={`${id}-due`} name="due" type="date" defaultValue={item.due_on ?? ""} /></span> : null}
    {item.record ? <p className="text-sm text-muted">{t("recordDate")}</p> : null}
    {save.isError ? <ErrorMessage error={save.error} /> : null}
    <div className="form-actions"><button type="submit" className="button-primary" disabled={save.isPending}>{sets ? c("save") : c("do.hand_on")}</button>
      <button type="button" className="dashboard-button" onClick={close}>{c("cancel")}</button></div>
  </form>;
}
