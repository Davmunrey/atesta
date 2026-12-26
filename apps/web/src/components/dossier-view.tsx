"use client";

import { useFormatter, useLocale, useTranslations } from "next-intl";
import { Fragment, type ReactNode, useEffect, useId, useRef, useState } from "react";
import { type Dossier, type Months, PERIODS, useDossier } from "@/lib/api/dossier";
import { type EvidenceGroup, doubts, evidenceGroups, hasRow, useDossierDocument, useDossierText } from "@/lib/dossier-document";
import { type Membership, orgFramework, orgFrameworks, orgHome } from "@/lib/org";
import { AskQuestion } from "./audit-questions";
import { ControlRecord } from "./control-record";
import { DownloadDocument } from "./download-document";
import { useBrand } from "@/lib/api/brand";
import { usePageShown } from "@/lib/late-answers";
import { PreparedWith } from "./brand";
import { ExpectedEvidence } from "./expected-evidence";
import { AssessmentState } from "./measure-sheet";
import { InLanguage, LanguageSelect, type OutgoingLanguage } from "./outgoing";
import { SectionTitle } from "./section-title";
import { useOpenToPrint } from "./use-open-to-print";
import { VerifiableCopies } from "./verifiable-copies";
import { Icon } from "@atesta/ui/icons";
import { LoadError, Loading, PageHeader } from "@atesta/ui/page-frame";

type Requirement = Dossier["requirements"][number];

/** The sections in the page's order: the index and the headings read the same list. */
const SECTIONS = ["summary", "applicability", "evidence", "samples", "routines", "closing"] as const;
type Section = (typeof SECTIONS)[number];
const EXTRACT: readonly Section[] = ["summary", "applicability", "closing"];
const sectionId = (s: Section) => `dossier-${s}`;
const measureId = (code: string) => `dossier-measure-${code}`;

/** The auditor dossier (auditor-dossier spec): one printable document per framework, in the organization's
 *  language or in the other one (english-only spec). */
export function DossierView({ org, frameworkKey }: { org: Membership; frameworkKey: string }) {
  const t = useTranslations("dossier");
  const brand = useBrand(org.organization_id); // the cover carries it, so printing waits for it
  const [months, setMonths] = useState<Months>(12);
  const query = useDossier(org.organization_id, frameworkKey, months);
  const o = useTranslations("outgoing");
  const [chosen, setChosen] = useState<OutgoingLanguage | null>(null);
  const language = chosen ?? org.organization_locale ?? "en";
  const crumbs = [
    { label: org.organization_name, href: orgHome(org.organization_id) },
    { label: t("frameworks"), href: orgFrameworks(org.organization_id) },
  ];
  if (query.isPending) return <><PageHeader crumbs={crumbs} title={t("title")} /><Loading label={t("loading")} /></>;
  if (query.isError) return <><PageHeader crumbs={crumbs} title={t("title")} /><LoadError error={query.error} onRetry={() => void query.refetch()} /></>;
  const d = query.data;
  return <DossierDocument d={d} language={language} organization={org.organization_name} prepared={<PreparedWith orgId={org.organization_id} />}
    ask={org.role === "auditor" ? (code) => <AskQuestion orgId={org.organization_id} frameworkKey={frameworkKey} code={code} /> : undefined}
    toolbar={<div className="dossier-toolbar">
      <PageHeader crumbs={[...crumbs, { label: d.framework_name, href: orgFramework(org.organization_id, frameworkKey) }, { label: t("title") }]}
        title={t("title")} help={t("intro")}
        actions={<><LanguageSelect label={o("document")} value={language} onChange={setChosen} />
          <PeriodSelect value={months} onChange={setMonths} />
          <button type="button" className="button-primary" onClick={() => window.print()} disabled={brand.isPending || query.isPlaceholderData}>{t("print")}</button>
          <InLanguage language={language}><DownloadDossier d={d} org={org} waiting={query.isPlaceholderData} /></InLanguage>
          <VerifiableCopies org={org} language={language} frameworkKey={frameworkKey} frameworkName={d.framework_name} months={months} /></>} />
    </div>} />;
}

/** How far back the readings of the automated controls go (auditor-package spec). */
function PeriodSelect({ value, onChange }: { value: Months; onChange: (months: Months) => void }) {
  const t = useTranslations("dossier");
  const id = useId();
  return <span className="document-language"><label htmlFor={id}>{t("periodChoice")}</label>
    <select id={id} className="field" value={value} onChange={(e) => onChange(PERIODS.find((m) => String(m) === e.target.value) ?? 12)}>
      {PERIODS.map((m) => <option key={m} value={m}>{t("lastMonths", { months: m })}</option>)}</select></span>;
}

/** The file is written in the document's language, and its button stays in Grulla's. */
function DownloadDossier({ d, org, waiting }: { d: Dossier; org: Membership; waiting: boolean }) {
  const describe = useDossierDocument();
  return <InLanguage language="en"><DownloadDocument orgId={org.organization_id} waiting={waiting} describe={() => describe(d, org.organization_name)} /></InLanguage>;
}

/** The part of a dossier that a verifiable copy of the statement of applicability holds. */
export type DossierExtract = Pick<Dossier, "framework_key" | "framework_name" | "framework_version" | "framework_status" | "catalog_version" | "generated_at" | "applicability"> & { summary: Pick<Dossier["summary"], "counts"> };
const isWhole = (d: Dossier | DossierExtract): d is Dossier => "requirements" in d;

/** The document itself, for its page and for whoever checks a copy of it without an account
 *  (verifiable-dossier spec). A field read here for the first time also goes in the API's list, `SHOWN`. */
export function DossierDocument({ d, language, organization, prepared, ask, toolbar, fingerprint }: {
  d: Dossier | DossierExtract; language: OutgoingLanguage; organization: string; prepared: ReactNode; ask?: (code: string) => ReactNode; toolbar?: ReactNode; fingerprint?: ReactNode;
}) {
  const groups = isWhole(d) ? evidenceGroups(d, language === "en") : [];
  return <div className="dossier">
    {toolbar}
    <InLanguage language={language}><div className="dossier-body" lang={language}>
      <Index groups={groups} sections={!isWhole(d) ? EXTRACT : d.samples?.length ? SECTIONS : SECTIONS.filter((s) => s !== "samples")} />
      <div className="dossier-pages">
        <Cover d={d} organization={organization} prepared={prepared} />
        {isWhole(d) ? <Summary d={d} /> : <Counts d={d} />}
        <Applicability d={d} linked={new Set(groups.flatMap((g) => g.requirements.map((r) => r.code)))} />
        {isWhole(d) ? <><Evidence groups={groups} period={d.period} ask={ask} /><Samples d={d} /><Routines d={d} /></> : null}
        <Closing d={d} fingerprint={fingerprint} />
      </div>
    </div></InLanguage>
  </div>;
}

/** The contents (issue 636): where it fits beside the document it stays in view; otherwise it waits
 *  folded behind its button, so the document comes first; on paper it is the first page's list. */
function Index({ groups, sections }: { groups: EvidenceGroup[]; sections: readonly Section[] }) {
  const t = useTranslations("dossier");
  const [open, setOpen] = useState(false);
  const list = useId();
  return <nav className="dossier-index" aria-labelledby="dossier-index" data-open={open || undefined}><h2 id="dossier-index">{t("index")}</h2>
    <button type="button" className="dashboard-button dossier-index-button" aria-expanded={open} aria-controls={list} onClick={() => setOpen(!open)}>{t(open ? "hideIndex" : "showIndex")}</button>
    <ol id={list}>{sections.map((s) => <li key={s}><a href={`#${sectionId(s)}`}>{t(s)}</a>
      {s === "evidence" && groups.length > 1 ? <ol>{groups.map((g) => <li key={g.id}><a href={`#${g.id}`} lang={g.lang}>{g.title}</a></li>)}</ol> : null}
    </li>)}</ol></nav>;
}

function Cover({ d, organization, prepared }: { d: Dossier | DossierExtract; organization: string; prepared: ReactNode }) {
  const t = useTranslations("dossier");
  const format = useFormatter();
  const text = useDossierText();
  return <section className="dossier-section dossier-cover" aria-labelledby="dossier-cover">
    <h2 id="dossier-cover" className="page-title">{d.framework_name}</h2>
    <dl className="dossier-facts">
      <div><dt>{t("organization")}</dt><dd>{organization}</dd></div>
      <div><dt>{t("generated")}</dt><dd>{format.dateTime(new Date(d.generated_at), { dateStyle: "long", timeStyle: "short" })}</dd></div>
      {isWhole(d) && d.period ? <div><dt>{t("period")}</dt><dd>{t("periodDates", { since: text.day(d.period.since, "long"), until: text.day(d.generated_at, "long") })}</dd></div> : null}
    </dl>
    {prepared}
    {isWhole(d) ? null : <p className="notice">{t("extract")}</p>}
    {d.framework_status === "draft" ? <p className="notice">{t("notValidated")}</p> : null}
    <p className="notice">{t("notCertification")}</p>
  </section>;
}

/** The figures, and in an extract nothing else. */
function Counts({ d, children }: { d: Dossier | DossierExtract; children?: ReactNode }) {
  const t = useTranslations("dossier");
  const text = useDossierText();
  const format = useFormatter();
  const { counts } = d.summary;
  return <section className="dossier-section" aria-labelledby={sectionId("summary")}>
    <SectionTitle id={sectionId("summary")} title={t("summary")} help={t("summaryHelp")} />
    {counts ? <dl className="dossier-counts">{text.counts(counts).map(([label, n]) =>
      <div key={label}><dt>{label}</dt><dd className="tabular-nums">{format.number(n)}</dd></div>)}</dl> : <p>{t("noRequirements")}</p>}
    {children}
  </section>;
}

function Summary({ d }: { d: Dossier }) {
  const t = useTranslations("dossier");
  const text = useDossierText();
  const { review, corrective_actions, routines } = d.summary;
  const pending = text.pending(routines);
  const overlap = text.overlap(d.summary);
  const support = text.support(d);
  const period = text.period(d);
  return <Counts d={d}>
    {support ? <p>{support}</p> : null}
    {period ? <p>{period}</p> : null}
    <h3>{t("review")}</h3>
    {review ? <p>{t("reviewBy", { name: review.reviewer_name, role: review.reviewer_role, date: text.day(review.reviewed_on, "long") })}<span className="block">{review.conclusions}</span>{overlap ? <span className="block">{overlap}</span> : null}</p>
      : <p className="text-muted">{t("noReview")}</p>}
    {corrective_actions.length > 0 ? <>
      <h3>{t("correctiveActions")}</h3>
      <ul className="dossier-list">{corrective_actions.map((a) => <li key={a.id}>{text.action(a).join(" · ")}
        {a.status !== "open" && a.history[0] ? <span className="block">{a.history[0].note}</span> : null}</li>)}</ul></> : null}
    <h3>{t("routinesState")}</h3>
    {pending.length === 0 ? <p>{t("routinesClear")}</p> : <ul className="dossier-list">{pending.map((p) => <li key={p}>{p}</li>)}</ul>}
  </Counts>;
}

function Applicability({ d, linked }: { d: Dossier | DossierExtract; linked: Set<string> }) {
  const t = useTranslations("dossier");
  // A phone shows one short entry per measure; the decision and its reason are one press away for all.
  const [full, setFull] = useState(false);
  return <section className="dossier-section dossier-soa" data-full={full || undefined} aria-labelledby={sectionId("applicability")}>
    <h2 id={sectionId("applicability")}>{t("applicability")}</h2>
    <button type="button" className="dashboard-button dossier-narrow" aria-expanded={full} onClick={() => setFull(!full)}>{t(full ? "hideReasons" : "showReasons")}</button>
    <div className="table-region" role="group" aria-label={t("applicability")} tabIndex={0}><table className="w-full text-left">
      <thead><tr><th scope="col">{t("code")}</th><th scope="col">{t("measure")}</th><th scope="col">{t("decision")}</th><th scope="col">{t("implementation")}</th><th scope="col">{t("justification")}</th></tr></thead>
      <tbody>{d.applicability.map((row) => <tr key={row.code}>
        <td data-label={t("code")} className="font-mono">{linked.has(row.code) ? <MeasureLink code={row.code} label={t("openEvidence", { code: row.code })} /> : row.code}</td>
        <td data-label={t("measure")} lang="es">{row.title_es}</td>
        <td data-label={t("decision")}>{t(`decisions.${row.decision}`)}</td>
        <td data-label={t("implementation")}><AssessmentState state={row.decision === "not_applicable" ? "not_applicable" : row.implementation ?? "pending"} /></td>
        <td data-label={t("justification")}>{row.justification}</td>
      </tr>)}</tbody>
    </table></div>
  </section>;
}

/** A link to a measure opens its row; the browser then scrolls to it. */
function reveal(code: string) {
  const row = document.getElementById(measureId(code));
  if (row instanceof HTMLDetailsElement) row.open = true;
  return row;
}

export function MeasureLink({ code, label }: { code: string; label?: string }) {
  return <a href={`#${measureId(code)}`} className="text-link underline" aria-label={label} onClick={() => reveal(code)}>{code}</a>;
}

/** One closed row per measure, and first the ones an auditor asks about: implemented with no evidence, or against their own review. */
function Evidence({ groups, period, ask }: { groups: EvidenceGroup[]; period: Dossier["period"]; ask?: (code: string) => ReactNode }) {
  const t = useTranslations("dossier");
  const section = useRef<HTMLElement>(null);
  const shown = usePageShown();
  const [all, setAll] = useState(false);
  const doubted = doubts(groups.flatMap((g) => g.requirements));
  useEffect(() => { // the document arrives after the page, so the browser cannot follow the address by itself
    if (!shown) return;
    const prefix = `#${measureId("")}`;
    if (window.location.hash.startsWith(prefix)) reveal(decodeURIComponent(window.location.hash.slice(prefix.length)))?.scrollIntoView({ block: "start" });
  }, [shown]);
  const toggle = () => {
    for (const row of section.current!.querySelectorAll<HTMLDetailsElement>(".dossier-requirement")) row.open = !all;
    setAll(!all);
  };
  return <section ref={section} className="dossier-section" aria-labelledby={sectionId("evidence")}>
    <SectionTitle id={sectionId("evidence")} title={t("evidence")} help={t("evidenceHelp")} />
    {doubted.map((x) => <p key={x.kind} className="notice dossier-missing"><strong>{t(x.kind, { count: x.requirements.length })}</strong> {x.requirements.map((r) => <MeasureLink key={r.code} code={r.code} />)}</p>)}
    {groups.length > 0 ? <button type="button" className="dashboard-button dossier-open-all" aria-expanded={all} onClick={toggle}>{t(all ? "closeAll" : "openAll")}</button> : null}
    {groups.map((g) => <section key={g.id} className="dossier-group" aria-labelledby={g.id}>
      <h3 id={g.id}><span lang={g.lang}>{g.title}</span>{g.title === g.prefix ? null : <> <span className="requirement-code">{g.prefix}</span></>}</h3>
      <div>{g.requirements.map((r) => <RequirementEvidence key={r.code} r={r} period={period} action={ask?.(r.code)} />)}</div>
    </section>)}
  </section>;
}

function RequirementEvidence({ r, period, action }: { r: Requirement; period: Dossier["period"]; action?: ReactNode }) {
  const text = useDossierText();
  const translated = useLocale() !== "es" && r.title_en;
  const row = useRef<HTMLDetailsElement>(null);
  const assessed = text.assessed(r);
  useOpenToPrint(row);
  return <details ref={row} id={measureId(r.code)} className="dossier-requirement">
    <summary><h4><span className="font-mono">{r.code}</span> <span lang={translated ? undefined : "es"}>{text.title(r)}</span></h4>
      <span className="dossier-pieces">{text.pieces(r)}</span><Icon name="chevron" size={16} /></summary>
    {assessed ? <p className="text-sm">{assessed}</p> : null}
    {r.expected_evidence ? <ExpectedEvidence evidence={r.expected_evidence} variant="print" /> : null}
    {r.controls.map((c) => <ControlRecord key={c.key} c={c} period={period} />)}
    {action ? <InLanguage language="en"><div lang="en">{action}</div></InLanguage> : null}
  </details>;
}

/** What an external auditor asked for, and what they concluded on each measure (issue 825); nothing without a sample. */
function Samples({ d }: { d: Dossier }) {
  const t = useTranslations("dossier");
  const samples = useDossierText().samples(d);
  const linked = new Set(d.requirements.filter(hasRow).map((r) => r.code));
  return samples.length === 0 ? null : <section className="dossier-section" aria-labelledby={sectionId("samples")}>
    <SectionTitle id={sectionId("samples")} title={t("samples")} help={t("samplesHelp")} />
    {samples.map((s) => <div key={s.id}><h3>{s.title}</h3>
      <p className="text-sm text-muted">{s.how}</p>
      <ul className="dossier-list">{s.states.map((x) => <li key={x.state}><strong>{x.text}</strong>: {x.codes.map((code, i) => <Fragment key={code}>{i > 0 ? ", " : ""}{linked.has(code) ? <MeasureLink code={code} /> : code}</Fragment>)}</li>)}</ul></div>)}
  </section>;
}

function Routines({ d }: { d: Dossier }) {
  const t = useTranslations("dossier");
  const text = useDossierText();
  return <section className="dossier-section" aria-labelledby={sectionId("routines")}>
    <h2 id={sectionId("routines")}>{t("routines")}</h2>
    {text.records(d.routines, d.generated_at).map(({ heading, none, entries }) => <div key={heading}>
      <h3>{heading}</h3>
      {entries.length === 0 ? <p className="text-muted">{none}</p>
        : <ul className="dossier-list">{entries.map(({ id, entry: [title, detail] }) => <li key={id}><strong>{title}</strong>: <span className="typed-lines">{detail}</span></li>)}</ul>}
    </div>)}
  </section>;
}

/** What identifies the document and who signs it, after what it says (issue 636). */
function Closing({ d, fingerprint }: { d: Dossier | DossierExtract; fingerprint?: ReactNode }) {
  const t = useTranslations("dossier");
  return <section className="dossier-section" aria-labelledby={sectionId("closing")}>
    <h2 id={sectionId("closing")}>{t("closing")}</h2>
    <dl className="dossier-facts">
      <div><dt>{t("version")}</dt><dd>{d.framework_version}</dd></div>
      <div><dt>{t("catalog")}</dt><dd className="font-mono break-all">{d.catalog_version ?? "—"}</dd></div>
      {fingerprint}
    </dl>
    <div className="dossier-signature" role="group" aria-label={t("signature")}>
      {(["name", "role", "date", "sign"] as const).map((k) => <p key={k}><span>{t(`signer.${k}`)}</span><span className="dossier-line" /></p>)}
    </div>
  </section>;
}
