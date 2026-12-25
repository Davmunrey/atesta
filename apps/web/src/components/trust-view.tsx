"use client";

import { useTranslations } from "next-intl";
import { type Dispatch, type FormEvent, type ReactNode, type SetStateAction, useId, useState } from "react";
import { MAX_CERTIFICATES, type TrustCertificate, type TrustPage, type TrustPicked, useChangeTrustPage, useSaveTrustPage, useTrustPage } from "@/lib/api/trust-page";
import { type Membership, orgHome } from "@/lib/org";
import { canReviewControls, isContributor } from "@/lib/permissions";
import { addDays, isoToday } from "@/lib/today";
import { ApiError } from "@atesta/ui/api-error";
import { Badge } from "@atesta/ui/badge";
import { ErrorMessage } from "@atesta/ui/error-message";
import { SidePanel } from "@atesta/ui/overlay";
import { LoadError, Loading, PageHeader, Panel } from "@atesta/ui/page-frame";
import { CopyButton } from "./copy-button";
import { TrustContent } from "./trust-page";

/** The trust page of the organization (trust-page spec): what it shows, how it reads and whether it is public. */
export function TrustView({ org }: { org: Membership }) {
  const t = useTranslations("trust");
  const orgId = org.organization_id;
  const reads = isContributor(org.role);
  const query = useTrustPage(orgId, reads);
  if (!reads) return <ErrorMessage error={new ApiError(403, "identity.forbidden")} />;
  return <div className="panel-grid">
    <PageHeader crumbs={[{ label: org.organization_name, href: orgHome(orgId) }, { label: t("title") }]} title={t("title")} help={t("help")} />
    {query.isPending ? <Loading /> : !query.data ? <LoadError error={query.error} onRetry={() => void query.refetch()} /> : <Loaded orgId={orgId} page={query.data} admin={canReviewControls(org.role)} />}
  </div>;
}

/** `synced` is the draft the server has, and `version` the one it was written over. */
type Work = { draft: TrustPicked; synced: TrustPicked; version: number };
const fresh = (page: TrustPage): Work => ({ draft: page.picked as TrustPicked, synced: page.picked as TrustPicked, version: page.version });

function Loaded({ orgId, page, admin }: { orgId: string; page: TrustPage; admin: boolean }) {
  const t = useTranslations("trust");
  const [work, setWork] = useState(() => fresh(page));
  const dirty = work.draft !== work.synced;
  // Somebody else saved: with nothing unsaved here, show theirs. Otherwise the draft stays, and saving it says so (409).
  if (!dirty && work.version !== page.version) setWork(fresh(page));
  return <>
    <Publication orgId={orgId} page={page} admin={admin} dirty={dirty} />
    {admin ? <Editor orgId={orgId} page={page} work={work} onWork={setWork} /> : null}
    <Panel title={t("preview")} description={t(dirty ? "previewUnsaved" : "previewHelp")}><div className="trust-preview"><TrustContent page={page.preview} preview /></div></Panel>
  </>;
}

function Publication({ orgId, page, admin, dirty }: { orgId: string; page: TrustPage; admin: boolean; dirty: boolean }) {
  const t = useTranslations("trust");
  const change = useChangeTrustPage(orgId);
  const [asking, setAsking] = useState<"publish" | "withdraw" | "address" | null>(null);
  const saved = page.version > 0;
  const act = () => { if (asking) change.mutate(asking === "publish" ? { kind: "publish", version: page.version } : { kind: asking }, { onSuccess: () => setAsking(null) }); };
  const ask = (what: "publish" | "withdraw" | "address") => { change.reset(); setAsking(what); };
  return <Panel title={t("state")} actions={<Badge state={page.published ? "policyCurrent" : "recordsEmpty"}>{t(page.published ? "published" : "private")}</Badge>}>
    <p>{t(page.published ? "publishedHelp" : !page.can_publish ? "needsPlan" : saved ? "privateHelp" : "unsavedHelp")}</p>
    {page.published && page.address ? <p className="trust-address"><a href={page.address} className="text-link underline wrap-anywhere" target="_blank" rel="noopener">{page.address}</a> <CopyButton text={page.address} label={t("copy")} /></p> : null}
    {admin && saved && (page.published || page.can_publish) ? <div className="evidence-actions">
      {page.published ? <button type="button" className="dashboard-button" onClick={() => ask("withdraw")}>{t("withdraw")}</button>
        : <button type="button" className="button-primary" disabled={dirty} aria-describedby={dirty ? "trust-save-first" : undefined} onClick={() => ask("publish")}>{t("publish")}</button>}
      <button type="button" className="dashboard-button" onClick={() => ask("address")}>{t("address")}</button>
      {dirty && !page.published ? <span id="trust-save-first" className="text-sm text-muted">{t("saveFirst")}</span> : null}
    </div> : null}
    {asking ? <SidePanel title={t(asking)} description={t(`confirm.${asking}`)} onClose={() => setAsking(null)}>
      <div className="form-actions"><button type="button" className={asking === "publish" ? "button-primary" : "button-danger"} disabled={change.isPending} onClick={act}>{t(`confirmed.${asking}`)}</button>
        <button type="button" className="dashboard-button" onClick={() => setAsking(null)}>{t("cancel")}</button></div>
      {change.isError ? <ErrorMessage error={change.error} /> : null}
    </SidePanel> : null}
  </Panel>;
}

type Choice = { key: string; label: string; note?: string };
type Listed = "frameworks" | "policies" | "controls";
const KIND = { frameworks: "framework", policies: "policy", controls: "control" } as const;

/** One form for the whole page: it is saved, and read by others, as one version. */
function Editor({ orgId, page, work, onWork }: { orgId: string; page: TrustPage; work: Work; onWork: Dispatch<SetStateAction<Work>> }) {
  const t = useTranslations("trust");
  const id = useId();
  const save = useSaveTrustPage(orgId);
  const { draft } = work;
  const change = (patch: Partial<TrustPicked>) => onWork((w) => ({ ...w, draft: { ...w.draft, ...patch } }));
  const certificate = (i: number, patch: Partial<TrustCertificate>) => change({ certificates: draft.certificates.map((c, n) => n === i ? { ...c, ...patch } as TrustCertificate : c) });
  // What was picked and does not hold today stays in the list, so that it can be taken away.
  const gone = (list: Listed): Choice[] => page.left_out.filter((x) => x.kind === KIND[list]).map((x) => ({ key: x.key, label: x.title_en, note: t(`reasons.${x.reason}`) }));
  const choices: Record<Listed, Choice[]> = {
    frameworks: [...page.frameworks.map((f) => ({ key: f.key, label: f.name, note: f.status === "draft" ? t("frameworks.draft") : undefined })), ...gone("frameworks")],
    policies: [...page.policies.map((p) => ({ key: p.id, label: p.title })), ...gone("policies")],
    controls: [...page.controls.map((c) => ({ key: c.key, label: c.title_en })), ...gone("controls")],
  };
  function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    save.mutate({ ...draft, certificates: draft.certificates.map((c) => ({ ...c, url: c.url?.trim() || null })) as TrustCertificate[], version: work.version },
      // What was typed while it was being saved stays, as unsaved.
      { onSuccess: (saved) => onWork((w) => w.draft === draft ? fresh(saved) : { ...w, synced: draft, version: saved.version }) });
  }
  const pick = (list: Listed) => <Pick key={list} title={t(`${list}.title`)} help={t(`${list}.help`)} empty={t(`${list}.empty`)} choices={choices[list]} picked={draft[list]} onPick={(next) => change({ [list]: next })} />;
  const today = isoToday();
  return <Panel title={t("content")} help={t("contentHelp")}>
    {page.left_out.length > 0 ? <div className="notice trust-left-out"><p>{t("leftOut", { count: page.left_out.length })}</p>
      <ul>{page.left_out.map((x, i) => <li key={i}>{x.title_en}: {t(`reasons.${x.reason}`)}</li>)}</ul></div> : null}
    <form onSubmit={submit} className="trust-form" aria-label={t("content")}>
      <span><label htmlFor={`${id}-intro`}>{t("intro")}</label>
        <textarea id={`${id}-intro`} className="field" rows={5} maxLength={2000} aria-describedby={`${id}-intro-help`} value={draft.intro} onChange={(e) => change({ intro: e.target.value })} />
        <span id={`${id}-intro-help`} className="text-sm text-muted">{t("introHelp")}</span></span>
      <span><label htmlFor={`${id}-email`}>{t("email")}</label>
        <input id={`${id}-email`} className="field" type="email" maxLength={320} value={draft.contact_email} onChange={(e) => change({ contact_email: e.target.value })} /></span>
      {pick("frameworks")}
      <fieldset><legend>{t("certificates.title")}</legend>
        <p className="text-sm text-muted">{t("certificates.help")}</p>
        {draft.certificates.map((c, i) => {
          const f = `${id}-c${i}`;
          return <div key={i} role="group" aria-label={t("certificates.one", { number: i + 1 })} className="trust-certificate">
            <span><label htmlFor={`${f}-title`}>{t("certificates.name")}</label><input id={`${f}-title`} className="field" required maxLength={200} value={c.title} onChange={(e) => certificate(i, { title: e.target.value })} /></span>
            <span><label htmlFor={`${f}-issuer`}>{t("certificates.issuer")}</label><input id={`${f}-issuer`} className="field" required maxLength={200} value={c.issuer} onChange={(e) => certificate(i, { issuer: e.target.value })} /></span>
            <span><label htmlFor={`${f}-until`}>{t("certificates.until")}</label><input id={`${f}-until`} className="field" type="date" required value={c.valid_until} onChange={(e) => certificate(i, { valid_until: e.target.value })} /></span>
            <span><label htmlFor={`${f}-url`}>{t("certificates.url")}</label><input id={`${f}-url`} className="field" type="url" pattern="https://.+" maxLength={2000} value={c.url ?? ""} onChange={(e) => certificate(i, { url: e.target.value })} /></span>
            <button type="button" className="dashboard-button" onClick={() => change({ certificates: draft.certificates.filter((_, n) => n !== i) })}>{t("certificates.remove")}{" "}<span className="sr-only">{c.title || i + 1}</span></button>
          </div>;
        })}
        {draft.certificates.length < MAX_CERTIFICATES ? <button type="button" className="dashboard-button" onClick={() => change({ certificates: [...draft.certificates, { title: "", issuer: "", valid_until: addDays(today, 365), url: null } as TrustCertificate] })}>{t("certificates.add")}</button> : null}
      </fieldset>
      {pick("policies")}
      {pick("controls")}
      <div className="form-actions"><button type="submit" className="button-primary" disabled={save.isPending}>{t(page.published ? "saveLive" : "save")}</button></div>
      {save.isError ? <ErrorMessage error={save.error} /> : null}
    </form>
  </Panel>;
}

function Pick({ title, help, empty, choices, picked, onPick }: { title: string; help: ReactNode; empty: string; choices: Choice[]; picked: string[]; onPick: (next: string[]) => void }) {
  const id = useId();
  return <fieldset><legend>{title}</legend>
    <p className="text-sm text-muted">{choices.length === 0 ? empty : help}</p>
    <div className="choice-grid">{choices.map((c, i) => <span key={c.key} className="checkbox-row">
      <input id={`${id}-${i}`} type="checkbox" checked={picked.includes(c.key)} onChange={(e) => onPick(e.target.checked ? [...picked, c.key] : picked.filter((k) => k !== c.key))} />
      <label htmlFor={`${id}-${i}`}>{c.label}{c.note ? <span className="text-muted"> ({c.note})</span> : null}</label></span>)}</div>
  </fieldset>;
}
