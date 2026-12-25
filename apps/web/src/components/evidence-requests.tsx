"use client";

import Link from "next/link";
import { useFormatter, useTranslations } from "next-intl";
import { type FormEvent, type ReactNode, useEffect, useId, useRef, useState } from "react";
import { type CreatedEvidenceRequest, type EvidenceRequest, MAX_REQUEST_DAYS, useAskEvidence, useDecideEvidence, useEvidenceRequests, useReplaceEvidenceLink } from "@/lib/api/evidence-requests";
import { type Membership, orgEvidenceRequests, orgFrameworks, orgHome } from "@/lib/org";
import { isContributor } from "@/lib/permissions";
import { addDays, isoToday } from "@/lib/today";
import { ApiError } from "@atesta/ui/api-error";
import { Badge } from "@atesta/ui/badge";
import { ErrorMessage } from "@atesta/ui/error-message";
import { SidePanel } from "@atesta/ui/overlay";
import { Empty, LoadError, Loading, PageHeader, Panel } from "@atesta/ui/page-frame";
import { CreatePanel, type CreateState, shownOnce, useCreatePanel } from "./create-panel";
import { LinkOnce } from "./link-once";
import { OutsideLink } from "./outside-link";

function useDay() {
  const format = useFormatter();
  return (value: string) => value.length === 10 ? format.dateTime(new Date(`${value}T00:00:00Z`), { dateStyle: "medium", timeZone: "UTC" })
    : format.dateTime(new Date(value), { dateStyle: "medium" });
}

function AnswerDate({ id }: { id: string }) {
  const t = useTranslations("evidenceRequests");
  const today = isoToday();
  return <span><label htmlFor={id}>{t("answerBy")}</label>
    <input id={id} name="expires_on" type="date" required min={today} max={addDays(today, MAX_REQUEST_DAYS)} defaultValue={addDays(today, 14)} /></span>;
}

function RequestLink({ created }: { created: CreatedEvidenceRequest }) {
  const t = useTranslations("evidenceRequests");
  const day = useDay();
  return <LinkOnce key={created.link} link={created.link} title={t("linkTitle")} help={t("linkHelp", { date: day(created.expires_on) })} label={t("linkLabel")} copy={t("copy")} copied={t("copied")} />;
}

/** What is needed and until when; then the link, once, in the form's place. */
export function AskEvidence({ orgId, controlKey, panel }: { orgId: string; controlKey: string; panel: CreateState }) {
  const t = useTranslations("evidenceRequests");
  const id = useId();
  const ask = useAskEvidence(orgId, controlKey);
  function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const data = new FormData(e.currentTarget);
    ask.mutate({ title: String(data.get("title") ?? ""), detail: String(data.get("detail") ?? ""), expires_on: String(data.get("expires_on") ?? "") }, { onSettled: panel.show });
  }
  return <CreatePanel {...shownOnce(panel, ask)} title={t("ask")} description={ask.data ? undefined : t("askHelp")}>
    {ask.data ? <RequestLink created={ask.data} /> : <form onSubmit={submit} className="routine-form">
      <span className="routine-form-wide"><label htmlFor={`${id}-title`}>{t("what")}</label><input id={`${id}-title`} name="title" required maxLength={200} /></span>
      <span className="routine-form-wide"><label htmlFor={`${id}-detail`}>{t("detail")}</label><textarea id={`${id}-detail`} name="detail" rows={4} maxLength={2000} /></span>
      <AnswerDate id={`${id}-by`} />
      <div className="form-actions"><button type="submit" className="button-primary" disabled={ask.isPending}>{t("createLink")}</button></div>
      {ask.isError ? <ErrorMessage error={ask.error} /> : null}
    </form>}
  </CreatePanel>;
}

function NewLink({ orgId, request, panel }: { orgId: string; request: EvidenceRequest; panel: CreateState }) {
  const t = useTranslations("evidenceRequests");
  const id = useId();
  const replace = useReplaceEvidenceLink(orgId, request.id);
  function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    replace.mutate({ expires_on: String(new FormData(e.currentTarget).get("expires_on") ?? "") }, { onSettled: panel.show });
  }
  return <CreatePanel {...shownOnce(panel, replace)} title={t("newLink")} description={replace.data ? undefined : t("newLinkHelp")}>
    {replace.data ? <RequestLink created={replace.data} /> : <form onSubmit={submit} className="routine-form">
      <AnswerDate id={`${id}-by`} />
      <div className="form-actions"><button type="submit" className="button-primary" disabled={replace.isPending}>{t("createLink")}</button></div>
      {replace.isError ? <ErrorMessage error={replace.error} /> : null}
    </form>}
  </CreatePanel>;
}

/** What somebody without an account wrote is untrusted: shown as text, and its link with the domain in view. */
function Answer({ answer }: { answer: NonNullable<EvidenceRequest["answer"]> }) {
  const t = useTranslations("evidenceRequests");
  const day = useDay();
  return <div className="request-answer">
    <p className="text-sm text-muted">{t("answeredBy", { name: answer.full_name, email: answer.email, date: day(answer.answered_at) })}</p>
    <p className="action-text">{answer.statement}</p>
    {answer.reference_url ? <p className="text-sm wrap-anywhere"><OutsideLink url={answer.reference_url} label={(domain) => t("document", { domain })} /> <span className="text-muted">{t("documentUnchecked")}</span></p> : null}
  </div>;
}

function Request({ orgId, request: r, where, onDecided }: { orgId: string; request: EvidenceRequest; where: boolean; onDecided: (decision: "accept" | "discard" | "cancel") => void }) {
  const t = useTranslations("evidenceRequests");
  const day = useDay();
  const decide = useDecideEvidence(orgId, r);
  const link = useCreatePanel();
  // What was asked to confirm stays as it was: an answer that arrives meanwhile must not turn "cancel" into "discard".
  const [confirming, setConfirming] = useState<"cancel" | "discard" | null>(null);
  const late = !r.answer && r.expires_on < isoToday();
  const which = <>{" "}<span className="sr-only">{r.title}</span></>;
  // The refreshed list takes this row away, often before a callback given to mutate() would run; the promise still settles.
  const send = (decision: "accept" | "discard" | "cancel") => decide.mutateAsync(decision).then(() => onDecided(decision), () => undefined);
  return <li>
    <div className="request-head"><p className="row-name wrap-anywhere">{r.title}</p>
      <Badge state={r.answer ? "assessmentAnswered" : late ? "assessmentLate" : "assessmentWaiting"}>{t(r.answer ? "toDecide" : late ? "late" : "waiting", { date: day(r.expires_on) })}</Badge></div>
    {where ? <p className="text-sm text-muted">{t("forControl", { control: r.control_title_en })}</p> : null}
    {r.answer ? <Answer answer={r.answer} /> : null}
    <div className="evidence-actions">
      {r.answer ? <button type="button" className="dashboard-button" disabled={decide.isPending} onClick={() => void send("accept")}>{t("accept")}{which}</button>
        : <button type="button" className="dashboard-button" onClick={link.show}>{t("newLink")}{which}</button>}
      <button type="button" className="dashboard-button" disabled={decide.isPending} onClick={() => setConfirming(r.answer ? "discard" : "cancel")}>{t(r.answer ? "discard" : "cancel")}{which}</button>
    </div>
    {decide.isError && !confirming ? <ErrorMessage error={decide.error} /> : null}
    <NewLink orgId={orgId} request={r} panel={link} />
    {confirming ? <SidePanel title={t(confirming)} description={t(`${confirming}Help`)} onClose={() => setConfirming(null)}>
      <div className="form-actions"><button type="button" className="button-danger" disabled={decide.isPending} onClick={() => void send(confirming)}>{t(`${confirming}Confirm`)}</button>
        <button type="button" className="dashboard-button" onClick={() => setConfirming(null)}>{t("keep")}</button></div>
      {decide.isError ? <ErrorMessage error={decide.error} /> : null}
    </SidePanel> : null}
  </li>;
}

/** The rows, and above them what was last decided: it takes the focus, since the row that had it is gone. */
function Requests({ orgId, items, where = false, empty }: { orgId: string; items: EvidenceRequest[]; where?: boolean; empty: ReactNode }) {
  const t = useTranslations("evidenceRequests");
  const [decided, setDecided] = useState<{ decision: "accept" | "discard" | "cancel"; title: string } | null>(null);
  const said = useRef<HTMLParagraphElement>(null);
  useEffect(() => { if (decided) said.current?.focus(); }, [decided]);
  return <>
    {decided ? <p ref={said} tabIndex={-1} role="status" className="text-sm">{t(`decided.${decided.decision}`, { title: decided.title })}</p> : null}
    {items.length === 0 ? empty : <ul className="request-list">{items.map((r) => <Request key={r.id} orgId={orgId} request={r} where={where} onDecided={(decision) => setDecided({ decision, title: r.title })} />)}</ul>}
  </>;
}

/** What was asked for one control, beside its evidence. Nothing shows until somebody has asked. */
export function ControlRequests({ orgId, controlKey, active }: { orgId: string; controlKey: string; active: boolean }) {
  const t = useTranslations("evidenceRequests");
  const id = useId();
  const list = useEvidenceRequests(orgId, controlKey, active);
  const [seen, setSeen] = useState(false); // the last one decided leaves its message in place
  if (list.data?.length && !seen) setSeen(true);
  if (list.isError) return <LoadError error={list.error} onRetry={() => void list.refetch()} />;
  if (!list.data || !seen) return null;
  return <section className="control-requests" aria-labelledby={id}>
    <h4 id={id}>{t("title")}</h4>
    <Requests orgId={orgId} items={list.data} empty={null} />
    <p className="text-sm"><Link href={orgEvidenceRequests(orgId)} className="text-link underline">{t("seeAll")}</Link></p>
  </section>;
}

/** Everything asked for by link that is still open (evidence-requests spec). */
export function EvidenceRequestsView({ org }: { org: Membership }) {
  const t = useTranslations("evidenceRequests");
  const orgId = org.organization_id;
  const reads = isContributor(org.role);
  const list = useEvidenceRequests(orgId, undefined, reads);
  if (!reads) return <ErrorMessage error={new ApiError(403, "identity.forbidden")} />;
  return <div className="panel-grid">
    <PageHeader crumbs={[{ label: org.organization_name, href: orgHome(orgId) }, { label: t("title") }]} title={t("title")} help={t("help")} />
    <Panel>
      {list.isPending ? <Loading /> : list.isError ? <LoadError error={list.error} onRetry={() => void list.refetch()} />
        : <Requests orgId={orgId} items={list.data} where empty={<Empty><strong className="empty-title">{t("empty")}</strong> {t("emptyHelp")} <Link href={orgFrameworks(orgId)} className="text-link underline">{t("openFrameworks")}</Link></Empty>} />}
    </Panel>
  </div>;
}
