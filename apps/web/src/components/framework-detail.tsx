"use client";

import Link from "next/link";
import { useFormatter, useLocale, useTranslations } from "next-intl";
import { type ReactNode, useEffect, useId, useRef, useState } from "react";
import { useFrameworkDetail } from "@/lib/api/hooks";
import { percent } from "@atesta/ui/format";
import { groupByPrefix, orderGroups, toConfirm, useCrosswalks, useRegister, type Crosswalk, type Register } from "@/lib/api/register-hooks";
import type { components } from "@/lib/api/schema";
import { usePageShown } from "@/lib/late-answers";
import { ASSESS_HASH, ASSIGN_HASH, EVIDENCE_HASH, GROUP_HASH, orgForm, orgFramework, orgFrameworks, orgHome, orgIncidents } from "@/lib/org";
import { LoadError, Loading, PageHeader, Panel } from "@atesta/ui/page-frame";
import { type Role, canAssess, canReviewControls, isContributor } from "@/lib/permissions";
import { MeasureQuestions } from "./audit-questions";
import { BulkAssign } from "./bulk-assign";
import { CatalogPreparation, PreparationGuides, RequirementGuidance } from "./catalog-preparation";
import { CrosswalkFilters, CrosswalkRow, matchesCrosswalk, type CrosswalkFilter } from "./crosswalk";
import { ExpectedEvidence } from "./expected-evidence";
import { CatalogReference as Reference } from "./catalog-reference";
import { ControlReview } from "./control-review";
import { ControlEvidence, MeasureEvidence } from "./control-evidence";
import { Icon } from "@atesta/ui/icons";
import { HelpTip } from "@atesta/ui/overlay";
import { MeasureSheet } from "./measure-sheet";
import { NationalTransposition } from "./national-transposition";
import { OwnerInsights, ProgressInsights } from "./insights";
import { AssessmentBadge, AssessmentForm, SelfAssessmentPanel, UnsavedTag } from "./self-assessment";

// Recorded results carry an icon with their label, never colour alone (ui-polish spec).
const RESULT_ICON: Record<string, "done" | "missing" | "pending" | "notApplicable"> = { pass: "done", fail: "missing", manual: "pending", not_evaluated: "pending", not_applicable: "notApplicable" };

type Detail = components["schemas"]["FrameworkDetail"];
type Requirement = components["schemas"]["RequirementDetail"];
/** Past this many measures the register folds by group (register-groups spec). */
const FOLD_ABOVE = 20;
const statuses = ["fail", "manual", "not_evaluated", "pass", "not_applicable"] as const;
type Filter = "all" | typeof statuses[number];

/** role is a UI hint only: it hides the forms a role cannot use. The API decides. */
export function FrameworkDetailView({ orgId, frameworkKey, role = "member", userId = "", orgName = "", measure }: { orgId: string; frameworkKey: string; measure?: string; role?: Role; userId?: string; orgName?: string }) {
  const c = useTranslations("console");
  const t = useTranslations("framework");
  const p = useTranslations("preparation");
  const dashboard = useTranslations("dashboard");
  const format = useFormatter();
  const locale = useLocale();
  const query = useFrameworkDetail(orgId, frameworkKey);
  const registerQuery = useRegister(orgId, frameworkKey);
  // A framework with no register (404) or no requirements keeps the recorded-results view only.
  const register = registerQuery.data && registerQuery.data.items.length > 0 ? registerQuery.data : null;
  const crosswalks = useCrosswalks(orgId, frameworkKey, Boolean(register)).data ?? [];
  const canEdit = canReviewControls(role);
  const crumbs = [{ label: orgName || t("back"), href: orgHome(orgId) }, { label: c("frameworks"), href: orgFrameworks(orgId) }];
  const single = measure === undefined ? undefined : query.data?.requirements.find((r) => r.code === measure);
  if (query.data && single) {
    const all = orgFramework(orgId, frameworkKey);
    const item = register?.items.find((i) => i.code === single.code);
    return <section className="framework-page">
      <PageHeader crumbs={[...crumbs, { label: query.data.name, href: all }, { label: single.code }]} title={<span lang={spanishOnly(single) ? "es" : undefined}>{titleOf(single) ?? t("measureTitle", { code: single.code })}</span>}
        description={<span className="measure-facts"><span className="requirement-code">{single.code}</span>{registerQuery.isPending ? null : <MeasureState requirement={single} item={item} recorded={Boolean(query.data.snapshot)} />}</span>}
        actions={<Link href={all} className="dashboard-button">{t("allMeasures", { count: query.data.requirements.length })}</Link>} />
      {query.data.status === "draft" ? <p className="text-sm text-muted">{t("notValidated")}</p> : null}
      {spanishOnly(single) ? <p className="text-sm text-muted">{t("officialSpanish")}</p> : null}
      {registerQuery.isPending ? <Loading label={t("loading")} /> : <section aria-label={single.code} className="requirement-register"><h2 className="sr-only">{t("measureTitle", { code: single.code })}</h2><div><RequirementRow requirement={single} initiallyOpen page item={item} crosswalks={crosswalks} recorded={Boolean(query.data.snapshot)}
        review={{ orgId, frameworkKey, canReview: canEdit, role, userId, scale: register?.maturity_scale }}
        mayAssess={item !== undefined && canAssess(role, item.assignment?.owner_user_id, userId)} /></div></section>}
    </section>;
  }
  // It starts again when the register arrives after the detail: which groups open depends on it.
  const requirements = query.data ? <RequirementRegister key={`${orgId}:${frameworkKey}:${register !== null}`} detail={query.data} register={register} crosswalks={crosswalks} review={{ orgId, frameworkKey, canReview: canEdit, role, userId, scale: register?.maturity_scale }} /> : null;
  return <section className="framework-page">
    {query.data ? null : <PageHeader crumbs={crumbs} title={c("frameworks")} />}
    {query.isPending ? <Loading label={t("loading")} />
      : query.isError ? <LoadError error={query.error} onRetry={() => void query.refetch()} />
      : <>
        <PageHeader crumbs={[...crumbs, { label: query.data.name }]} title={query.data.name} help={t("intro")}
          actions={query.data.snapshot ? <button className="dashboard-button" disabled={query.isFetching} onClick={() => void query.refetch()}>{dashboard(query.isFetching ? "refreshing" : "refresh")}</button> : null} />
        {query.data.development ? <p className="framework-environment">{t("development")}</p> : null}
        {query.data.status === "draft" ? <p className="text-sm text-muted">{t("notValidated")}</p> : null}
        {query.data.requirements.some((r) => !r.title_en && r.title_es) ? <p className="text-sm text-muted">{t("officialSpanish")}</p> : null}
        {query.data.snapshot ? <div className="framework-record">
          <p><strong>{t("recordedScore")}</strong> {query.data.snapshot.score === null ? dashboard("unscored") : percent(locale, query.data.snapshot.score)}</p>
          <p><time dateTime={query.data.snapshot.computed_at}>{format.dateTime(new Date(query.data.snapshot.computed_at), { dateStyle: "medium", timeStyle: "short" })}</time> · {dashboard("version", { version: query.data.snapshot.framework_version })} · {dashboard("organizationScope")}</p>
        </div> : register ? null : <p className="framework-notice">{t("unassessed")}</p>}
        {query.data.snapshot && !query.data.catalog_matches_snapshot ? <p className="framework-notice">{t("catalogChanged")}</p> : null}
        {register ? <SelfAssessmentPanel register={register} orgId={orgId} frameworkKey={frameworkKey} canEdit={canEdit} role={role} userId={userId} /> : null}
        {/* What the authority asks for has its own screen, so it stays in sight above the register. */}
        {query.data.form ? <Panel title={query.data.form.title_en} help={t("formHelp")}>
          <Link className="dashboard-button" href={orgForm(orgId, frameworkKey)}>{t(isContributor(role) ? "formOpen" : "formRead")}</Link>
        </Panel> : null}
        {query.data.reports ? <Panel title={t("reports")} help={t("reportsHelp")}>
          <ul className="report-names">{query.data.reports.reports.map((r) => <li key={r.title_es}>{r.title_en}</li>)}</ul>
          <Link className="dashboard-button" href={orgIncidents(orgId)}>{t("reportsOpen")}</Link>
        </Panel> : null}
        {/* The register is the work, so it follows the steps; figures and sources come after it (console-redesign spec). */}
        {register ? requirements : null}
        {register ? <div className="insights-grid">
          <ProgressInsights orgId={orgId} frameworkKey={frameworkKey} register={register} />
          <OwnerInsights orgId={orgId} register={register} showPeople={isContributor(role)} />
        </div> : null}
        {query.data.catalog_context ? register
          ? <details className="catalog-about"><summary>{t("aboutContent")}</summary>
            <CatalogPreparation context={query.data.catalog_context} requirements={query.data.requirements.length} controls={query.data.preparation_controls?.length ?? 0} coverage={query.data.coverage} license={query.data.license_notes} /></details>
          : <CatalogPreparation context={query.data.catalog_context} requirements={query.data.requirements.length} controls={query.data.preparation_controls?.length ?? 0} coverage={query.data.coverage} license={query.data.license_notes} /> : null}
        {query.data.transposition ? <NationalTransposition record={query.data.transposition} /> : null}
        {register ? null : requirements}
        {register && query.data.preparation_controls?.length
          ? <details className="catalog-about"><summary id="preparation-controls-heading">{p("controls")}</summary><PreparationGuides canRecord={isContributor(role)} orgId={orgId} controls={query.data.preparation_controls} folded /></details>
          : <PreparationGuides canRecord={isContributor(role)} orgId={orgId} controls={query.data.preparation_controls ?? []} />}
        <div className="framework-catalog"><h2>{t("catalogTitle")}</h2>
          <p>{t("catalogHelp")}</p><Reference value={query.data.source} />
          <details className="technical-details"><summary>{t("technicalDetails")}</summary>
            <p>{t("currentVersion", { version: query.data.version, catalog: query.data.catalog_version ?? t("unknownVersion") })}</p></details>
        </div>
      </>}
  </section>;
}

type ReviewContext = { orgId: string; frameworkKey: string; canReview: boolean; role?: Role; userId?: string; scale?: Register["maturity_scale"] };
const assessmentFilters = ["all", "pending", "applies", "implemented", "unevidenced", "not_applicable"] as const;
type AssessmentFilter = typeof assessmentFilters[number];
type Item = Register["items"][number];

function matchesAssessment(item: Item | undefined, filter: AssessmentFilter): boolean {
  const a = item?.assessment;
  if (filter === "all") return true;
  if (filter === "pending") return Boolean(item) && !a && !toConfirm(item!);
  if (filter === "not_applicable") return a?.applicability === "not_applicable";
  if (filter === "applies") return a?.applicability === "applies";
  const implemented = a?.applicability === "applies" && a.implementation === "implemented";
  return filter === "unevidenced" ? implemented && !item?.has_evidence : implemented;
}

function RequirementRegister({ detail, register, crosswalks, review }: { detail: Detail; register: Register | null; crosswalks: Crosswalk[]; review: ReviewContext }) {
  const t = useTranslations("framework");
  const r9 = useTranslations("register");
  const locale = useLocale();
  const searchId = useId();
  const [search, setSearch] = useState("");
  const [filter, setFilter] = useState<Filter>("all");
  const [assessment, setAssessment] = useState<AssessmentFilter>(() => window.location.hash === EVIDENCE_HASH ? "unevidenced" : "all");
  const [related, setRelated] = useState<CrosswalkFilter>(null);
  const items = new Map((register?.items ?? []).map((item) => [item.code, item]));
  // Group headings are official: the English heading when the act has one, else Spanish.
  const titles = new Map((register?.groups_es ?? []).map((g) => [g.prefix, g.title_en ? { text: g.title_en, lang: undefined } : { text: g.title, lang: "es" }]));
  const needle = search.trim().toLocaleLowerCase(locale);
  const mayAssess = (code: string) => canAssess(review.role ?? (review.canReview ? "admin" : "member"), items.get(code)?.assignment?.owner_user_id, review.userId ?? "");
  const visible = detail.requirements.filter((r) => (filter === "all" || r.status === filter)
    && (!register || matchesAssessment(items.get(r.code), assessment))
    && matchesCrosswalk(crosswalks, r.code, related)
    && [r.code, r.title_es, r.title_en, ...r.controls.flatMap((c) => [c.key, c.title_es, c.title_en, ...c.checks.map((check) => check.check_id)])].join(" ").toLocaleLowerCase(locale).includes(needle))
    .sort((a, b) => statuses.indexOf(a.status) - statuses.indexOf(b.status) || (a.guidance?.section ?? a.code).localeCompare(b.guidance?.section ?? b.code, locale, { numeric: true }));
  const groups = register ? orderGroups(groupByPrefix([...visible].sort((a, b) => a.code.localeCompare(b.code, locale, { numeric: true }))), register.groups_es.map((g) => g.prefix)) : [];
  // Working through the pending measures one after another (guided-work spec), in the order on screen.
  const queue = groups.flatMap(([, group]) => group.map((r) => r.code));
  const pending = (code: string) => items.has(code) && matchesAssessment(items.get(code), "pending") && mayAssess(code);
  const following = (code: string) => {
    const at = queue.indexOf(code);
    return [...queue.slice(at + 1), ...queue.slice(0, Math.max(at, 0))].find(pending);
  };
  // A search or a filter shows what it found; otherwise only the group with the next pending measure is open.
  const narrowed = needle !== "" || assessment !== "all" || filter !== "all" || related !== null;
  const prefixes = groups.map(([prefix]) => prefix);
  const [openGroups, setOpenGroups] = useState<ReadonlySet<string>>(() => {
    if (detail.requirements.length <= FOLD_ABOVE) return new Set(prefixes);
    const next = groups.find(([, group]) => group.some((r) => pending(r.code)))?.[0] ?? prefixes[0];
    const linked = window.location.hash.startsWith(GROUP_HASH) ? decodeURIComponent(window.location.hash.slice(GROUP_HASH.length)) : undefined;
    return new Set([next, linked].filter((p) => p !== undefined));
  });
  const allOpen = prefixes.every((p) => openGroups.has(p));
  const setGroup = (prefix: string, open: boolean) => setOpenGroups((now) => {
    if (now.has(prefix) === open) return now;
    const next = new Set(now);
    if (open) next.add(prefix); else next.delete(prefix);
    return next;
  });
  const [assessing, setAssessing] = useState<string | null>(null);
  const [fromHome, setFromHome] = useState(() => window.location.hash === ASSESS_HASH);
  const [assignFromHome] = useState(() => window.location.hash === ASSIGN_HASH);
  if (fromHome && register) { // the home's button opens the first pending measure, once
    setFromHome(false);
    setAssessing(queue.find(pending) ?? null);
  }
  const shown = usePageShown();
  const ready = register !== null && shown;
  useEffect(() => { // the groups arrive after the page, so the browser cannot scroll to one by itself
    if (ready && window.location.hash === EVIDENCE_HASH) document.getElementById("requirements-heading")?.scrollIntoView({ block: "start" });
    if (ready && window.location.hash.startsWith(GROUP_HASH)) document.getElementById(decodeURIComponent(window.location.hash.slice(1)))?.scrollIntoView({ block: "start" });
  }, [ready]);
  return <section aria-labelledby="requirements-heading" className="requirement-register">
    <div className="title-with-help"><h2 id="requirements-heading" tabIndex={-1}>{t("requirements")}</h2><HelpTip title={t("requirements")}>{t("registerHelp")}</HelpTip></div>
    {detail.requirements.length === 0 ? <div className="dashboard-empty"><h3>{t("empty")}</h3><p>{t("emptyHelp")}</p></div> : <>
      {register ? <div role="group" aria-label={r9("filter")} className="requirement-filters">
        {assessmentFilters.map((state) => <button key={state} aria-pressed={assessment === state} onClick={() => setAssessment(state)} className="dashboard-button">
          {r9(`filters.${state}`)} <span>{detail.requirements.filter((r) => matchesAssessment(items.get(r.code), state)).length}</span>
        </button>)}
      </div> : null}
      {!register || detail.snapshot ? <div role="group" aria-label={t("filter")} className="requirement-filters">
        {(["all", ...statuses] as const).map((state) => <button key={state} aria-pressed={filter === state} onClick={() => setFilter(state)} className="dashboard-button">
          {t(`states.${state}`)} <span>{state === "all" ? detail.requirements.length : detail.requirements.filter((r) => r.status === state).length}</span>
        </button>)}
      </div> : null}
      {crosswalks.map((crosswalk) => <CrosswalkFilters key={crosswalk.framework_key} crosswalk={crosswalk} value={related} onChange={setRelated} />)}
      <div className="register-bar"><div className="register-search"><label htmlFor={searchId} className="dashboard-search-label">{t("search")}</label>
      <input id={searchId} type="search" className="dashboard-search" value={search} onChange={(e) => setSearch(e.target.value)} /></div>
      <div className="register-tools">{register && !narrowed && prefixes.length > 1 ? <button type="button" className="dashboard-button" onClick={() => setOpenGroups(new Set(allOpen ? [] : prefixes))}>{t(allOpen ? "closeGroups" : "openGroups")}</button> : null}
      {register && review.canReview ? <BulkAssign orgId={review.orgId} frameworkKey={review.frameworkKey} items={items} startOpen={assignFromHome}
        groups={groups.map(([prefix, group]) => ({ prefix, title: titles.get(prefix)?.text ?? prefix, codes: group.map((r) => r.code) }))} /> : null}</div></div>
      <p className="requirement-match" role="status">{narrowed ? t("matches", { shown: visible.length, total: detail.requirements.length }) : null}</p>
      {register ? <div className="requirement-list">{groups.map(([prefix, group]) =>
        <details key={prefix} id={`${GROUP_HASH.slice(1)}${prefix}`} className="requirement-group" aria-label={titles.get(prefix)?.text ?? prefix} open={narrowed || openGroups.has(prefix)}
          onToggle={(e) => { if (e.target === e.currentTarget && !narrowed) setGroup(prefix, e.currentTarget.open); }}>
          <summary className="requirement-group-heading"><h3>{titles.get(prefix)
            ? <><span lang={titles.get(prefix)!.lang}>{titles.get(prefix)!.text}</span> <span className="requirement-code">{prefix}</span></>
            : <span className="requirement-code">{prefix}</span>}</h3>
            <span className="text-sm text-muted">{r9("groupProgress", { assessed: group.filter((r) => items.get(r.code)?.assessment).length, total: group.filter((r) => { const i = items.get(r.code); return !i || !toConfirm(i); }).length })}</span>
            <Icon name="chevron" size={16} /></summary>
          {group.map((requirement) => <RequirementRow key={requirement.code} requirement={requirement} initiallyOpen={false} review={review} crosswalks={crosswalks} item={items.get(requirement.code)} recorded={Boolean(detail.snapshot)}
            mayAssess={mayAssess(requirement.code)} assessing={assessing === requirement.code} next={pending(requirement.code) ? following(requirement.code) : undefined} onNext={setAssessing} />)}
        </details>)}</div>
        : <div className="requirement-list">{visible.map((requirement, index) => <RequirementRow key={requirement.code} requirement={requirement} initiallyOpen={index === 0} review={review} />)}</div>}
      {visible.length === 0 ? <div className="dashboard-empty"><p>{t("noMatches")}</p><button className="dashboard-button" onClick={() => { setFilter("all"); setAssessment("all"); setRelated(null); setSearch(""); }}>{t("clear")}</button></div> : null}
    </>}
  </section>;
}

const titleOf = (r: Requirement) => r.title_en ?? r.title_es;
/** An official title published only in Spanish is shown as it is, never translated. */
const spanishOnly = (r: Requirement) => !r.title_en && Boolean(r.title_es);

/** The state of a measure: its assessment, and what the scan recorded when there is one. */
function MeasureState({ requirement: r, item, recorded, unsaved }: { requirement: Requirement; item?: Item; recorded: boolean; unsaved?: ReactNode }) {
  const t = useTranslations("framework");
  return <>{item ? <AssessmentBadge item={item}>{unsaved}</AssessmentBadge> : null}
    {!item || recorded ? <span className="requirement-state" data-state={r.status}><Icon name={RESULT_ICON[r.status] ?? "pending"} size={16} />{t(`states.${r.status}`)}</span> : null}</>;
}

function RequirementRow({ requirement: r, initiallyOpen, page = false, review, crosswalks = [], item, recorded = true, mayAssess = false, assessing = false, next, onNext }: {
  requirement: Requirement; initiallyOpen: boolean; page?: boolean; review: ReviewContext; crosswalks?: Crosswalk[]; item?: Item; recorded?: boolean;
  mayAssess?: boolean; assessing?: boolean; next?: string; onNext?: (code: string) => void;
}) {
  const t = useTranslations("framework");
  const r9 = useTranslations("register");
  const title = titleOf(r) ?? t("historicalTitle");
  const row = useRef<HTMLDetailsElement>(null);
  const shown = usePageShown();
  const [linked, setLinked] = useState(() => linkedTo(r.code));
  useEffect(() => { // a link (#req-<code>), from Mi trabajo or this page, opens the measure and its group
    const show = () => {
      if (!shown || !linkedTo(r.code) || !row.current) return;
      setLinked(true);
      openWithParents(row.current);
      row.current.scrollIntoView({ block: "start" });
      row.current.querySelector("summary")?.focus({ preventScroll: true });
    };
    show();
    window.addEventListener("hashchange", show);
    return () => window.removeEventListener("hashchange", show);
  }, [r.code, shown]);
  const [opened, setOpened] = useState(initiallyOpen);
  useEffect(() => { // its turn in the queue: open, in view and focused
    if (!shown || !assessing || !row.current) return;
    openWithParents(row.current);
    row.current.scrollIntoView({ block: "start" });
    row.current.querySelector("summary")?.focus({ preventScroll: true });
  }, [assessing, shown]);
  // Recorded results explain the scan; with the register leading they sit with the configurations.
  const status = !item || recorded ? <><p className="requirement-explanation">{t(`meaning.${r.status}`)}</p>
    <h3>{t("nextStep")}</h3><p>{t(`next.${r.status}`)}</p></> : null;
  return <MeasureSheet code={r.code} title={title} titleLang={spanishOnly(r) ? "es" : undefined} source={r.source} row={{ id: `req-${r.code}`, open: initiallyOpen, page, ready: linked || assessing, onToggle: setOpened }} ref={row}
    state={<MeasureState requirement={r} item={item} recorded={recorded} unsaved={mayAssess ? <UnsavedTag of={{ user: review.userId ?? "", orgId: review.orgId, frameworkKey: review.frameworkKey, code: r.code }} /> : null} />}
    record={<>{item ? <AssessmentForm key={assessing ? "turn" : "own"} item={item} orgId={review.orgId} frameworkKey={review.frameworkKey} canEdit={review.canReview} canAssess={mayAssess} scale={review.scale} userId={review.userId}
        startOpen={assessing} onSavedNext={next && onNext ? () => { if (row.current) row.current.open = false; onNext(next); } : undefined} /> : status}
      {r.guidance?.expected_evidence ? <ExpectedEvidence evidence={r.guidance.expected_evidence} /> : null}
      {crosswalks.map((crosswalk) => <CrosswalkRow key={crosswalk.framework_key} crosswalk={crosswalk} code={r.code} />)}
      {item && r.controls.length > 0 ? <MeasureEvidence orgId={review.orgId} canRecord={isContributor(review.role ?? "member")} active={opened} controls={r.controls.map((c) => ({ key: c.key, title: c.title_en }))} /> : null}
      {item ? <MeasureQuestions orgId={review.orgId} frameworkKey={review.frameworkKey} code={r.code} role={review.role ?? "member"} /> : null}</>}
    law={<>{!r.in_current_catalog ? <p className="framework-notice">{t("historicalHelp")}</p> : null}
      {r.applies_to.length > 0 ? <p className="text-sm text-muted">{t("applicability")}: {r.applies_to.join(", ")}</p> : null}
      {r.guidance ? <RequirementGuidance guidance={r.guidance} /> : null}</>}>
    <Collapsible open={!item} label={r9("configurationAndEvidence", { count: r.controls.length })}>
      {item ? status : null}
      <div className="control-guides"><h3>{t("configurations")}</h3>
        {r.controls.length === 0 ? <p className="text-muted">{t("noControls")}</p> : r.controls.map((control) => <article className="control-guide" key={control.key}>
          <div className="control-heading"><h4>{control.title_en}</h4><span className="requirement-state" data-state={control.observed_status ?? "not_evaluated"}>{control.manual ? t("manualControl") : t(`observations.${control.observed_status ?? "missing"}`)}</span></div>
          <p className="requirement-code">{control.key}</p>
          <p className="control-description">{control.description_en.trim() || t("missingGuide")}</p>
          <p className="text-sm text-muted">{control.manual ? t("manualHelp") : t("observationHelp")}</p>
          {!control.mapping_reviewed ? <p className="text-sm text-muted">{t("mappingUnreviewed")}</p> : null}
          {control.checks.length > 0 ? <ul className="configuration-checks" aria-label={t("checks")}>{control.checks.map((check) => <li key={`${check.engine}:${check.check_id}`}>
            <span><span className="requirement-code">{check.check_id}</span><span className="check-engine">{check.engine}</span></span><span>{t(`observations.${check.observed_status ?? "missing"}`)}</span>
          </li>)}</ul> : null}
          {item ? null : <ControlEvidence orgId={review.orgId} canRecord={isContributor(review.role ?? "member")} controlKey={control.key} />}
          {control.manual ? <ControlReview {...review} controlKey={control.key} review={control.review ?? null} /> : null}
          <div className="control-references"><h5>{t("applyGuide")}</h5>{control.remediation_refs.length ? <ul>{control.remediation_refs.map((value, i) => <li key={i}><Reference value={value} /></li>)}</ul> : <p>{t("missingReferences")}</p>}</div>
        </article>)}
      </div>
    </Collapsible>
  </MeasureSheet>;
}

/** Whether the address names this measure (#req-<code>). */
const linkedTo = (code: string) => window.location.hash === `#req-${code}`;

function openWithParents(row: HTMLElement) {
  for (let node: HTMLElement | null = row; node; node = node.parentElement) {
    if (node instanceof HTMLDetailsElement) node.open = true;
  }
}

/** Inline when nothing competes for attention; a disclosure when the assessment form leads. */
function Collapsible({ open, label, children }: { open: boolean; label: string; children: React.ReactNode }) {
  return open ? <>{children}</> : <details className="row-section"><summary>{label}</summary>{children}</details>;
}
