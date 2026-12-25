"use client";

import Link from "next/link";
import { useQueryClient } from "@tanstack/react-query";
import { usePathname } from "next/navigation";
import { useNow, useTranslations } from "next-intl";
import { type ReactNode, useEffect } from "react";
import { useAuditQuestions } from "@/lib/api/audit-questions";
import { useMyCorrectiveActions } from "@/lib/api/corrective-actions";
import { useMembers, useMyId } from "@/lib/api/hooks";
import { usePlan } from "@/lib/api/plan";
import { useMyWork, useReadiness } from "@/lib/api/register-hooks";
import { useRoutinesDue } from "@/lib/api/routines";
import { FOR_QUEUE, useWaitOver } from "@/lib/late-answers";
import { type Membership, orgFramework, orgHome } from "@/lib/org";
import { canReviewControls, isContributor } from "@/lib/permissions";
import { stands, WHENS, whenOf } from "@/lib/queue";
import { isoToday } from "@/lib/today";
import { MINUTE } from "@atesta/ui/deadline";
import { Icon } from "@atesta/ui/icons";
import { useMyPlanTasks } from "./my-start";
import { type Attention, AttentionTag, nextStep, started, useAttention } from "./readiness";
import { useOpenFromQueue } from "./queue-place";

/** Nobody: what a page without a queue passes, so that nothing is asked for. */
const NOBODY: Membership = { organization_id: "", organization_name: "", role: "auditor", access_expires_on: null, closure_erase_after: null };

export type Queue = { items: Attention[]; settled: boolean; failed: boolean; retry: () => void };

/**
 * What waits for this person, in order: for an owner or an admin what their home lists, for a member
 * their part of the plan, and then what the home asks of everybody (queue spec). `null`: no queue.
 */
export function useQueue(org: Membership | null): Queue {
  const t = useTranslations("cockpit.step");
  const client = useQueryClient();
  const who = org && isContributor(org.role) ? org : NOBODY;
  const id = who.organization_id;
  const [asks, admin] = [who !== NOBODY, who !== NOBODY && canReviewControls(who.role)];
  const member = asks && !admin;
  const readiness = useReadiness(id, { ...FOR_QUEUE, enabled: admin });
  const followed = (readiness.data ?? []).filter((r) => r.followed !== false);
  const attention = useAttention(who, followed, { ...FOR_QUEUE, enabled: asks });
  const plan = usePlan(id, { ...FOR_QUEUE, enabled: member });
  const mine = useMyPlanTasks(id, useMyId(), plan.data);
  // The same requests as above, to know whether they have answered.
  const answers = [
    useRoutinesDue(id, { ...FOR_QUEUE, enabled: asks }), useAuditQuestions(id, asks, FOR_QUEUE),
    ...[useMembers(id, admin, FOR_QUEUE), useMyWork(id, asks, FOR_QUEUE), useMyCorrectiveActions(id, asks, FOR_QUEUE)].filter(() => admin),
    ...(admin ? [readiness] : []), ...(member ? [plan] : []),
  ];
  const waitOver = useWaitOver(id);
  const pathname = usePathname();
  useEffect(() => { // whatever is saved, on any page, may have taken a task off the queue
    if (!asks) return;
    return client.getMutationCache().subscribe((event) => {
      if (event.type === "updated" && event.action.type === "success") void client.invalidateQueries({ predicate: (q) => q.observers.some((o) => o.options.meta?.queue) }); // an answer on its way may be from before the save
    });
  }, [asks, client]);
  useEffect(() => { // the shell never leaves the screen: what others did is asked for on the way to another page
    if (asks) void client.refetchQueries({ stale: true, predicate: (q) => q.observers.some((o) => o.options.meta?.queue) }, { cancelRefetch: false });
  }, [asks, client, pathname]);

  const others = attention.filter((i) => i.key === "audit-questions" || (i.group === 0 && !i.owner));
  const list = member ? inOrder([...mine, ...others]) : attention;
  // The next step of the framework under way closes the list, unless the list has it already.
  const step = admin ? (followed.some(started) ? followed.filter(started) : followed).find((r) => nextStep(r).kind !== "export") : undefined;
  const stepKey = step ? `${nextStep(step).kind}:${step.key}` : "";
  return {
    items: step && !list.some((i) => i.key === stepKey) ? [...list, { key: stepKey, severity: "pending", group: 3, due: Number.MAX_SAFE_INTEGER, area: "frameworks", href: orgFramework(id, step.key),
      text: t(nextStep(step).kind, { count: nextStep(step).count, framework: step.name }) } satisfies Attention] : list,
    settled: !asks || waitOver || answers.every((a) => a.isFetched),
    failed: answers.some((a) => a.isError),
    retry: () => { for (const a of answers) if (a.isError) void a.refetch(); },
  };
}

/** By when, and nothing else: inside each, the order they came in. */
function inOrder(items: Attention[]): Attention[] {
  const today = isoToday();
  return WHENS.flatMap((when) => items.filter((i) => whenOf(i, today) === when));
}

/** The queue in the menu: three groups, each task a link to the page where it is done. */
export function QueueList({ queue, current, onNavigate }: { queue: Queue; current: string | null; onNavigate?: () => void }) {
  const t = useTranslations("queue");
  const today = isoToday(useNow({ updateInterval: MINUTE }));
  const open = useOpenFromQueue();
  const groups = WHENS.map((when) => ({ when, items: queue.items.filter((i) => whenOf(i, today) === when) })).filter((g) => g.items.length > 0);
  const list = (items: Attention[]) => <ul>{items.map((i) => <li key={i.key} data-severity={i.severity}>
    <Link href={i.href} aria-current={stands(i, current) ? "page" : undefined} onClick={(e) => { open(i)(e); onNavigate?.(); }}>
      <span className="queue-text">{i.text}</span><AttentionTag item={i} />
    </Link></li>)}</ul>;
  return <div className="queue">
    {queue.failed ? <p className="queue-note" role="status">{t("failed")} <button type="button" className="text-link underline" onClick={queue.retry}>{t("retry")}</button></p>
      : queue.items.length === 0 ? <p className="queue-note">{t("empty")}</p> : null}
    {groups.map(({ when, items }) => {
      const label = t(`when.${when}`, { count: items.length });
      // Folded only behind something nearer, and never around the task that is open.
      return when === "later" && groups.length > 1 ? <details key={when} className="sidenav-group" open={items.some((i) => stands(i, current))}>
        <summary className="sidenav-label"><Icon name="chevron" size={16} />{label}</summary>{list(items)}
      </details> : <div key={when} className="sidenav-group"><p className="sidenav-label">{label}</p>{list(items)}</div>;
    })}
  </div>;
}

/** At the foot of a page opened from the queue: whether its task is still waiting, and the one after it.
 *  Its button leads only once the task is done: until then the page's own does. */
export function NextInQueue({ org, done, next }: { org: Membership; done: boolean; next: Attention | null }) {
  const t = useTranslations("queue");
  const open = useOpenFromQueue();
  if (!done && !next) return null;
  const says: ReactNode = next ? next.text : t("nothingLeft");
  return <aside className="next-bar" aria-label={t("bar")}>
    <p role="status">{done ? <span className="next-bar-done">{t("left")}</span> : null}<span className="next-bar-text">{next ? <span className="text-muted">{t("next")} </span> : null}{says}</span></p>
    {next ? <Link href={next.href} className={done ? "button-primary" : "dashboard-button"} onClick={open(next)}>{t("go")}<Icon name="chevron" size={16} /></Link>
      : <Link href={orgHome(org.organization_id)} className="dashboard-button">{t("home")}</Link>}
  </aside>;
}
