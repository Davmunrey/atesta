"use client";

import Link from "next/link";
import { type FormEvent, useId, useState } from "react";
import { useTranslations } from "next-intl";
import { type TaskProposal, useDismissProposal, useTaskProposals } from "@/lib/api/corrective-actions";
import { orgContinuityService, orgMeasure } from "@/lib/org";
import { Badge } from "@atesta/ui/badge";
import { ErrorMessage } from "@atesta/ui/error-message";
import { SidePanel } from "@atesta/ui/overlay";
import { LoadError, Panel } from "@atesta/ui/page-frame";
import { AddAction } from "./corrective-actions";
import { useDay } from "./risks-view";

/** In view; the rest are one click away. */
const SHOWN = 5;
const MAX_TITLE = 200;
const keyOf = (p: TaskProposal) => p.control_key ?? p.continuity_test_id!;

/** What fails and nobody has taken on (linked-records spec): a person makes it a task, or says why not. */
export function TaskProposals({ orgId }: { orgId: string }) {
  const t = useTranslations("taskProposals");
  const query = useTaskProposals(orgId);
  const [chosen, setChosen] = useState<{ proposal: TaskProposal; dismiss: boolean } | null>(null);
  const titleOf = useProposedTitle();
  const close = () => setChosen(null);
  const lines = (items: TaskProposal[]) => <ul className="proposal-list">{items.map((p) => <Line key={keyOf(p)} orgId={orgId} proposal={p} choose={(dismiss) => setChosen({ proposal: p, dismiss })} />)}</ul>;
  if (query.isError) return <Panel title={t("title")}><LoadError error={query.error} onRetry={() => void query.refetch()} /></Panel>;
  const found = query.data ?? [];
  return <>
    {found.length === 0 ? null : <Panel title={t("title")} help={t("help")}>
      {lines(found.slice(0, SHOWN))}
      {found.length > SHOWN ? <details className="plan-more"><summary>{t("more", { count: found.length - SHOWN })}</summary>{lines(found.slice(SHOWN))}</details> : null}
    </Panel>}
    {chosen ? <SidePanel title={t(chosen.dismiss ? "dismiss" : "create")} onClose={close}>
      {chosen.dismiss ? <Dismiss orgId={orgId} proposal={chosen.proposal} close={close} />
        : <AddAction orgId={orgId} parent={{ task: true }} failure={chosen.proposal} label={t("create")} whatLabel={t("what")}
          title={titleOf(chosen.proposal)} detail={chosen.proposal.improvements} close={close} />}
    </SidePanel> : null}
  </>;
}

function useProposedTitle() {
  const t = useTranslations("taskProposals");
  return (p: TaskProposal) => t(`propose.${p.kind}`, { title: p.title_en ?? p.title_es }).slice(0, MAX_TITLE);
}

function Line({ orgId, proposal: p, choose }: { orgId: string; proposal: TaskProposal; choose: (dismiss: boolean) => void }) {
  const t = useTranslations("taskProposals");
  const day = useDay();
  const title = p.title_en ?? p.title_es;
  const lang = p.kind === "control" && !p.title_en ? "es" : undefined;
  const state = p.kind === "control" ? p.worsened ? "worsened" : "fails" : p.outcome === "failed" ? "test_failed" : "test_problems";
  return <li>
    <div>
      <p className="proposal-title" lang={lang}>{title}</p>
      <p className="proposal-meta">{p.worsened ? <Badge state="actionOverdue">{t("worse")}</Badge> : null}
        <span>{t(`why.${state}`, { date: day(p.since) })}</span>
        {p.again ? <span>{t("again")}</span> : null}
        {p.framework_key && p.requirement_code ? <Link className="text-link underline" href={orgMeasure(orgId, p.framework_key, p.requirement_code)}>{t("measure", { code: p.requirement_code })}</Link> : null}
        {p.service_id ? <Link className="text-link underline" href={orgContinuityService(orgId, p.service_id)}>{t("service")}</Link> : null}</p>
    </div>
    <div className="form-actions">
      <button type="button" className="dashboard-button" aria-haspopup="dialog" aria-label={`${t("create")}: ${title}`} onClick={() => choose(false)}>{t("create")}</button>
      <button type="button" className="text-link underline" aria-haspopup="dialog" aria-label={`${t("dismiss")}: ${title}`} onClick={() => choose(true)}>{t("dismiss")}</button>
    </div>
  </li>;
}

function Dismiss({ orgId, proposal, close }: { orgId: string; proposal: TaskProposal; close: () => void }) {
  const t = useTranslations("taskProposals");
  const c = useTranslations("correctiveActions");
  const id = useId();
  const title = useProposedTitle()(proposal);
  const dismiss = useDismissProposal(orgId, proposal);
  const submit = (e: FormEvent<HTMLFormElement>) => {
    e.preventDefault();
    dismiss.mutate({ title, note: String(new FormData(e.currentTarget).get("note") ?? "") }, { onSuccess: close });
  };
  return <form onSubmit={submit} className="register-form" aria-label={t("dismiss")}>
    <p>{title}</p>
    <p className="text-sm text-muted">{t(`dismissHelp.${proposal.kind}`)}</p>
    <label htmlFor={`${id}-note`}>{t("reason")}</label><textarea id={`${id}-note`} name="note" required maxLength={2000} rows={3} autoFocus />
    {dismiss.isError ? <ErrorMessage error={dismiss.error} /> : null}
    <div className="form-actions"><button type="submit" className="button-primary" disabled={dismiss.isPending}>{t("dismiss")}</button>
      <button type="button" className="dashboard-button" onClick={close}>{c("cancel")}</button></div>
  </form>;
}
