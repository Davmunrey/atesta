"use client";

import Link from "next/link";
import { useTranslations } from "next-intl";
import { useState } from "react";
import { type ActionParent, useChangeCorrectiveAction } from "@/lib/api/corrective-actions";
import { useMembers, useMyId } from "@/lib/api/hooks";
import { useHandover, usePlan } from "@/lib/api/plan";
import { type Membership, orgMyWork, orgPlan } from "@/lib/org";
import { isLate, type PlanItem, placeOf } from "@/lib/plan";
import { Badge } from "@atesta/ui/badge";
import { ErrorMessage } from "@atesta/ui/error-message";
import { Icon } from "@atesta/ui/icons";
import { SidePanel } from "@atesta/ui/overlay";
import { LoadError, Loading, Panel } from "@atesta/ui/page-frame";
import { useDates, useLineText } from "./plan-view";
import { useDay } from "./record-facts";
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
  const mine = (plan.data?.items ?? []).filter((i) => i.owner_user_id === me);
  const questions = others.filter((o) => o.key === "audit-questions");
  // A clock in their name is already in the plan; one that nobody has is the organization's, not theirs.
  const clocks = others.filter((o) => o.group === 0 && !o.owner);
  const [next, ...rest] = mine;
  const [near, far] = [rest.slice(0, SHOWN), rest.slice(SHOWN)];
  const givers = (members.data ?? []).filter((m) => m.role === "owner" || m.role === "admin").slice(0, 2).map((m) => m.display_name ?? m.email);
  return <>
    <Panel title={t("title")} className="attention" actions={<Link href={orgMyWork(orgId)} className="text-link text-sm action-link">{t("all")}</Link>}>
      {plan.isPending || !me ? <Loading /> : plan.isError ? <LoadError error={plan.error} onRetry={() => void plan.refetch()} /> : <>
        {next ? <NextWork org={org} item={next} today={plan.data.today} />
          : <p className="text-muted">{givers.length ? t("none", { count: givers.length, first: givers[0]!, second: givers[1] ?? "" }) : t("noneYet")} <Link href={orgPlan(orgId)} className="text-link underline">{t("plan")}</Link></p>}
        {questions.length ? <AttentionItems items={questions} /> : null}
        {near.length ? <><h3 className="my-start-after">{t("after")}</h3><Lines orgId={orgId} items={near} today={plan.data.today} /></> : null}
        {far.length ? <details className="attention-more"><summary>{t("more", { count: far.length })}</summary><Lines orgId={orgId} items={far} today={plan.data.today} /></details> : null}
      </>}
    </Panel>
    {clocks.length ? <Panel title={t("clocks")} help={t("clocksHelp")} className="attention"><AttentionItems items={clocks} /></Panel> : null}
  </>;
}

/** Where it is done: its own page, or the task in the plan. */
const hrefOf = (orgId: string, i: PlanItem) => i.action_id ? orgPlan(orgId, i.action_id) : placeOf(orgId, i) ?? orgPlan(orgId);

function Lines({ orgId, items, today }: { orgId: string; items: PlanItem[]; today: string }) {
  const dates = useDates();
  const day = useDay();
  const line = useLineText();
  return <ul className="attention-list">{items.map((i) => {
    const key = `${i.kind}:${i.action_id ?? i.record?.id ?? i.owned_in?.id ?? i.framework_key}:${i.code ?? i.title_es}`;
    const { title } = line({ key, items: [i] });
    const late = isLate(i, today);
    return <li key={key} data-severity={late ? "overdue" : "pending"}>
      <Badge severity={late ? "overdue" : "pending"} className="attention-tag">{i.due_on && !i.due_at ? day(i.due_on) : dates(i)}</Badge>
      <Link href={hrefOf(orgId, i)}>{title}</Link><Icon name="chevron" size={16} /></li>;
  })}</ul>;
}

function NextWork({ org, item, today }: { org: Membership; item: PlanItem; today: string }) {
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
    <div className="form-actions"><Link href={hrefOf(org.organization_id, item)} className="button-primary">{t(`do.${item.kind === "measure" ? "measure" : "other"}`)}</Link>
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
