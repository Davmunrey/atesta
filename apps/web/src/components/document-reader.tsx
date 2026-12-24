"use client";

import Link from "next/link";
import { useFormatter, useLocale, useTranslations } from "next-intl";
import { type FormEvent, type ReactNode, useEffect, useId, useRef, useState } from "react";
import { type Candidate, type DocumentKind, type DocumentReading, type Finding, MAX_DOCUMENT_BYTES, useReadDocument } from "@/lib/api/document-readings";
import { type Policy, useApprovePolicy, useCreatePolicy, usePolicies } from "@/lib/api/routines";
import { type SupplierDocumentInput, TERMS, useAddSupplierDocument, useCreateSupplier, useSupplier, useSuppliers } from "@/lib/api/suppliers";
import { type Membership, orgHome, orgPolicies, orgPolicy, orgSupplier, orgSuppliers } from "@/lib/org";
import { canReviewControls, isContributor } from "@/lib/permissions";
import { ApiError } from "@atesta/ui/api-error";
import { ErrorMessage } from "@atesta/ui/error-message";
import { fileSize } from "@atesta/ui/format";
import { LoadError, Loading, PageHeader, Panel } from "@atesta/ui/page-frame";
import { SupplierForm } from "./supplier-form";

export type ReaderPurpose = "supplier" | "policy";
type Done = { text: string; href: string; label: string };
const KINDS = ["certificate", "contract", "policy"] as const satisfies readonly DocumentKind[];

/** Said before the file is sent; the API checks it again. */
function refusal(file: File): ApiError | null {
  if (!/\.(pdf|docx)$/i.test(file.name)) return new ApiError(415, "documents.type");
  if (file.size === 0) return new ApiError(422, "documents.empty");
  return file.size > MAX_DOCUMENT_BYTES ? new ApiError(413, "documents.too_large") : null;
}

/** Read a certificate, a contract or a policy and propose its data (document-reading spec).
 *  Nothing is recorded until the person sends the form, through the register's own endpoint. */
export function DocumentReader({ org, purpose, supplierId }: { org: Membership; purpose: ReaderPurpose; supplierId?: string }) {
  const t = useTranslations("documentReader");
  const locale = useLocale();
  const orgId = org.organization_id;
  const read = useReadDocument(orgId);
  const [file, setFile] = useState<File | null>(null);
  const [refused, setRefused] = useState<ApiError | null>(null);
  const [done, setDone] = useState<Done | null>(null);
  const [attempt, setAttempt] = useState(0); // a new file input after each document
  const id = useId();
  const back = purpose === "policy" ? { href: orgPolicies(orgId), label: t("policies") } : { href: orgSuppliers(orgId), label: t("suppliers") };
  const allowed = purpose === "policy" ? canReviewControls(org.role) : isContributor(org.role);
  const choose = (chosen: File | null) => {
    const problem = chosen ? refusal(chosen) : null;
    setFile(problem ? null : chosen);
    setRefused(problem);
    read.reset();
    if (chosen && !problem) read.mutate({ file: chosen });
  };
  const restart = () => { choose(null); setDone(null); setAttempt(attempt + 1); };
  const seen = file ? read.data : undefined;
  return <div className="panel-grid">
    <PageHeader crumbs={[{ label: org.organization_name, href: orgHome(orgId) }, back, { label: t("title") }]} title={t("title")} description={t("intro")} />
    {!allowed ? <Panel><p>{t(purpose === "policy" ? "adminsOnly" : "readOnly")}</p></Panel>
      : done ? <Finished done={done} onAnother={restart} />
      : <>
        <Panel title={t("choose")}>
          <div className="reader-file">
            <label htmlFor={id}>{t("file")}</label>
            <input key={attempt} id={id} type="file" className="field" accept=".pdf,.docx" aria-describedby={`${id}-help`} disabled={read.isPending} onChange={(e) => choose(e.target.files?.[0] ?? null)} />
            <p id={`${id}-help`} className="text-sm text-muted">{t("fileHelp", { size: fileSize(locale, MAX_DOCUMENT_BYTES) })}</p>
          </div>
          {refused ? <ErrorMessage error={refused} /> : null}
          {read.isPending ? <Loading label={t("reading")} /> : null}
          {read.isError ? <><ErrorMessage error={read.error} />
            <div className="form-actions"><button type="button" className="dashboard-button" onClick={() => { if (read.variables) read.mutate(read.variables); }}>{t("retry")}</button></div></> : null}
        </Panel>
        {file && seen && !read.isPending ? <Read key={`${seen.sha256}:${seen.kind}`} org={org} seen={seen} supplierId={supplierId}
          onKind={(kind) => read.mutate({ file, kind })} onDone={setDone} /> : null}
      </>}
  </div>;
}

function Finished({ done, onAnother }: { done: Done; onAnother: () => void }) {
  const t = useTranslations("documentReader");
  const box = useRef<HTMLParagraphElement>(null);
  useEffect(() => { box.current?.focus(); }, []);
  return <Panel title={t("doneTitle")}>
    <p ref={box} tabIndex={-1} role="status">{done.text}</p>
    <div className="form-actions"><Link className="button-primary" href={done.href}>{done.label}</Link>
      <button type="button" className="dashboard-button" onClick={onAnother}>{t("another")}</button></div>
  </Panel>;
}

/** What it looks like and how much was found; then the form of the register it belongs to. */
function Read({ org, seen, supplierId, onKind, onDone }: {
  org: Membership; seen: DocumentReading; supplierId: string | undefined; onKind: (kind: DocumentKind) => void; onDone: (done: Done) => void;
}) {
  const t = useTranslations("documentReader");
  const locale = useLocale();
  const id = useId();
  const box = useRef<HTMLDivElement>(null);
  useEffect(() => { box.current?.focus(); }, []);
  const names = seen.kind === "policy" ? ["title", "version", "approver", "approved_on"] as const
    : seen.kind === "contract" ? ["title", "party", "scope", "starts_on", "expires_on"] as const
    : ["title", "party", "issuer", "scope", "starts_on", "expires_on"] as const;
  const found = names.filter((n) => seen.fields[n].value).length;
  return <>
    <Panel title={t("seenTitle")}>
      <div ref={box} tabIndex={-1} className="reader-seen">
        <p role="status">{seen.kind ? t(`found.${seen.kind}`, { found, total: names.length }) : t("unknownKind")}</p>
        {seen.pages > seen.pages_read && seen.pages_read > 0 ? <p>{t("partial", { read: seen.pages_read, pages: seen.pages })}</p> : seen.truncated ? <p>{t("truncated")}</p> : null}
        <div role="group" aria-labelledby={id} className="reader-kinds"><span id={id} className="text-sm">{t(seen.kind ? "otherKind" : "chooseKind")}</span>
          {KINDS.filter((k) => k !== seen.kind).map((k) => <button key={k} type="button" className="dashboard-button" onClick={() => onKind(k)}>{t(`kinds.${k}`)}</button>)}</div>
        {seen.control ? <p className="text-sm text-muted">{t("measure", { control: locale === "es" ? seen.control.title_es : seen.control.title_en })}</p> : null}
        {seen.ours ? <p>{t("ours", { name: org.organization_name })}</p> : null}
      </div>
    </Panel>
    {seen.kind === "policy" ? canReviewControls(org.role) ? <PolicyForm org={org} seen={seen} onDone={onDone} /> : <Panel><p>{t("adminsOnly")}</p></Panel>
      : seen.kind ? <SupplierDocumentForm org={org} seen={seen} kind={seen.kind} chosenId={supplierId} onDone={onDone} /> : null}
  </>;
}

function useQuote() {
  const t = useTranslations("documentReader");
  return (from: { page: number | null; quote: string }) => from.page ? t("onPage", { page: from.page, quote: from.quote }) : t("inText", { quote: from.quote });
}

/** A field with what the document says under it: the words, several values to choose from, or that it was not found. */
function Proposed({ label, finding, type = "text", name, value, onChange, required, maxLength, min, max, wide }: {
  label: string; finding: Finding; type?: "text" | "date"; name: string; value: string; onChange: (value: string) => void;
  required?: boolean; maxLength?: number; min?: string; max?: string; wide?: boolean;
}) {
  const t = useTranslations("documentReader");
  const format = useFormatter();
  const quote = useQuote();
  const id = useId();
  const shown = (c: Candidate) => type === "date" ? format.dateTime(new Date(`${c.value}T00:00:00Z`), { dateStyle: "medium", timeZone: "UTC" }) : c.value;
  const source = finding.value;
  return <div className={wide ? "reader-field routine-form-wide" : "reader-field"}>
    <label htmlFor={id}>{label}</label>
    <input id={id} name={name} type={type} required={required} maxLength={maxLength} min={min} max={max} value={value} aria-describedby={`${id}-source`} onChange={(e) => onChange(e.target.value)} />
    <span id={`${id}-source`} className="reader-source text-sm text-muted">
      {source ? value === source.value ? source.basis === "calculated" ? t("calculated", { source: quote(source) }) : quote(source) : t("edited", { value: shown(source) })
        : finding.options.length > 0 ? t("several") : t("notFound")}
    </span>
    {finding.options.length > 0 ? <ul className="reader-options">{finding.options.map((c) => <li key={c.value}>
      <button type="button" className="dashboard-button" aria-pressed={value === c.value} onClick={() => onChange(c.value)}>{shown(c)}</button>
      <span className="text-sm text-muted">{quote(c)}</span></li>)}</ul> : null}
  </div>;
}

/** The values of the form, which start as what the document says. */
function useProposals<K extends keyof DocumentReading["fields"]>(seen: DocumentReading, names: readonly K[]) {
  const [values, setValues] = useState(() => Object.fromEntries(names.map((n) => [n, seen.fields[n].value?.value ?? ""])) as Record<K, string>);
  const field = (name: K) => ({ name, finding: seen.fields[name], value: values[name], onChange: (value: string) => setValues((v) => ({ ...v, [name]: value })) });
  return { values, field };
}

/** Runs a confirmation. The mutation shows its own error, and sends a double click once (issue 667). */
async function confirming(work: () => unknown) {
  try { await work(); } catch { /* shown under the form */ }
}

function SupplierDocumentForm({ org, seen, kind, chosenId, onDone }: {
  org: Membership; seen: DocumentReading; kind: "certificate" | "contract"; chosenId: string | undefined; onDone: (done: Done) => void;
}) {
  const t = useTranslations("documentReader");
  const s = useTranslations("routines.suppliers");
  const orgId = org.organization_id;
  const suppliers = useSuppliers(orgId);
  const create = useCreateSupplier(orgId);
  const [supplier, setSupplier] = useState(chosenId ?? seen.supplier?.id ?? "");
  const [adding, setAdding] = useState(false);
  const id = useId();
  // The document may name several companies and not say which one is the supplier.
  const [named, setNamed] = useState<Candidate | null>(null);
  const party = seen.fields.party.value ?? named;
  const candidates = seen.fields.party.value ? [] : seen.fields.party.options;
  const quote = useQuote();
  if (suppliers.isPending) return <Panel><Loading label={s("loading")} /></Panel>;
  if (suppliers.isError) return <Panel><LoadError error={suppliers.error} onRetry={() => void suppliers.refetch()} /></Panel>;
  const active = suppliers.data.filter((x) => !x.ended_on);
  const chosen = active.find((x) => x.id === supplier);
  const other = chosenId && seen.supplier && seen.supplier.id !== chosenId && supplier === chosenId;
  const pick = (c: Candidate) => {
    const known = seen.party_suppliers[c.value]?.id ?? chosenId;
    setNamed(c);
    setSupplier(known ?? "");
    setAdding(!known);
  };
  return <>
    <Panel title={t("supplierTitle")} description={party && !candidates.length ? quote(party) : undefined}>
      <div className="reader-seen">
        {candidates.length > 0 ? <><p>{t("namesSeveral")}</p>
          <ul className="reader-options">{candidates.map((c) => <li key={c.value}>
            <button type="button" className="dashboard-button" aria-pressed={named === c} onClick={() => pick(c)}>{c.value}</button>
            <span className="text-sm text-muted">{quote(c)}</span></li>)}</ul></>
          : party ? <p>{t(seen.supplier ? "namesKnown" : chosen ? "names" : "namesUnknown", { name: party.value })}</p> : <p>{t("namesNobody")}</p>}
        {other ? <p>{t("anotherSupplier", { name: seen.supplier?.name ?? "" })}</p> : null}
        {active.length > 0 ? <span className="axis-select"><label htmlFor={id}>{s("supplier")}</label>
          <select id={id} value={chosen ? supplier : ""} onChange={(e) => { setSupplier(e.target.value); setAdding(false); }}>
            <option value="" disabled>{s("choose")}</option>
            {active.map((x) => <option key={x.id} value={x.id}>{x.name}</option>)}
          </select></span> : null}
        {!adding ? <div><button type="button" className="dashboard-button" onClick={() => setAdding(true)}>{t("newSupplier")}</button></div> : null}
      </div>
      {adding ? <SupplierForm key={party?.value} initialName={party?.value} pending={create.isPending} error={create.error} submitLabel={s("add")}
        onSubmit={(body) => create.mutate(body, { onSuccess: (made) => { setSupplier(made.id); setAdding(false); } })}
        cancel={<button type="button" className="dashboard-button" onClick={() => { create.reset(); setAdding(false); }}>{s("cancel")}</button>} /> : null}
    </Panel>
    {/* Hidden and not removed, so that a cancelled new supplier loses no correction. */}
    {chosen ? <div hidden={adding}><DocumentForm orgId={orgId} supplierId={chosen.id} supplierName={chosen.name} seen={seen} kind={kind} onDone={onDone} /></div> : null}
  </>;
}

function DocumentForm({ orgId, supplierId, supplierName, seen, kind, onDone }: {
  orgId: string; supplierId: string; supplierName: string; seen: DocumentReading; kind: "certificate" | "contract"; onDone: (done: Done) => void;
}) {
  const t = useTranslations("documentReader");
  const s = useTranslations("routines.suppliers");
  const add = useAddSupplierDocument(orgId, supplierId);
  const held = useSupplier(orgId, supplierId);
  const quote = useQuote();
  const id = useId();
  const { values, field } = useProposals(seen, ["title", "issuer", "scope", "starts_on", "expires_on"]);
  const current = held.data?.documents.filter((d) => d.kind === kind && !d.withdrawn_at) ?? [];
  const terms = new Map(seen.terms.map((x) => [x.term, x]));
  const submit = (e: FormEvent<HTMLFormElement>) => {
    e.preventDefault();
    const data = new FormData(e.currentTarget);
    const text = (name: string) => String(data.get(name) ?? "");
    void confirming(async () => {
      await add.mutateAsync({
        kind, title: values.title, scope: values.scope, issuer: kind === "certificate" ? values.issuer : "", location_url: text("location_url") || null,
        starts_on: values.starts_on, expires_on: values.expires_on || null, terms: data.getAll("terms") as SupplierDocumentInput["terms"], replaces: text("replaces") || null,
      });
      onDone({ text: t("added", { title: values.title, supplier: supplierName }), href: orgSupplier(orgId, supplierId), label: t("openSupplier", { supplier: supplierName }) });
    });
  };
  return <Panel title={t(`review.${kind}`)} description={t("reviewHelp")}>
    <form onSubmit={submit} className="routine-form">
      <Proposed {...field("title")} label={s("documentTitle")} required maxLength={200} wide />
      <Proposed {...field("starts_on")} label={s("startsOn")} type="date" required />
      <Proposed {...field("expires_on")} label={s("expiresOn")} type="date" min={values.starts_on || undefined} />
      {kind === "certificate" ? <Proposed {...field("issuer")} label={s("issuer")} maxLength={200} /> : null}
      <Proposed {...field("scope")} label={s("scope")} maxLength={1000} wide />
      {kind === "contract" ? <fieldset className="routine-form-wide" aria-describedby={`${id}-terms`}><legend>{s("termsLegend")}</legend>
        <p id={`${id}-terms`} className="text-sm text-muted">{t("termsHelp", { count: terms.size })}</p>
        <ul className="reader-terms">{TERMS.map((k) => {
          const from = terms.get(k);
          return <li key={k}><span className="checkbox-row"><input id={`${id}-${k}`} name="terms" value={k} type="checkbox" defaultChecked={from !== undefined} aria-describedby={from ? `${id}-${k}-source` : undefined} /><label htmlFor={`${id}-${k}`}>{s(`termLabels.${k}`)}</label></span>
            {from ? <span id={`${id}-${k}-source`} className="reader-source text-sm text-muted">{quote(from)}</span> : null}</li>;
        })}</ul>
      </fieldset> : null}
      <span><label htmlFor={`${id}-url`}>{s("location")}</label><input id={`${id}-url`} name="location_url" type="url" pattern="https://.+" maxLength={2000} /></span>
      {current.length > 0 ? <span><label htmlFor={`${id}-replaces`}>{s("replaces")}</label>
        <select id={`${id}-replaces`} name="replaces" defaultValue=""><option value="">{s("replacesNone")}</option>{current.map((d) => <option key={d.id} value={d.id}>{d.title}</option>)}</select></span> : null}
      <div className="form-actions"><button type="submit" className="button-primary" disabled={add.isPending}>{t("confirmSupplier", { supplier: supplierName })}</button></div>
      {add.isError ? <ErrorMessage error={add.error} /> : null}
    </form>
  </Panel>;
}

const plain = (text: string) => text.normalize("NFD").replace(/\p{M}/gu, "").toLowerCase().trim();

function PolicyForm({ org, seen, onDone }: { org: Membership; seen: DocumentReading; onDone: (done: Done) => void }) {
  const t = useTranslations("documentReader");
  const p = useTranslations("routines.policies");
  const orgId = org.organization_id;
  const list = usePolicies(orgId);
  const create = useCreatePolicy(orgId);
  const approve = useApprovePolicy(orgId);
  const id = useId();
  const { values, field } = useProposals(seen, ["title", "version", "approver", "approved_on"]);
  const [picked, setPicked] = useState<string | null>(null);
  if (list.isPending) return <Panel><Loading label={p("loading")} /></Panel>;
  if (list.isError) return <Panel><LoadError error={list.error} onRetry={() => void list.refetch()} /></Panel>;
  // A policy written in Atesta is approved on its page, where its text can be read (written-policies spec).
  const linked = list.data.filter((x) => !x.text_number && x.location_url);
  const matches = (x: Policy) => plain(x.title) === plain(seen.fields.title.value?.value ?? "");
  const same = linked.filter(matches);
  const written = list.data.find((x) => !linked.includes(x) && matches(x));
  const policyId = picked ?? (same.length === 1 ? same[0]!.id : "");
  const pending = create.isPending || approve.isPending;
  const submit = (e: FormEvent<HTMLFormElement>) => {
    e.preventDefault();
    const data = new FormData(e.currentTarget);
    void confirming(async () => {
      let target = policyId;
      if (!target) {
        const made = await create.mutateAsync({ title: values.title, location_url: String(data.get("location_url") ?? ""), locale: "es", review_months: Number(data.get("review_months") ?? 12) });
        target = made.id;
        setPicked(made.id); // a second try approves this one instead of adding it again
      }
      await approve.mutateAsync({ policyId: target, body: { version: values.version, approver_name: values.approver, approved_on: values.approved_on, sha256: seen.sha256 } });
      onDone({ text: t("approved", { version: values.version, title: list.data.find((x) => x.id === target)?.title ?? values.title }), href: orgPolicies(orgId), label: t("openPolicies") });
    });
  };
  return <Panel title={t("review.policy")} description={t("reviewHelp")}>
    <form onSubmit={submit} className="routine-form">
      {written ? <p className="routine-form-wide">{t("writtenHere", { title: written.title })} <Link className="text-link underline" href={orgPolicy(orgId, written.id)}>{t("openPolicy")}</Link></p> : null}
      {linked.length > 0 ? <span className="routine-form-wide"><label htmlFor={`${id}-policy`}>{t("whichPolicy")}</label>
        <select id={`${id}-policy`} value={policyId} onChange={(e) => setPicked(e.target.value)}>
          <option value="">{t("newPolicy")}</option>{linked.map((x) => <option key={x.id} value={x.id}>{x.title}</option>)}
        </select></span> : null}
      {policyId ? null : <>
        <Proposed {...field("title")} label={p("policyTitle")} required maxLength={200} wide />
        <span><label htmlFor={`${id}-url`}>{p("location")}</label><input id={`${id}-url`} name="location_url" type="url" required pattern="https://.+" maxLength={2000} /></span>
        <span><label htmlFor={`${id}-months`}>{p("reviewMonths")}</label><input id={`${id}-months`} name="review_months" type="number" min={1} max={36} required defaultValue={12} /></span>
      </>}
      <Proposed {...field("version")} label={p("version")} required maxLength={50} />
      <Proposed {...field("approver")} label={p("approver")} required maxLength={200} />
      <Proposed {...field("approved_on")} label={p("approvedOn")} type="date" required />
      <p className="routine-form-wide text-sm text-muted">{t("hash", { hash: `${seen.sha256.slice(0, 16)}…` })}</p>
      <div className="form-actions"><button type="submit" className="button-primary" disabled={pending}>{t("confirmPolicy")}</button></div>
      {create.isError ? <ErrorMessage error={create.error} /> : approve.isError ? <ErrorMessage error={approve.error} /> : null}
    </form>
  </Panel>;
}

/** The link to the reader, for a page's header or a panel. */
export function ReadDocumentLink({ href, children }: { href: string; children: ReactNode }) {
  return <Link className="dashboard-button" href={href}>{children}</Link>;
}
