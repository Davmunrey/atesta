"use client";

import Link from "next/link";
import { useTranslations } from "next-intl";
import { useState } from "react";
import { type ActionParent, useChangeCorrectiveAction } from "@/lib/api/corrective-actions";
import { useMembers, useMyId } from "@/lib/api/hooks";
import { useHandover, usePlan } from "@/lib/api/plan";
import { type Membership, orgMyWork, orgPlan } from "@/lib/org";
import { fits, isLate, type PlanItem, placeOf } from "@/lib/plan";
import { Badge } from "@atesta/ui/badge";
import { ErrorMessage } from "@atesta/ui/error-message";
import { SidePanel } from "@atesta/ui/overlay";
import { LoadError, Loading, Panel } from "@atesta/ui/page-frame";
import { useDates, useLineText } from "./plan-view";
import { useDay } from "./record-facts";
import { useOpenFromQueue } from "./queue-place";
import { type Attention, AttentionItems } from "./readiness";

const SHOWN = 4; // after the first one; the rest fold

/** A contributor's first region: their next piece of work with its button, and then the rest of theirs (issue 717).
 *  `others` is what the home asks of them outside the plan: an auditor's question, a legal clock nobody has. */
export function MyStart({ org, others }: { org: Membership; others: Attention[] }) {
  const t = useTranslations("myStart");
  const orgId = org.organization_id;
  const me = useMyId();
  const plan = usePlan(orgId);
  const members = useMembers(orgId);
  const mine = useMyPlanTasks(orgId, me, plan.data);
  const questions = others.filter((o) => o.key === "audit-questions");
  // A clock in their name is already in the plan; one that nobody has is the organization's, not theirs.
  const clocks = others.filter((o) => o.group === 0 && !o.owner);
  const [next, ...rest] = mine;
  const [near, far] = [rest.slice(0, SHOWN), rest.slice(SHOWN)];
  // In the order of the queue: an auditor's question goes before what can wait more than a week.
  const asked = questions.length ? <AttentionItems items={questions} /> : null;
  const askedFirst = !next || next.group === 3;
  const givers = (members.data ?? []).filter((m) => m.role === "owner" || m.role === "admin").slice(0, 2).map((m) => m.display_name ?? m.email);
  return <>
    <Panel title={t("title")} className="attention" actions={<Link href={orgMyWork(orgId)} className="text-link text-sm action-link">{t("all")}</Link>}>
      {plan.isPending || !me ? <Loading /> : plan.isError ? <LoadError error={plan.error} onRetry={() => void plan.refetch()} /> : <>
        {askedFirst ? asked : null}
        {next ? <NextWork org={org} task={next} today={plan.data.today} />
          : <p className="text-muted">{givers.length ? t("none", { count: givers.length, first: givers[0]!, second: givers[1] ?? "" }) : t("noneYet")} <Link href={orgPlan(orgId)} className="text-link underline">{t("plan")}</Link></p>}
        {askedFirst ? null : asked}
        {near.length ? <div className="queue-rest"><h3 className="my-start-after">{t("after")}</h3><AttentionItems items={near} />
          {far.length ? <details className="attention-more"><summary>{t("more", { count: far.length })}</summary><AttentionItems items={far} /></details> : null}</div> : null}
      </>}
    </Panel>
    {clocks.length ? <Panel title={t("clocks")} help={t("clocksHelp")} className="attention"><AttentionItems items={clocks} /></Panel> : null}
  </>;
}

/** Where it is done: its own page, or the task in the plan. */
const hrefOf = (orgId: string, i: PlanItem) => i.action_id ? orgPlan(orgId, i.action_id) : placeOf(orgId, i) ?? orgPlan(orgId);

const keyOf = (i: PlanItem) => {
  const id = i.action_id ?? i.item_id ?? i.record?.id ?? i.owned_in?.id; // a title can change while its task waits
  return `${i.kind}:${id ?? i.framework_key}:${i.code ?? (id ? "" : i.title_es)}:${i.clock ? `${i.clock.en}:${i.clock.framework}` : ""}`;
};

/** A person's part of the plan as tasks: legal deadlines, what is late, this week and the rest, each in the plan's order. */
export function useMyPlanTasks(orgId: string, me: string | null, plan: { items: PlanItem[]; today: string } | undefined): (Attention & { item: PlanItem })[] {
  const dates = useDates();
  const day = useDay();
  const line = useLineText();
  if (!plan || !me) return [];
  return orderByGroup(plan.items.filter((i) => i.owner_user_id === me).map((i) => {
    const late = isLate(i, plan.today);
    const on = i.due_at ?? i.due_on;
    return { item: i, key: keyOf(i), severity: late ? "overdue" : "pending", group: i.due_at ? 0 : late ? 1 : fits(i, "week", plan.today) ? 2 : 3,
      due: on ? Date.parse(on) : Number.MAX_SAFE_INTEGER, label: i.due_on && !i.due_at ? day(i.due_on) : dates(i), text: line({ key: keyOf(i), items: [i] }).title, href: hrefOf(orgId, i) };
  }));
}
const orderByGroup = <T extends { group: number }>(items: T[]) => items.toSorted((a, b) => a.group - b.group);

function NextWork({ org, task, today }: { org: Membership; task: Attention & { item: PlanItem }; today: string }) {
  const { item } = task;
  const open = useOpenFromQueue();
  const t = useTranslations("myStart");
  const dates = useDates();
  const { title, kind } = useLineText()({ key: "next", items: [item] });
  const me = useMyId();
  const giver = (useMembers(org.organization_id).data ?? []).find((m) => m.user_id === item.given_by && m.user_id !== me && m.role !== "auditor");
  const [returning, setReturning] = useState(false);
  const late = isLate(item, today);
  return <div className="my-start-next">
    <h3>{title}</h3>
    <p className="text-sm text-muted">{kind ? <>{kind} · </> : null}{giver ? <>{t("from", { name: giver.display_name ?? giver.email })} · </> : null}
      {late ? <Badge severity="overdue">{dates(item)}</Badge> : dates(item)}</p>
    <div className="form-actions"><Link href={task.href} className="button-primary" onClick={open(task)}>{t(`do.${item.kind === "measure" ? "measure" : "other"}`)}</Link>
      {giver && item.may ? <button type="button" className="dashboard-button" aria-haspopup="dialog" onClick={() => setReturning(true)}>{t("return")}</button> : null}</div>
    {giver && returning ? <GiveBack orgId={org.organization_id} item={item} to={{ id: giver.user_id, name: giver.display_name ?? giver.email }} close={() => setReturning(false)} /> : null}
  </div>;
}

/** Back to whoever gave it, with its date. A task takes a note along; the other kinds keep none when they change hands. */
function GiveBack({ orgId, item, to, close }: { orgId: string; item: PlanItem; to: { id: string; name: string }; close: () => void }) {
  const t = useTranslations("myStart");
  const { title } = useLineText()({ key: "back", items: [item] });
  const parent: ActionParent = item.risk_id ? { risk: item.risk_id } : item.framework_key ? { framework: item.framework_key } : { task: true };
  const action = useChangeCorrectiveAction(orgId, parent, item.action_id ?? "");
  const handover = useHandover(orgId);
  const save = item.action_id ? action : handover;
  const send = (note: string) => {
    const owner_user_id = to.id;
    if (item.action_id) action.mutate({ kind: "plan", body: { owner_user_id, starts_on: item.starts_on ?? null, due_on: item.due_on, note } }, { onSuccess: close });
    else if (item.record) handover.mutate({ body: { kind: item.record.kind, record_id: item.record.id, owner_user_id } }, { onSuccess: close });
    else handover.mutate({ framework: item.framework_key!, body: { requirement_codes: [item.code!], owner_user_id } }, { onSuccess: close });
  };
  return <SidePanel title={t("returnTo", { name: to.name })} onClose={close}>
    <form className="register-form" onSubmit={(e) => { e.preventDefault(); send(String(new FormData(e.currentTarget).get("note") ?? "").trim()); }}>
      <p>{title}</p>
      {item.action_id ? <label>{t("note")}<textarea name="note" rows={3} maxLength={2000} /></label> : null}
      <p className="text-sm text-muted">{t("returnHelp", { name: to.name })}</p>
      {save.isError ? <ErrorMessage error={save.error} /> : null}
      <div className="form-actions"><button type="submit" className="button-primary" disabled={save.isPending}>{t("return")}</button>
        <button type="button" className="dashboard-button" onClick={close}>{t("cancel")}</button></div>
    </form>
  </SidePanel>;
}
