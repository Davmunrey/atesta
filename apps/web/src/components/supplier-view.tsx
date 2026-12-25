"use client";

import { useFormatter, useTranslations } from "next-intl";
import { type FormEvent, useId, useState } from "react";
import { OUTCOMES, type Supplier, type SupplierDocument, type SupplierDocumentInput, type SupplierReviewInput, TERMS, useAddSupplierDocument, useReviewSupplier, useSupplier, useUpdateSupplier, useWithdrawSupplierDocument } from "@/lib/api/suppliers";
import { type Membership, orgHome, orgReadDocument, orgSuppliers } from "@/lib/org";
import { canReviewControls, isContributor } from "@/lib/permissions";
import { Badge } from "@atesta/ui/badge";
import { announce } from "@atesta/ui/announcer";
import { ErrorMessage } from "@atesta/ui/error-message";
import { useFormFocus } from "@atesta/ui/focus";
import { LoadError, Loading, PageHeader, Panel } from "@atesta/ui/page-frame";
import { ReadDocumentLink } from "./document-reader";
import { SupplierAssessments } from "./supplier-assessments";
import { SupplierFollowups } from "./supplier-followups";
import { CreateButton, CreateFrom, CreatePanel, type CreateState, useCreatePanel } from "./create-panel";
import { RecordLinkPanels } from "./record-links";
import { SupplierForm } from "./supplier-form";
import { SupplierProcessingPanel } from "./supplier-processing";
import { SupplierStatus } from "./suppliers-view";
import { addDays, isoToday } from "@/lib/today";

function useDay() {
  const format = useFormatter();
  return (iso: string) => format.dateTime(new Date(`${iso}T00:00:00Z`), { dateStyle: "medium", timeZone: "UTC" });
}

/** One supplier (supplier-register spec): its record, contracts and certificates, reviews and history. */
export function SupplierView({ org, supplierId }: { org: Membership; supplierId: string }) {
  const t = useTranslations("routines.suppliers");
  const query = useSupplier(org.organization_id, supplierId);
  const adding = useCreatePanel();
  const reviewing = useCreatePanel();
  const crumbs = [{ label: org.organization_name, href: orgHome(org.organization_id) }, { label: t("title"), href: orgSuppliers(org.organization_id) }];
  if (query.isPending) return <><PageHeader crumbs={crumbs} title={t("title")} /><Loading label={t("loading")} /></>;
  if (query.isError) return <><PageHeader crumbs={crumbs} title={t("title")} /><LoadError error={query.error} onRetry={() => void query.refetch()} /></>;
  const s = query.data;
  const open = !s.ended_on;
  const orgId = org.organization_id;
  const canAdd = open && isContributor(org.role);
  const canReview = open && canReviewControls(org.role);
  return <div className="panel-grid">
    <PageHeader crumbs={[...crumbs, { label: s.name }]} title={s.name} description={s.service} actions={<SupplierStatus supplier={s} />} />
    <Profile supplier={s} orgId={orgId} canEdit={isContributor(org.role)} />
    <RecordLinkPanels org={org} kind="supplier" id={s.id} />
    <SupplierAssessments supplier={s} org={org} />
    <SupplierFollowups supplierId={s.id} org={org} open={open} />
    <Panel title={t("documents")} help={t("documentsHelp")} actions={canAdd ? <CreateButton panel={adding} secondary>{t("addDocument")}</CreateButton> : null}>
      {s.documents.length === 0 ? <p className="text-muted">{t("noDocuments")}</p>
        : <ul className="policy-list">{s.documents.map((d) => <DocumentRow key={d.id} document={d} supplierId={s.id} orgId={orgId} canAct={isContributor(org.role)} />)}</ul>}
    </Panel>
    {canAdd && adding.open ? <AddDocument supplier={s} orgId={orgId} panel={adding} /> : null}
    <SupplierProcessingPanel supplier={s} org={org} />
    <Panel title={t("reviews")} help={t("reviewsHelp")} actions={canReview ? <CreateButton panel={reviewing}>{t("addReview")}</CreateButton> : null}>
      {s.reviews.length === 0 ? <p className="text-muted">{t("noReviews")}</p> : <Reviews supplier={s} />}
    </Panel>
    {canReview && reviewing.open ? <AddReview supplierId={s.id} orgId={orgId} panel={reviewing} /> : null}
    <Panel title={t("history")}><History supplier={s} /></Panel>
  </div>;
}

function Profile({ supplier: s, orgId, canEdit }: { supplier: Supplier; orgId: string; canEdit: boolean }) {
  const t = useTranslations("routines.suppliers");
  const update = useUpdateSupplier(orgId, s.id);
  const [editing, setEditing] = useState(false);
  const scope = useFormFocus<HTMLDivElement>(editing);
  const facts = [
    ["criticality", t(`criticalities.${s.criticality}`)], ["cloud", t(s.cloud ? "yes" : "no")], ["personalData", t(s.personal_data ? "yes" : "no")],
    ["reviewPeriod", t("months", { count: s.review_months })], ["dataLocation", s.data_location], ["securityContact", s.security_contact], ["subcontractors", s.subcontractors],
  ] as const;
  return <div ref={scope}><Panel title={t("profile")} actions={canEdit && !editing ? <button type="button" className="dashboard-button" data-opens-form onClick={() => setEditing(true)}>{t("edit")}</button> : null}>
    {editing ? <SupplierForm supplier={s} pending={update.isPending} error={update.error} submitLabel={t("save")}
      onSubmit={(body) => update.mutate(body, { onSuccess: () => { setEditing(false); announce(t("saved")); } })}
      cancel={<button type="button" className="dashboard-button" onClick={() => { update.reset(); setEditing(false); }}>{t("cancel")}</button>} />
      : <dl className="dossier-facts record-facts">{facts.map(([key, value]) => <div key={key}><dt>{t(key)}</dt><dd className={value ? undefined : "text-muted"}>{value || t("notRecorded")}</dd></div>)}</dl>}
  </Panel></div>;
}

/** The API's `DUE_SOON_DAYS`: from here on the document is also in My work and in the dossier. */
const ENDING_DAYS = 30;

function DocumentStatus({ document: d }: { document: SupplierDocument }) {
  const t = useTranslations("routines.suppliers");
  const day = useDay();
  const today = isoToday();
  if (d.withdrawn_at) return <Badge state="supplierDocumentWithdrawn">{t("withdrawn", { date: day(d.withdrawn_at.slice(0, 10)) })}</Badge>;
  if (d.expires_on && d.expires_on < today) return <Badge state="supplierDocumentExpired">{t("expiredOn", { date: day(d.expires_on) })}</Badge>;
  if (d.starts_on > today) return <Badge state="supplierDocumentUpcoming">{t("startsOnDate", { date: day(d.starts_on) })}</Badge>;
  if (d.expires_on && d.expires_on <= addDays(today, ENDING_DAYS)) return <Badge state="supplierDocumentEnding">{t("expiresOnDate", { date: day(d.expires_on) })}</Badge>;
  return <Badge state="supplierDocumentCurrent">{d.expires_on ? t("inForceUntil", { date: day(d.expires_on) }) : t("inForceOpen")}</Badge>;
}

function DocumentRow({ document: d, supplierId, orgId, canAct }: { document: SupplierDocument; supplierId: string; orgId: string; canAct: boolean }) {
  const t = useTranslations("routines.suppliers");
  const format = useFormatter();
  const day = useDay();
  const withdraw = useWithdrawSupplierDocument(orgId, supplierId);
  const [confirming, setConfirming] = useState(false);
  const missing = TERMS.filter((k) => !d.terms.includes(k));
  const names = (keys: readonly (typeof TERMS)[number][]) => format.list(keys.map((k) => t(`terms.${k}`)), { type: "conjunction" });
  return <li>
    <div className="policy-row">
      <div className="min-w-0 wrap-anywhere">
        {d.location_url ? <a href={d.location_url} className="text-link underline" rel="noopener noreferrer" target="_blank">{d.title}</a> : <span>{d.title}</span>}
        <p className="text-sm text-muted">{[t(`kinds.${d.kind}`), d.issuer ? t("issuedBy", { issuer: d.issuer }) : null, t("since", { date: day(d.starts_on) })].filter(Boolean).join(" · ")}</p>
        {d.scope ? <p className="text-sm">{d.scope}</p> : null}
        {d.kind === "contract" ? <>
          {d.terms.length > 0 ? <p className="text-sm">{t("covers", { list: names(d.terms) })}</p> : null}
          {missing.length > 0 ? <p className="text-sm text-muted">{t("notCovered", { list: names(missing) })}</p> : null}
        </> : null}
      </div>
      <DocumentStatus document={d} />
      {canAct && !d.withdrawn_at && !confirming ? <button type="button" className="dashboard-button" onClick={() => setConfirming(true)}>{t("withdraw")}{" "}<span className="sr-only">{t("withdrawWhich", { title: d.title })}</span></button> : null}
    </div>
    {confirming && !d.withdrawn_at ? <span className="confirm-row" role="group" aria-label={t("withdraw")}>
      <span>{t("withdrawConfirm")}</span>
      <button type="button" className="button-danger" disabled={withdraw.isPending} onClick={() => withdraw.mutate(d.id, { onSettled: () => setConfirming(false) })}>{t("withdraw")}</button>
      <button type="button" className="dashboard-button" onClick={() => setConfirming(false)}>{t("cancel")}</button>
    </span> : null}
    {withdraw.isError ? <ErrorMessage error={withdraw.error} /> : null}
  </li>;
}

/** Mounted only while its panel is open, so a form that was closed starts empty the next time. */
function AddDocument({ supplier, orgId, panel }: { supplier: Supplier; orgId: string; panel: CreateState }) {
  const t = useTranslations("routines.suppliers");
  const add = useAddSupplierDocument(orgId, supplier.id);
  const id = useId();
  const [kind, setKind] = useState<SupplierDocumentInput["kind"]>("contract");
  const [starts, setStarts] = useState(isoToday);
  const current = supplier.documents.filter((d) => d.kind === kind && !d.withdrawn_at);
  function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const form = e.currentTarget;
    const data = new FormData(form);
    const text = (name: string) => String(data.get(name) ?? "");
    add.mutate({
      kind, title: text("title"), scope: text("scope"), issuer: text("issuer"), location_url: text("location_url") || null,
      starts_on: starts, expires_on: text("expires_on") || null, terms: data.getAll("terms") as SupplierDocumentInput["terms"], replaces: text("replaces") || null,
    }, { onSuccess: () => { form.reset(); panel.close(); } });
  }
  return <CreatePanel panel={panel} title={t("addDocument")} description={t("addDocumentHelp")}>
    <CreateFrom><ReadDocumentLink href={orgReadDocument(orgId, { supplier: supplier.id })}>{t("fillFromDocument")}</ReadDocumentLink></CreateFrom>
    <form onSubmit={submit} className="routine-form">
      <span><label htmlFor={`${id}-kind`}>{t("kind")}</label>
        <select id={`${id}-kind`} value={kind} onChange={(e) => setKind(e.target.value as SupplierDocumentInput["kind"])}>
          {(["contract", "certificate"] as const).map((k) => <option key={k} value={k}>{t(`kinds.${k}`)}</option>)}
        </select></span>
      <span><label htmlFor={`${id}-title`}>{t("documentTitle")}</label><input id={`${id}-title`} name="title" required maxLength={200} /></span>
      <span><label htmlFor={`${id}-url`}>{t("location")}</label><input id={`${id}-url`} name="location_url" type="url" pattern="https://.+" maxLength={2000} /></span>
      <span><label htmlFor={`${id}-starts`}>{t("startsOn")}</label><input id={`${id}-starts`} name="starts_on" type="date" required value={starts} onChange={(e) => setStarts(e.target.value)} /></span>
      <span><label htmlFor={`${id}-expires`}>{t("expiresOn")}</label><input id={`${id}-expires`} name="expires_on" type="date" min={starts} /></span>
      {kind === "certificate" ? <span><label htmlFor={`${id}-issuer`}>{t("issuer")}</label><input id={`${id}-issuer`} name="issuer" maxLength={200} /></span> : null}
      {current.length > 0 ? <span><label htmlFor={`${id}-replaces`}>{t("replaces")}</label>
        <select key={kind} id={`${id}-replaces`} name="replaces" defaultValue=""><option value="">{t("replacesNone")}</option>{current.map((d) => <option key={d.id} value={d.id}>{d.title}</option>)}</select></span> : null}
      <span className="routine-form-wide"><label htmlFor={`${id}-scope`}>{t("scope")}</label><input id={`${id}-scope`} name="scope" maxLength={1000} /></span>
      {kind === "contract" ? <fieldset className="routine-form-wide" aria-describedby={`${id}-terms-help`}><legend>{t("termsLegend")}</legend>
        <p id={`${id}-terms-help`} className="text-sm text-muted">{t("termsHelp")}</p>
        <div className="choice-grid">{TERMS.map((k) => <span key={k} className="checkbox-row"><input id={`${id}-${k}`} name="terms" value={k} type="checkbox" /><label htmlFor={`${id}-${k}`}>{t(`termLabels.${k}`)}</label></span>)}</div>
      </fieldset> : null}
      <div className="form-actions"><button type="submit" className="button-primary" disabled={add.isPending}>{t("addDocumentAction")}</button></div>
      {add.isError ? <ErrorMessage error={add.error} /> : null}
    </form>
  </CreatePanel>;
}

function Reviews({ supplier }: { supplier: Supplier }) {
  const t = useTranslations("routines.suppliers");
  const day = useDay();
  return <ol className="update-list">{supplier.reviews.map((r) => <li key={`${r.reviewed_on}:${r.recorded_at}`}>
    <span className="text-sm text-muted tabular-nums">{day(r.reviewed_on)}</span>
    <span><strong>{t(`outcomes.${r.outcome}`)}</strong>
      <span className="block">{t("impactLine", { text: r.impact })}</span>
      {r.measures ? <span className="block">{t("measuresLine", { text: r.measures })}</span> : null}</span>
  </li>)}</ol>;
}

type ReviewOutcome = SupplierReviewInput["outcome"] | "";

/** What a person records in a review: here, or when evaluating a questionnaire (one act, one evidence). */
export function ReviewFields({ outcome, onOutcome }: { outcome: ReviewOutcome; onOutcome: (outcome: ReviewOutcome) => void }) {
  const t = useTranslations("routines.suppliers");
  const id = useId();
  const needed = outcome === "with_measures" || outcome === "not_acceptable";
  return <>
    <span><label htmlFor={`${id}-on`}>{t("reviewedOn")}</label><input id={`${id}-on`} name="reviewed_on" type="date" required max={isoToday()} defaultValue={isoToday()} /></span>
    <span><label htmlFor={`${id}-outcome`}>{t("outcome")}</label>
      <select id={`${id}-outcome`} required value={outcome} onChange={(e) => onOutcome(e.target.value as ReviewOutcome)}>
        <option value="" disabled>{t("choose")}</option>
        {OUTCOMES.map((o) => <option key={o} value={o}>{t(`outcomes.${o}`)}</option>)}
      </select></span>
    <span className="routine-form-wide"><label htmlFor={`${id}-impact`}>{t("impact")}</label><textarea id={`${id}-impact`} name="impact" rows={3} required maxLength={2000} /></span>
    <span className="routine-form-wide"><label htmlFor={`${id}-measures`}>{t(needed ? "measures" : "measuresOptional")}</label><textarea id={`${id}-measures`} name="measures" rows={3} required={needed} maxLength={2000} /></span>
  </>;
}

/** The review a form with `ReviewFields` holds. */
export function reviewOf(form: HTMLFormElement, outcome: SupplierReviewInput["outcome"]): SupplierReviewInput {
  const text = (name: string) => String(new FormData(form).get(name) ?? "");
  return { reviewed_on: text("reviewed_on"), outcome, impact: text("impact"), measures: text("measures") };
}

function AddReview({ supplierId, orgId, panel }: { supplierId: string; orgId: string; panel: CreateState }) {
  const t = useTranslations("routines.suppliers");
  const review = useReviewSupplier(orgId, supplierId);
  const [outcome, setOutcome] = useState<ReviewOutcome>("");
  function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    if (!outcome) return;
    const form = e.currentTarget;
    review.mutate(reviewOf(form, outcome), { onSuccess: () => { form.reset(); panel.close(); } });
  }
  return <CreatePanel panel={panel} title={t("addReview")} description={t("addReviewHelp")}>
    <form onSubmit={submit} className="routine-form">
      <ReviewFields outcome={outcome} onOutcome={setOutcome} />
      <div className="form-actions"><button type="submit" className="button-primary" disabled={review.isPending}>{t("recordReview")}</button></div>
      {review.isError ? <ErrorMessage error={review.error} /> : null}
    </form>
  </CreatePanel>;
}

const FIELDS = { name: "name", service: "service", criticality: "criticality", cloud: "cloud", personal_data: "personalData", data_location: "dataLocation",
  subcontractors: "subcontractors", security_contact: "securityContact", review_months: "reviewPeriod", ended_on: "endedOn" } as const;

/** Each version against the one before it: what changed, latest first. */
function History({ supplier }: { supplier: Supplier }) {
  const t = useTranslations("routines.suppliers");
  const format = useFormatter();
  return <ol className="update-list">{supplier.versions.map((v, i) => {
    const before = supplier.versions[i + 1];
    const changed = before ? (Object.keys(FIELDS) as (keyof typeof FIELDS)[]).filter((k) => v[k] !== before[k]).map((k) => t(FIELDS[k])) : [];
    return <li key={v.recorded_at}>
      <span className="text-sm text-muted tabular-nums">{format.dateTime(new Date(v.recorded_at), { dateStyle: "medium", timeStyle: "short" })}</span>
      <span>{before ? t("changed", { fields: format.list(changed, { type: "conjunction" }) }) : t("recorded")}</span>
    </li>;
  })}</ol>;
}
