"use client";

import Link from "next/link";
import { useFormatter, useTranslations } from "next-intl";
import { type FormEvent, useId, useState } from "react";
import { LAW_OUTCOMES, type LawChange, type LawChangeReviewInput, type LawChanges, useLawChanges, useReviewLawChange } from "@/lib/api/law-changes";
import { type Membership, orgFramework, orgFrameworks, orgHome, orgLawChanges } from "@/lib/org";
import { canReviewControls } from "@/lib/permissions";
import { ErrorMessage } from "@atesta/ui/error-message";
import { Empty, LoadError, Loading, PageHeader, Panel } from "@atesta/ui/page-frame";
import { AssessmentState } from "./measure-sheet";
import { RecordSummary, useRecordStates } from "./record-summary";

function useDay() {
  const format = useFormatter();
  return (iso: string) => format.dateTime(new Date(`${iso}T00:00:00Z`), { dateStyle: "medium", timeZone: "UTC" });
}

/** Regulatory watch (law-watch spec): which laws behind your frameworks changed, where, and what
 *  you decided. It reports facts from the official gazettes; it never interprets them or changes an assessment. */
export function LawChangesView({ org }: { org: Membership }) {
  const t = useTranslations("lawChanges");
  const query = useLawChanges(org.organization_id);
  const states = useRecordStates();
  const crumbs = [{ label: org.organization_name, href: orgHome(org.organization_id) }, { label: useTranslations("console")("frameworks"), href: orgFrameworks(org.organization_id) }, { label: t("title") }];
  const header = <PageHeader crumbs={crumbs} title={t("title")} description={t("limits")} help={t("intro")} />;
  if (query.isPending) return <>{header}<Loading label={t("loading")} /></>;
  if (query.isError) return <>{header}<LoadError error={query.error} onRetry={() => void query.refetch()} /></>;
  const { acts, changes, unwatched } = query.data;
  const pending = changes.filter((c) => c.pending);
  const earlier = changes.filter((c) => !c.pending);
  return <div className="panel-grid">
    {header}
    {acts.length > 0 ? <RecordSummary state={states.lawChanges(pending.length)} /> : null}
    {pending.length > 0 ? <Panel title={t("pending")} description={t("pendingHelp")}>
      <ul className="policy-list">{pending.map((c) => <li key={c.id}><Change change={c} org={org} /></li>)}</ul>
    </Panel> : null}
    <Panel title={t("watched")} help={t("watchedHelp")}>
      {acts.length === 0 ? <Empty>{t("noActs")}</Empty> : <Acts acts={acts} />}
      {unwatched.length > 0 ? <Unwatched names={unwatched} /> : null}
    </Panel>
    {earlier.length > 0 ? <Panel title={t("earlier")} help={t("earlierHelp")}>
      <ul className="policy-list">{earlier.map((c) => <li key={c.id}><Change change={c} org={org} /></li>)}</ul>
    </Panel> : null}
  </div>;
}

/** On the frameworks page: the way in, with what is waiting. Nothing when no act is watched. */
export function LawChangesPanel({ orgId }: { orgId: string }) {
  const t = useTranslations("lawChanges");
  const query = useLawChanges(orgId);
  const states = useRecordStates();
  if (!query.data || query.data.acts.length === 0) return null;
  return <Panel title={t("title")} help={t("panelHelp")} actions={<Link href={orgLawChanges(orgId)} className="text-link underline text-sm">{t("see")}</Link>}>
    <RecordSummary state={states.lawChanges(query.data.changes.filter((c) => c.pending).length)} />
  </Panel>;
}

function Acts({ acts }: { acts: LawChanges["acts"] }) {
  const t = useTranslations("lawChanges");
  const day = useDay();
  const format = useFormatter();
  return <div className="table-region" role="group" aria-label={t("watched")} tabIndex={0}><table className="law-table w-full text-left">
    <thead><tr><th scope="col">{t("act")}</th><th scope="col">{t("frameworks")}</th><th scope="col">{t("checked")}</th></tr></thead>
    <tbody>{acts.map((a) => <tr key={a.url}>
      <td data-label={t("act")}><a href={a.url} lang={a.title_language} className="text-link underline" target="_blank" rel="noopener noreferrer">{a.title}</a></td>
      <td data-label={t("frameworks")}>{format.list(a.frameworks, { type: "conjunction" })}</td>
      <td data-label={t("checked")} className="whitespace-nowrap">{day(a.checked_through)}</td>
    </tr>)}</tbody>
  </table></div>;
}

function Unwatched({ names }: { names: string[] }) {
  const t = useTranslations("lawChanges");
  const format = useFormatter();
  return <p className="law-note text-sm text-muted">{t("unwatched", { list: format.list(names, { type: "conjunction" }) })}</p>;
}

function Change({ change: c, org }: { change: LawChange; org: Membership }) {
  const t = useTranslations("lawChanges");
  const day = useDay();
  return <article className="law-change">
    <h3><a href={c.url} lang={c.title_language} className="text-link underline" target="_blank" rel="noopener noreferrer">{c.title}</a></h3>
    <p className="text-sm text-muted">{t("published", { date: day(c.published_on) })}{c.in_force_on ? ` · ${t("inForce", { date: day(c.in_force_on) })}` : null}</p>
    <p className="text-sm">{t("amends")} <span lang={c.act_language}>{c.act_title}</span></p>
    <Provisions change={c} />
    <Affected change={c} orgId={org.organization_id} />
    {c.reviews.length > 0 ? <Reviews change={c} orgId={org.organization_id} /> : null}
    {c.pending && canReviewControls(org.role) ? <Review change={c} orgId={org.organization_id} /> : null}
  </article>;
}

/** A reform can touch forty articles: more than a few are folded, so the measures stay in view. */
const SHOWN = 8;

function Provisions({ change: c }: { change: LawChange }) {
  const t = useTranslations("lawChanges");
  const day = useDay();
  const list = <ul className="law-provisions" aria-label={t("provisions")}>{c.provisions.map((p) => <li key={p.name}>
    <a href={p.url} lang={c.act_language} className="text-link underline" target="_blank" rel="noopener noreferrer">{p.name}</a> <span className="text-muted">{t(`kinds.${p.change}`)}{p.in_force_on ? `, ${t("provisionInForce", { date: day(p.in_force_on) })}` : null}</span>
  </li>)}</ul>;
  if (c.provisions.length <= SHOWN) return list;
  return <details className="row-section"><summary>{t("provisionCount", { count: c.provisions.length })}</summary>{list}</details>;
}

/** "None" is said only when a person checked it. A listed measure can also have been retired since. */
const AFFECTED = { listed: "noneAffected", none: "noneAffected", unknown: "unknownAffected", elsewhere: "elsewhereAffected" } as const;

function Affected({ change, orgId }: { change: LawChange; orgId: string }) {
  const t = useTranslations("lawChanges");
  const frameworks = change.frameworks.filter((f) => f.requirements.length > 0);
  if (frameworks.length === 0) return <p className="text-sm">{t(AFFECTED[change.affected])}</p>;
  return frameworks.map((f) => <details key={f.framework_key} className="row-section crosswalk-row">
    <summary>{t("affected", { count: f.requirements.length, framework: f.framework_name })}</summary>
    <ul>{f.requirements.map((r) => <li key={r.code}>
      <span><span className="requirement-code">{r.code}</span> <span lang={!r.title_en ? "es" : undefined}>{r.title_en ?? r.title_es}</span></span>
      {r.state ? <AssessmentState state={r.state} /> : <span className="text-sm text-muted">{t("unrecorded")}</span>}
    </li>)}</ul>
    <p className="text-sm"><Link href={orgFramework(orgId, f.framework_key)} className="text-link underline">{t("openFramework", { framework: f.framework_name })}</Link></p>
  </details>);
}

function Reviews({ change, orgId }: { change: LawChange; orgId: string }) {
  const t = useTranslations("lawChanges");
  const format = useFormatter();
  return <ol className="update-list law-reviews" aria-label={t("reviews")}>{change.reviews.map((r) => <li key={r.recorded_at}>
    <span className="text-sm text-muted tabular-nums">{format.dateTime(new Date(r.recorded_at), { dateStyle: "medium", timeStyle: "short" })}</span>
    <span><strong>{t(`outcomes.${r.outcome}`)}</strong>{r.note ? <span className="block">{r.note}</span> : null}
      {r.action ? <Link className="text-link underline text-sm" href={`${orgFramework(orgId, r.action.framework_key)}#corrective-actions`}>{t("actionIn", { framework: r.action.framework_name })}</Link> : null}</span>
  </li>)}</ol>;
}

function Review({ change, orgId }: { change: LawChange; orgId: string }) {
  const t = useTranslations("lawChanges");
  const review = useReviewLawChange(orgId, change.id);
  const id = useId();
  const [outcome, setOutcome] = useState<LawChangeReviewInput["outcome"] | "">("");
  const needed = outcome === "action_needed";
  function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    if (outcome) review.mutate({ outcome, reviews_seen: change.reviews.length, note: String(new FormData(e.currentTarget).get("note") ?? "") });
  }
  return <form onSubmit={submit} className="routine-form" aria-label={t("review", { title: change.title })}>
    <span><label htmlFor={`${id}-outcome`}>{t("outcome")}</label>
      <select id={`${id}-outcome`} required value={outcome} onChange={(e) => setOutcome(e.target.value as LawChangeReviewInput["outcome"])}>
        <option value="" disabled>{t("choose")}</option>
        {LAW_OUTCOMES.map((o) => <option key={o} value={o}>{t(`outcomes.${o}`)}</option>)}
      </select></span>
    <span className="routine-form-wide"><label htmlFor={`${id}-note`}>{t(needed ? "note" : "noteOptional")}</label><textarea id={`${id}-note`} name="note" rows={3} required={needed} maxLength={2000} aria-describedby={needed ? `${id}-action` : undefined} />
      {needed ? <span id={`${id}-action`} className="block text-sm text-muted">{t("opensAction")}</span> : null}</span>
    <div className="form-actions"><button type="submit" className="button-primary" disabled={review.isPending}>{t("record")}</button></div>
    {review.isError ? <ErrorMessage error={review.error} /> : null}
  </form>;
}
