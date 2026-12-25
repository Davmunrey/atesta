"use client";

import Link from "next/link";
import { usePageShown } from "@/lib/late-answers";
import { orgDossier, orgImport } from "@/lib/org";
import { useFormatter, useLocale, useTranslations } from "next-intl";
import { useEffect, useId, useState, type FormEvent, type ReactNode } from "react";
import { useCorrectiveActions } from "@/lib/api/corrective-actions";
import { useMembers } from "@/lib/api/hooks";
import {
  applicabilityUrl, isOverdue, registerProgress, useDecideProposal, useMaturity, useRecordAssessment, useRecordAssessmentReview, useRecordAssignment,
  useRecordScope, type AssessmentInput, type AxisValues, type Register, type RegisterItem,
} from "@/lib/api/register-hooks";
import { announce } from "@atesta/ui/announcer";
import { ErrorMessage } from "@atesta/ui/error-message";
import { focusIsLost, useFormFocus } from "@atesta/ui/focus";
import { useGuideReference } from "./expected-evidence";
import { type Role, isContributor } from "@/lib/permissions";
import { CorrectiveActions } from "./corrective-actions";
import { type DraftOf, keepDraft, readDraft, useHasDraft } from "@/lib/measure-draft";
import { AssessmentFields, AssessmentIntro, AssessmentState } from "./measure-sheet";
import { ConfirmExclusions } from "./confirm-exclusions";
import { MaturityField, MaturityStep, useMaturityLabel } from "./maturity-step";
import { ScopeGuide } from "./scope-guide";
import { percent } from "@atesta/ui/format";
import { Icon } from "@atesta/ui/icons";
import { SidePanel } from "@atesta/ui/overlay";
import { isoToday } from "@/lib/today";

type Ctx = { orgId: string; frameworkKey: string; canEdit: boolean };

type Part = "scope" | "review" | "maturity" | "actions" | "export";

/** Scope, progress, reviewer sign-off and export for one framework (requirement-register spec): a row of
 *  figures, each with its detail in the side panel (less-text spec). */
export function SelfAssessmentPanel({ register, role, userId, ...ctx }: Ctx & { register: Register; role: Role; userId: string }) {
  const t = useTranslations("register");
  const format = useFormatter();
  const locale = useLocale();
  const term = useTermLabel(register);
  const progress = registerProgress(register.items);
  const actions = useCorrectiveActions(ctx.orgId, ctx.frameworkKey);
  const maturity = useMaturity(ctx.orgId, ctx.frameworkKey, Boolean(register.maturity_scale)).data?.maturity;
  // A link from Mi trabajo asks for the corrective actions.
  const [open, setOpen] = useState<Part | null>(() => (window.location.hash === "#corrective-actions" ? "actions" : null));
  const shown = usePageShown();
  const hasAxes = Object.keys(register.axes).length > 0;
  const category = Object.entries(register.axes).find(([, def]) => !def.keys?.length)?.[0];
  const level = category ? (register.scope?.axis_values as Record<string, unknown> | undefined)?.[category] : undefined;
  const step = (part: Part, value: string, done?: boolean) => <li><button type="button" className="step-figure" aria-haspopup="dialog" onClick={() => setOpen(part)}>
    <span className="step-label">{t(`step.${part}`)}{done ? <Icon name="done" size={16} /> : null}</span><span className="step-value">{value}</span></button></li>;
  const titles = { scope: t("stepScope"), review: t("stepReview"), maturity: t("maturity.title"), actions: t("step.actions"), export: t("stepExport") };
  return <section aria-labelledby="self-assessment-heading" className="self-assessment" data-scoped={register.scope || !hasAxes ? "true" : "false"}>
    <h2 id="self-assessment-heading" className={register.scope || !hasAxes ? "sr-only" : undefined}>{t("title")}</h2>
    {/* The scope is the first thing to do, so until there is one it is asked for in the page. */}
    {register.scope || !hasAxes ? null : <div className="first-scope"><p className="text-muted">{t("intro")}</p><h3>{t("stepScope")}</h3><ScopeStep register={register} {...ctx} /></div>}
    <ul className="step-figures">
      {register.scope ? step("scope", typeof level === "string" ? term(level).text : t("step.scoped"), true) : null}
      <li><div className="step-figure"><span className="step-label">{t("step.assess")}</span>
        <span className="step-value">{t("step.ofMeasures", { rated: progress.assessed, count: progress.total })}</span>
        <progress max={progress.total} value={progress.assessed} aria-label={t("progressLabel")} />
        {isContributor(role) ? <Link className="text-link underline text-sm" href={orgImport(ctx.orgId, { framework: ctx.frameworkKey })}>{t("import")}</Link> : null}</div></li>
      {step("review", register.review ? format.dateTime(new Date(register.review.reviewed_on), { dateStyle: "medium" }) : t("step.notReviewed"), Boolean(register.review))}
      {register.maturity_scale ? step("maturity", !maturity ? "—" : maturity.rated < maturity.total || maturity.value === null
        ? t("step.ofMeasures", { rated: maturity.rated, count: maturity.total }) : percent(locale, maturity.value)) : null}
      {step("actions", actions.data ? t("step.openActions", { count: actions.data.filter((a) => a.status === "open").length }) : "—")}
      {step("export", t("step.exportFormats"))}
    </ul>
    <ConfirmExclusions register={register} {...ctx} />
    {open && shown ? <SidePanel title={titles[open]} onClose={() => setOpen(null)}>
      {open === "scope" ? <ScopeStep register={register} {...ctx} />
        : open === "review" ? <ReviewStep register={register} {...ctx} />
        : open === "maturity" ? register.maturity_scale ? <MaturityStep orgId={ctx.orgId} frameworkKey={ctx.frameworkKey} scale={register.maturity_scale} /> : null
        : open === "actions" ? <CorrectiveActions {...ctx} role={role} userId={userId} codes={register.items.map((i) => i.code)} />
        : <ExportStep {...ctx} />}
    </SidePanel> : null}
  </section>;
}

function ExportStep({ orgId, frameworkKey }: Ctx) {
  const t = useTranslations("register");
  const locale = useLocale();
  return <>
    <p className="text-sm text-muted">{t("exportHelp")}</p>
    <p className="export-links">
      <Link className="button-primary" href={orgDossier(orgId, frameworkKey)}>{t("exportDossier")}</Link>
      <a className="dashboard-button" href={applicabilityUrl(orgId, frameworkKey, "csv", locale)} download>{t("exportCsv")}</a>
      <a className="text-link underline" href={applicabilityUrl(orgId, frameworkKey, "json")} target="_blank" rel="noopener">{t("exportJson")}</a>
    </p>
  </>;
}

/** The pack's readable label for an official scope term; the bare term (Spanish) when it has none. */
function useTermLabel(register: Register) {
  const english = useLocale() === "en";
  const labels = new Map(register.term_labels.map((l) => [l.term, english ? l.en : l.es]));
  return (term: string) => ({ text: labels.get(term) ?? term, lang: labels.has(term) ? undefined : "es" });
}

function ScopeStep({ register, orgId, frameworkKey, canEdit }: Ctx & { register: Register }) {
  const t = useTranslations("register");
  const format = useFormatter();
  const term = useTermLabel(register);
  const english = useLocale() === "en";
  const save = useRecordScope(orgId, frameworkKey);
  const axes = Object.entries(register.axes).map(([axis, def]) => [axis, { keys: def.keys ?? [], levels: def.levels ?? [] }] as const);
  const current = (register.scope?.axis_values ?? {}) as Record<string, unknown>;
  const [profile, setProfile] = useState(typeof current.profile === "string" ? current.profile : "");
  const [editing, setEditing] = useState(!register.scope);
  const scope = useFormFocus<HTMLDivElement>(editing);
  const [values, setValues] = useState<Record<string, string | Record<string, string>>>(() => Object.fromEntries(axes.map(([axis, def]) => {
    const value = current[axis];
    if (def.keys.length === 0) return [axis, typeof value === "string" ? value : ""];
    const known = (value && typeof value === "object" ? value : {}) as Record<string, string>;
    return [axis, Object.fromEntries(def.keys.map((k) => [k, known[k] ?? (register.scope ? NO_LEVEL : "")]))];
  })));
  const guide = register.scope_guide && register.axes[register.scope_guide.axis] ? register.scope_guide : null;
  // With a valuation guide its questions come first; the levels open as their result, or for whoever has them.
  const guided = guide !== null && !register.scope;
  const [levelsOpen, setLevelsOpen] = useState(false);
  const submit = (e: FormEvent) => {
    e.preventDefault();
    const valued = Object.fromEntries(Object.entries(values).map(([axis, v]) => [axis, typeof v === "string" ? v : Object.fromEntries(Object.entries(v).filter(([, level]) => level !== NO_LEVEL))]));
    save.mutate((profile ? { ...valued, profile } : valued) as AxisValues, { onSuccess: () => { setEditing(false); announce(t("scopeSaved")); } });
  };
  const adopted = register.profiles.find((p) => p.key === current.profile);
  const levels = <>
      {axes.map(([axis, def]) => def.keys.length === 0
        ? <AxisSelect key={axis} label={axis} term={term} levels={def.levels} value={values[axis] as string} onChange={(v) => setValues({ ...values, [axis]: v })} />
        : <fieldset key={axis}><legend lang={term(axis).lang}>{term(axis).text}</legend><div className="scope-dimensions">{def.keys.map((k) =>
          <AxisSelect key={k} optional label={k} term={term} levels={def.levels} value={(values[axis] as Record<string, string>)[k] ?? ""}
            onChange={(v) => setValues({ ...values, [axis]: { ...(values[axis] as Record<string, string>), [k]: v } })} />)}</div></fieldset>)}
      {register.profiles.length ? <ProfileChoice profiles={register.profiles} value={profile} onChange={setProfile} /> : null}
      {save.isError ? <ErrorMessage error={save.error} /> : null}
      <div className="form-actions"><button type="submit" className="button-primary" disabled={save.isPending}>{t("saveScope")}</button>
        {register.scope ? <button type="button" className="dashboard-button" onClick={() => setEditing(false)}>{t("cancel")}</button> : null}</div>
  </>;
  const show = (value: unknown) => (typeof value === "string" ? term(value).text : "—");
  const summary = axes.map(([axis, def]) => def.keys.length === 0 ? `${term(axis).text}: ${show(current[axis])}`
    : `${term(axis).text}: ${def.keys.map((k) => `${term(k).text} ${show(((current[axis] ?? {}) as Record<string, string>)[k])}`).join(" · ")}`).join(" — ");
  return <div ref={scope}>
    {register.scope && !editing ? <>
      <p lang={register.term_labels.length ? undefined : "es"}>{summary}</p>
      {adopted ? <p>{t("profileAdopted", { title: english ? adopted.title_en : adopted.title_es })}</p> : null}
      <p className="text-sm text-muted">{t("scopeRecorded", { date: format.dateTime(new Date(register.scope.decided_at), { dateStyle: "medium" }) })}</p>
      {canEdit ? <button className="dashboard-button" data-opens-form onClick={() => setEditing(true)}>{t("changeScope")}</button> : null}
    </> : canEdit ? <form onSubmit={submit} className="scope-form">
      <p className="text-sm text-muted">{t("scopeHelp")}</p>
      {guide ? <ScopeGuide startOpen={guided} guide={guide} levels={register.axes[guide.axis]!.levels ?? []} term={term}
        onApply={(dims, category) => { setLevelsOpen(true); setValues({ ...values, [guide.axis]: { ...(values[guide.axis] as Record<string, string>), ...dims }, ...(category ? { [guide.category_axis]: category } : {}) }); }} /> : null}
      {guided ? <details className="row-section scope-levels" open={levelsOpen} onToggle={(e) => setLevelsOpen(e.currentTarget.open)}>
        <summary>{t("haveLevels")}</summary>{levels}</details> : levels}
    </form> : <p className="text-sm text-muted">{t("scopeMissingMember")}</p>}
  </div>;
}

/** A dimension the system does not value: chosen like any level, and left out of what is saved. */
const NO_LEVEL = "n/a";

type TermLabel = (term: string) => { text: string; lang: string | undefined };
type Profile = Register["profiles"][number];

/** A published compliance profile as a scope option (issue 227); proposals then come from it. */
function ProfileChoice({ profiles, value, onChange }: { profiles: Profile[]; value: string; onChange: (v: string) => void }) {
  const t = useTranslations("register");
  const english = useLocale() === "en";
  const cite = useGuideReference();
  const id = useId();
  const chosen = profiles.find((p) => p.key === value);
  return <div className="scope-profile">
    <span className="axis-select"><label htmlFor={id}>{t("profile")}</label>
      <select id={id} value={value} aria-describedby={`${id}-help`} onChange={(e) => onChange(e.target.value)}>
        <option value="">{t("profileNone")}</option>
        {profiles.map((p) => <option key={p.key} value={p.key}>{english ? p.title_en : p.title_es}</option>)}
      </select></span>
    <p id={`${id}-help`} className="text-sm text-muted">{chosen ? english ? chosen.summary_en : chosen.summary_es : t("profileHelp")}</p>
    {chosen ? <p className="text-sm text-muted">{t("profileSources", { refs: chosen.refs.map(cite).join("; ") })} {chosen.reviewed_by ? null : t("profileCandidate")}</p> : null}
  </div>;
}

/** Shows readable labels; the value sent stays the pack's official term. */
function AxisSelect({ label, term, levels, value, onChange, optional = false }: { optional?: boolean; label: string; term: TermLabel; levels: string[]; value: string; onChange: (v: string) => void }) {
  const t = useTranslations("register");
  const id = useId();
  return <span className="axis-select"><label htmlFor={id} lang={term(label).lang}>{term(label).text}</label>
    <select id={id} required value={value} onChange={(e) => onChange(e.target.value)}>
      {/* Nothing preset: one click must not record a level that nobody chose (guided-start spec). */}
      {value ? null : <option value="" disabled>{t("chooseLevel")}</option>}
      {levels.map((l) => <option key={l} value={l} lang={term(l).lang}>{term(l).text}</option>)}
      {optional ? <option value={NO_LEVEL}>{t("guide.notAssigned")}</option> : null}</select></span>;
}

function ReviewStep({ register, orgId, frameworkKey, canEdit }: Ctx & { register: Register }) {
  const t = useTranslations("register");
  const format = useFormatter();
  const save = useRecordAssessmentReview(orgId, frameworkKey);
  const [open, setOpen] = useState(false);
  const scope = useFormFocus<HTMLDivElement>(open);
  const ids = { name: useId(), role: useId(), date: useId(), conclusions: useId(), actions: useId() };
  const [form, setForm] = useState({ reviewer_name: "", reviewer_role: "", reviewed_on: isoToday(), conclusions: "", corrective_actions: "" });
  const submit = (e: FormEvent) => { e.preventDefault(); save.mutate(form, { onSuccess: () => { setOpen(false); announce(t("reviewSaved")); } }); };
  return <div ref={scope}>
    {register.review ? <p>{t("reviewRecorded", { name: register.review.reviewer_name, role: register.review.reviewer_role, date: format.dateTime(new Date(register.review.reviewed_on), { dateStyle: "medium" }) })}</p>
      : <p className="text-sm text-muted">{t("reviewHelp")}</p>}
    {canEdit && !open ? <button className="dashboard-button" data-opens-form onClick={() => setOpen(true)}>{register.review ? t("newReview") : t("recordReview")}</button> : null}
    {open ? <form onSubmit={submit} className="register-form">
      <label htmlFor={ids.name}>{t("reviewerName")}</label><input id={ids.name} required maxLength={200} value={form.reviewer_name} onChange={(e) => setForm({ ...form, reviewer_name: e.target.value })} />
      <label htmlFor={ids.role}>{t("reviewerRole")}</label><input id={ids.role} required maxLength={200} value={form.reviewer_role} onChange={(e) => setForm({ ...form, reviewer_role: e.target.value })} />
      <label htmlFor={ids.date}>{t("reviewedOn")}</label><input id={ids.date} type="date" required value={form.reviewed_on} onChange={(e) => setForm({ ...form, reviewed_on: e.target.value })} />
      <label htmlFor={ids.conclusions}>{t("conclusions")}</label><textarea id={ids.conclusions} required maxLength={4000} rows={4} value={form.conclusions} onChange={(e) => setForm({ ...form, conclusions: e.target.value })} />
      <label htmlFor={ids.actions}>{t("correctiveActions")}</label><textarea id={ids.actions} maxLength={4000} rows={3} value={form.corrective_actions} onChange={(e) => setForm({ ...form, corrective_actions: e.target.value })} />
      <p className="text-sm text-muted">{t("reviewNotAtesta")}</p>
      {save.isError ? <ErrorMessage error={save.error} /> : null}
      <div className="form-actions"><button type="submit" className="button-primary" disabled={save.isPending}>{t("saveReview")}</button>
        <button type="button" className="dashboard-button" onClick={() => setOpen(false)}>{t("cancel")}</button></div>
    </form> : null}
  </div>;
}

/** What the register shows in a requirement row's summary: the person's decision, else the proposal. */
export function AssessmentBadge({ item, children }: { item: RegisterItem | undefined; children?: ReactNode }) {
  const t = useTranslations("register");
  if (!item) return null;
  const overdue = isOverdue(item, isoToday());
  return <span className="assessment-badges">{children}{overdue ? <span className="overdue-flag"><Icon name="overdue" size={14} />{t("overdue")}</span> : null}<StateBadge item={item} /></span>;
}

/** Something typed in this measure waits to be saved (issue 671). */
export function UnsavedTag({ of }: { of: DraftOf }) {
  const t = useTranslations("register");
  return useHasDraft(of) ? <span className="tag">{t("unsaved")}</span> : null;
}

/** The person's decision, else "Pendiente" with the proposal as a hint. */
export function StateBadge({ item }: { item: RegisterItem }) {
  const a = item.assessment;
  return a ? <AssessmentState state={a.applicability === "not_applicable" ? "not_applicable" : a.implementation} />
    : <AssessmentState state="pending" hint={item.proposal.decision} />;
}

/** The organization's own assessment of one requirement; the API decides who may write. */
export function AssessmentForm({ item, orgId, frameworkKey, canEdit, canAssess = canEdit, startOpen = false, onSavedNext, scale = null, userId = "" }: Ctx & {
  item: RegisterItem; canAssess?: boolean; startOpen?: boolean; scale?: Register["maturity_scale"]; /** Who types: what they leave unsaved is kept for them alone (issue 671). */ userId?: string; /** Moves on to the next pending measure (guided-work spec). */ onSavedNext?: () => void;
}) {
  const t = useTranslations("register");
  const levelName = useMaturityLabel(scale);
  const format = useFormatter();
  const a = item.assessment;
  const base = a?.recorded_at ?? null;
  const mine: DraftOf = { user: canAssess ? userId : "", orgId, frameworkKey, code: item.code };
  const [recovered, setRecovered] = useState(() => readDraft(mine));
  const [from, setFrom] = useState(recovered ? recovered.base : base); // the assessment these fields came from
  const [editing, setEditing] = useState(recovered !== null || (startOpen && !item.assessment));
  const own = useFormFocus<HTMLDivElement>(editing);
  // Under the "Pendientes" filter a saved row leaves the list, and focus would leave with it.
  useEffect(() => () => queueMicrotask(() => { if (focusIsLost()) document.getElementById("requirements-heading")?.focus(); }), []);
  const blank = (): AssessmentInput => ({
    applicability: a?.applicability ?? (item.proposal.decision === "not_applicable" ? "not_applicable" : "applies"),
    implementation: a?.implementation ?? "not_implemented",
    regularly_reviewed: a?.regularly_reviewed ?? false,
    justification: a?.justification ?? "", performed_by: a?.performed_by ?? "",
    performed_on: a?.performed_on ?? null, evidence_statement_ids: a?.evidence_statement_ids ?? [], notes: a?.notes ?? "", maturity: a?.maturity ?? null,
  });
  const [form, show] = useState<AssessmentInput>(() => recovered?.form ?? blank());
  // A new assessment starts without a level: moving fast through the queue must not record one nobody chose.
  const [chosen, setChosen] = useState(recovered?.chosen ?? Boolean(a));
  const setForm = (next: AssessmentInput, picked = chosen) => {
    show(next);
    setChosen(picked);
    keepDraft(mine, { form: next, chosen: picked, base: from });
  };
  const forget = () => { keepDraft(mine, null); setRecovered(null); };
  const cancel = () => { forget(); setEditing(false); };
  /** Fills the form when it opens: what waits in the tab, else the assessment as it is now. */
  const edit = () => {
    const draft = readDraft(mine);
    setRecovered(draft);
    setFrom(draft ? draft.base : base);
    show(draft?.form ?? blank());
    setChosen(draft?.chosen ?? Boolean(a));
    setEditing(true);
  };
  // Forgotten when the API has it, before the register is read again: its new date is this person's own.
  const save = useRecordAssessment(orgId, frameworkKey, forget);
  const ids = { impl: useId(), by: useId(), on: useId(), just: useId(), notes: useId(), rev: useId() };
  const differs = item.proposal.decision !== "undecided" && item.proposal.decision !== form.applicability;
  const needsJustification = form.applicability === "not_applicable" || differs;
  const submit = async (e: FormEvent) => {
    e.preventDefault();
    const stay = ((e.nativeEvent as SubmitEvent).submitter as HTMLButtonElement | null)?.value === "stay";
    try { // awaited, not a mutate callback: under the "Pendientes" filter this row is gone once it is saved
      await save.mutateAsync({ code: item.code, body: { ...form, maturity: scale && form.applicability === "applies" ? form.maturity : null } });
    } catch { return; } // the form keeps what was typed and shows the error
    forget();
    setEditing(false);
    announce(t("assessmentSaved", { code: item.code }));
    if (!stay) onSavedNext?.();
  };
  return <div className="assessment-card">
    <OwnerField item={item} orgId={orgId} frameworkKey={frameworkKey} canEdit={canEdit} />
    <AgentProposal item={item} orgId={orgId} frameworkKey={frameworkKey} canAssess={canAssess} />
    <div ref={own}>
    <AssessmentIntro proposal={item.proposal} />
    {a && !editing ? <>
      <AssessmentFields value={a} dated={a.performed_on ? format.dateTime(new Date(a.performed_on), { dateStyle: "medium" }) : undefined}>
        {a.maturity ? <div><dt>{t("maturity.level")}</dt><dd>{levelName(a.maturity)}</dd></div> : null}
      </AssessmentFields>
      <p className="text-sm text-muted">{t("recordedAt", { date: format.dateTime(new Date(a.recorded_at), { dateStyle: "medium", timeStyle: "short" }) })}</p>
    </> : !canAssess ? <p className="text-sm text-muted">{t("pendingMember")}</p> : null}
    {/* One button through a first save, so the focus it was given stays on it. */}
    {!canAssess ? null : !editing ? <button className={a ? "dashboard-button" : "button-primary"} data-opens-form onClick={edit}>{t(a ? "update" : "assess")}</button>
      : <form onSubmit={submit} className="register-form">
        {recovered ? <p className="notice" role="status"><Icon name="pending" />{t(recovered.base === base ? "recovered" : "recoveredStale")}</p> : null}
        <fieldset><legend>{t("applicability")}</legend>
          {(["applies", "not_applicable"] as const).map((v) => <label key={v} className="radio"><input type="radio" name={`app-${item.code}`} checked={form.applicability === v} onChange={() => setForm({ ...form, applicability: v })} />{t(`proposal.${v}`)}</label>)}
        </fieldset>
        {form.applicability === "applies" ? <>
          <label htmlFor={ids.impl}>{t("implementation")}</label>
          <select id={ids.impl} required value={chosen ? form.implementation : ""} onChange={(e) => setForm({ ...form, implementation: e.target.value as AssessmentInput["implementation"] }, true)}>
            {chosen ? null : <option value="" disabled>{t("chooseImplementation")}</option>}
            {(["not_implemented", "partially_implemented", "implemented"] as const).map((v) => <option key={v} value={v}>{t(`states.${v}`)}</option>)}
          </select>
          <label className="checkbox" htmlFor={ids.rev}><input id={ids.rev} type="checkbox" checked={form.regularly_reviewed} onChange={(e) => setForm({ ...form, regularly_reviewed: e.target.checked })} />{t("regularlyReviewedQuestion")}</label>
          {scale ? <MaturityField scale={scale} value={form.maturity ?? null} onChange={(maturity) => setForm({ ...form, maturity })} /> : null}
        </> : null}
        <label htmlFor={ids.just}>{t("justification")}{needsJustification ? ` (${t("required")})` : ""}</label>
        <textarea id={ids.just} rows={2} maxLength={2000} required={needsJustification} value={form.justification} onChange={(e) => setForm({ ...form, justification: e.target.value })} />
        {needsJustification ? <p className="text-sm text-muted">{t("justificationHelp")}</p> : null}
        <div className="form-row">
          <span><label htmlFor={ids.by}>{t("performedBy")}</label><input id={ids.by} maxLength={200} value={form.performed_by} onChange={(e) => setForm({ ...form, performed_by: e.target.value })} placeholder={t("performedByPlaceholder")} /></span>
          <span><label htmlFor={ids.on}>{t("performedOn")}</label><input id={ids.on} type="date" value={form.performed_on ?? ""} onChange={(e) => setForm({ ...form, performed_on: e.target.value || null })} /></span>
        </div>
        <label htmlFor={ids.notes}>{t("notes")}</label>
        <textarea id={ids.notes} rows={2} maxLength={2000} value={form.notes} onChange={(e) => setForm({ ...form, notes: e.target.value })} />
        {save.isError ? <ErrorMessage error={save.error} /> : null}
        <div className="form-actions">
          {onSavedNext ? <button type="submit" className="button-primary" disabled={save.isPending}>{t("saveNext")}</button> : null}
          <button type="submit" value="stay" className={onSavedNext ? "dashboard-button" : "button-primary"} disabled={save.isPending}>{t("save")}</button>
          <button type="button" className="dashboard-button" onClick={cancel}>{t("cancel")}</button></div>
      </form>}
    </div>
  </div>;
}

/** An API key's pending proposal (mcp-server spec, ADR-005). The agent's words are shown as text;
 * nothing changes until a person who may assess the measure confirms it. */
function AgentProposal({ item, orgId, frameworkKey, canAssess }: { item: RegisterItem; orgId: string; frameworkKey: string; canAssess: boolean }) {
  const t = useTranslations("register");
  const format = useFormatter();
  const decide = useDecideProposal(orgId, frameworkKey);
  const heading = useId();
  const p = item.pending_proposal;
  if (!p) return null;
  return <section className="notice proposal-notice" aria-labelledby={heading}>
    <h4 id={heading}><Icon name="integrations" size={16} />{t("agentProposal")}</h4>
    <p className="text-sm text-muted">{t("agentProposalFrom", { name: p.token_name, date: format.dateTime(new Date(p.proposed_at), { dateStyle: "medium", timeStyle: "short" }) })} <span className="font-mono">{p.token_prefix}…</span></p>
    <AssessmentFields value={p}><div><dt>{t("agentRationale")}</dt><dd>{p.rationale}</dd></div></AssessmentFields>
    <p className="text-sm text-muted">{t("agentProposalHelp")}</p>
    {canAssess ? <div className="proposal-actions">
      <button type="button" className="button-primary" disabled={decide.isPending} onClick={() => decide.mutate({ id: p.id, verb: "confirm" })}>{t("confirmProposal")}</button>
      <button type="button" className="dashboard-button" disabled={decide.isPending} onClick={() => decide.mutate({ id: p.id, verb: "reject" })}>{t("rejectProposal")}</button>
    </div> : null}
    {decide.isError ? <ErrorMessage error={decide.error} /> : null}
  </section>;
}

/** Who owns the measure and by when (insights spec); the owner is a member, the API checks it. */
function OwnerField({ item, orgId, frameworkKey, canEdit }: Ctx & { item: RegisterItem }) {
  const t = useTranslations("register");
  const format = useFormatter();
  const members = useMembers(orgId);
  const save = useRecordAssignment(orgId, frameworkKey);
  const [editing, setEditing] = useState(false);
  const scope = useFormFocus<HTMLDivElement>(editing);
  const [owner, setOwner] = useState(item.assignment?.owner_user_id ?? "");
  const [due, setDue] = useState(item.assignment?.due_on ?? "");
  const ids = { owner: useId(), due: useId() };
  const email = (members.data ?? []).find((m) => m.user_id === item.assignment?.owner_user_id)?.email;
  const submit = (e: FormEvent) => {
    e.preventDefault();
    save.mutate({ code: item.code, body: { owner_user_id: owner || null, due_on: due || null } }, { onSuccess: () => { setEditing(false); announce(t("ownerSaved", { code: item.code })); } });
  };
  const named = members.isSuccess ? email ?? t("formerMember") : t("assignedOwner"); // auditors see no names
  return <div ref={scope}>{!editing ? <p className="owner-line text-sm">
    <span className="text-muted">{t("owner")}:</span> {item.assignment?.owner_user_id ? named : t("noOwner")}
    {item.assignment?.due_on ? <> · <span className="text-muted">{t("dueOn")}:</span> {format.dateTime(new Date(`${item.assignment.due_on}T00:00:00Z`), { dateStyle: "medium", timeZone: "UTC" })}</> : null}
    {canEdit ? <> <button type="button" className="text-link underline owner-edit" data-opens-form onClick={() => setEditing(true)}>{t("changeOwner")}</button></> : null}
  </p>
  : <form onSubmit={submit} className="register-form owner-form">
    <div className="form-row">
      <span><label htmlFor={ids.owner}>{t("owner")}</label>
        <select id={ids.owner} value={owner} onChange={(e) => setOwner(e.target.value)}>
          <option value="">{t("noOwner")}</option>
          {(members.data ?? []).map((m) => <option key={m.user_id} value={m.user_id}>{m.display_name ?? m.email}</option>)}
        </select></span>
      <span><label htmlFor={ids.due}>{t("dueOn")}</label><input id={ids.due} type="date" value={due} onChange={(e) => setDue(e.target.value)} /></span>
    </div>
    {save.isError ? <ErrorMessage error={save.error} /> : null}
    <div className="form-actions"><button type="submit" className="button-primary" disabled={save.isPending}>{t("saveOwner")}</button>
      <button type="button" className="dashboard-button" onClick={() => setEditing(false)}>{t("cancel")}</button></div>
  </form>}</div>;
}
