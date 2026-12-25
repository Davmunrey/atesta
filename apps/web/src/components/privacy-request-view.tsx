"use client";

import Link from "next/link";
import { useTranslations } from "next-intl";
import { type FormEvent, useId, useState } from "react";
import { type PrivacyRequest, type PrivacyRules, REQUEST_ENTRIES, REQUEST_OUTCOMES, type RequestEntryInput, useAddRequestEntry, usePrivacyRequest, usePrivacyRules } from "@/lib/api/privacy";
import { type Membership, orgActivityRecord, orgHome, orgPrivacy } from "@/lib/org";
import { isContributor } from "@/lib/permissions";
import { ErrorMessage } from "@atesta/ui/error-message";
import { Icon } from "@atesta/ui/icons";
import { LoadError, Loading, PageHeader, Panel } from "@atesta/ui/page-frame";
import { LegalNotice, OfficialText, ruleOf, useDay, useRule } from "./privacy-rules";
import { RequestStatus } from "./privacy-view";
import { isoToday } from "./supplier-form";

const BLOCKING = ["erasure", "rectification"]; // the rights whose answer keeps the data blocked

/** One rights request (privacy-register spec, issue 610): its deadline, what was done and the answer. */
export function PrivacyRequestView({ org, requestId }: { org: Membership; requestId: string }) {
  const t = useTranslations("privacy.request");
  const p = useTranslations("privacy");
  const day = useDay();
  const read = useRule();
  const orgId = org.organization_id;
  const query = usePrivacyRequest(orgId, requestId);
  const rules = usePrivacyRules(orgId).data;
  const crumbs = [{ label: org.organization_name, href: orgHome(orgId) }, { label: p("title"), href: orgPrivacy(orgId) }];
  if (query.isPending) return <><PageHeader crumbs={crumbs} title={t("title")} /><Loading /></>;
  if (query.isError) return <><PageHeader crumbs={crumbs} title={t("title")} /><LoadError error={query.error} onRetry={() => void query.refetch()} /></>;
  const r = query.data;
  const rule = ruleOf(rules?.rights, r.right);
  const title = rule ? t("titleOf", { right: read(rule).title, reference: r.reference }) : r.reference;
  return <div className="panel-grid">
    <PageHeader crumbs={[...crumbs, { label: r.reference }]} title={title} description={t("receivedOn", { date: day(r.received_on) })} actions={<RequestStatus request={r} />} />
    <LegalNotice rules={rules} />
    <Panel title={t("facts")}>
      <dl className="dossier-facts supplier-facts">
        <div><dt>{t("deadline")}</dt><dd>{day(r.due_on)}{r.extended ? <span className="block text-sm text-muted">{t("extended")}</span> : null}</dd></div>
        <div><dt>{t("channel")}</dt><dd className={r.channel ? undefined : "text-muted"}>{r.channel || t("notRecorded")}</dd></div>
        <div><dt>{t("activity")}</dt><dd className={r.activity_id ? undefined : "text-muted"}>{r.activity_id ? <Link href={orgActivityRecord(orgId, r.activity_id)} className="text-link underline">{r.activity_name}</Link> : t("notRecorded")}</dd></div>
        {r.outcome ? <div><dt>{t("outcome")}</dt><dd>{t(`outcomes.${r.outcome}`)}</dd></div> : null}
      </dl>
      {r.waiting_identity ? <p className="notice request-note" role="note"><Icon name="pending" />{t("waitingNotice")}</p> : null}
      {rules ? <div className="rule-list">
        <OfficialText rule={rule} />
        <OfficialText rule={rules.response.rule} summary={p("newRequest.responseTime")} />
        <OfficialText rule={rules.response.refusal} summary={t("ifRefused")} />
        {BLOCKING.includes(r.right) ? <OfficialText rule={ruleOf(rules.national_notes, "blocking")} summary={t("blocking")} /> : null}
        {r.right === "access" ? <OfficialText rule={ruleOf(rules.national_notes, "repetitive_access")} summary={t("repetitive")} /> : null}
      </div> : null}
    </Panel>
    <Panel title={t("entries")}>
      {r.entries.length === 0 ? <p className="text-muted">{t("noEntries")}</p>
        : <ol className="update-list">{r.entries.map((e) => <li key={`${e.recorded_at}:${e.kind}`}>
          <span className="text-sm text-muted tabular-nums">{day(e.happened_on)}</span>
          <span>{e.kind === "extended" && e.due_on ? t("extendedTo", { date: day(e.due_on) }) : e.outcome ? t("answeredWith", { outcome: t(`outcomes.${e.outcome}`) }) : t(`kinds.${e.kind}`)}
            {e.note ? <span className="block">{e.note}</span> : null}</span>
        </li>)}</ol>}
    </Panel>
    {isContributor(org.role) && !r.answered_on ? <AddEntry request={r} rules={rules} orgId={orgId} /> : null}
  </div>;
}

function AddEntry({ request: r, rules, orgId }: { request: PrivacyRequest; rules: PrivacyRules | undefined; orgId: string }) {
  const t = useTranslations("privacy.request");
  const day = useDay();
  const id = useId();
  const add = useAddRequestEntry(orgId, r.id);
  const [kind, setKind] = useState<RequestEntryInput["kind"]>("answered");
  const [outcome, setOutcome] = useState("");
  const optional = kind === "identity_asked" || kind === "identity_confirmed" || (kind === "answered" && outcome === "granted");
  const canExtend = Boolean(r.extendable_until && isoToday() <= r.extendable_until);
  const kinds = REQUEST_ENTRIES.filter((k) => (k === "extended" ? canExtend : k === "identity_confirmed" ? r.waiting_identity : k === "identity_asked" ? !r.waiting_identity : true));
  function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const form = e.currentTarget;
    const data = new FormData(form);
    add.mutate({ kind, happened_on: String(data.get("happened_on") ?? ""), note: String(data.get("note") ?? ""), outcome: kind === "answered" ? outcome as RequestEntryInput["outcome"] : null },
      { onSuccess: () => { form.reset(); setKind("answered"); setOutcome(""); } });
  }
  return <Panel title={t("add")} description={t("addHelp")}>
    <form onSubmit={submit} className="routine-form">
      <span><label htmlFor={`${id}-kind`}>{t("kind")}</label>
        <select id={`${id}-kind`} value={kind} onChange={(e) => setKind(e.target.value as RequestEntryInput["kind"])}>{kinds.map((k) => <option key={k} value={k}>{t(`kindLabels.${k}`)}</option>)}</select></span>
      <span><label htmlFor={`${id}-on`}>{t("happenedOn")}</label><input id={`${id}-on`} name="happened_on" type="date" required min={r.received_on} max={isoToday()} defaultValue={isoToday()} /></span>
      {kind === "answered" ? <span><label htmlFor={`${id}-outcome`}>{t("outcome")}</label>
        <select id={`${id}-outcome`} required value={outcome} onChange={(e) => setOutcome(e.target.value)}><option value="" disabled>{t("choose")}</option>{REQUEST_OUTCOMES.map((o) => <option key={o} value={o}>{t(`outcomes.${o}`)}</option>)}</select></span> : null}
      <span className="routine-form-wide"><label htmlFor={`${id}-note`}>{t(kind === "extended" ? "reasons" : optional ? "noteOptional" : "note")}</label>
        <textarea id={`${id}-note`} name="note" rows={3} required={!optional} maxLength={2000} aria-describedby={`${id}-note-help`} />
        <span id={`${id}-note-help`} className="text-sm text-muted">{kind === "extended" && r.extendable_until ? t("extendHelp", { date: day(r.extendable_until) }) : t("noteHelp")}</span></span>
      {kind === "answered" && outcome === "refused" ? <div className="routine-form-wide"><OfficialText rule={rules?.response.refusal} summary={t("ifRefused")} /></div> : null}
      {kind === "answered" ? <p className="routine-form-wide text-sm text-muted">{t("finalHelp")}</p> : null}
      <div className="form-actions"><button type="submit" className="button-primary" disabled={add.isPending}>{t(kind === "answered" ? "recordAnswer" : "record")}</button></div>
      {add.isError ? <ErrorMessage error={add.error} /> : null}
    </form>
  </Panel>;
}
