"use client";

import Link from "next/link";
import { useFormatter, useTranslations } from "next-intl";
import { type FormEvent, type ReactNode, useEffect, useId, useState } from "react";
import { type AuthorityReport, type ReportDefinition, type ReportField, type ReportSet, useAuthorityReport, useFillWorkbook, useReportSet, useSaveReport } from "@/lib/api/authority-reports";
import { saveFile } from "@/lib/download";
import { type Membership, orgFramework, orgHome, orgIncident, orgIncidents } from "@/lib/org";
import { isContributor } from "@/lib/permissions";
import { Badge } from "@atesta/ui/badge";
import { ErrorMessage } from "@atesta/ui/error-message";
import { Fact, Facts } from "@atesta/ui/facts";
import { FormField } from "@atesta/ui/form";
import { LoadError, Loading, PageHeader, Panel } from "@atesta/ui/page-frame";
import { localInput } from "./incidents-view";
import { useOptionName, useTitle } from "./option-name";
import { RecordSummary } from "./record-summary";

type Context = { org: Membership; frameworkKey: string; set: ReportSet; definition: ReportDefinition; report: AuthorityReport };

const optionsOf = (set: ReportSet, field: ReportField) => (field.options ? set.options[field.options] : undefined) ?? [];
const MAX_WORKBOOK = 2_000_000; // the API refuses a larger file
const UNITS = ["days", "hours", "minutes"] as const;

/** A report for an authority (incident-reports spec): one record for its stages, and its Excel. */
export function AuthorityReportView({ org, frameworkKey, reportId }: { org: Membership; frameworkKey: string; reportId: string }) {
  const t = useTranslations("authorityReport");
  const i = useTranslations("routines.incidents");
  const title = useTitle();
  const set = useReportSet(org.organization_id, frameworkKey);
  const report = useAuthorityReport(org.organization_id, frameworkKey, reportId);
  const [dirty, setDirty] = useState(false);
  const crumbs = [{ label: org.organization_name, href: orgHome(org.organization_id) }, { label: i("title"), href: orgIncidents(org.organization_id) }];
  const failed = set.error ?? report.error;
  if (failed) return <><PageHeader crumbs={crumbs} title={t("fallbackTitle")} /><LoadError error={failed} onRetry={() => { void set.refetch(); void report.refetch(); }} /></>;
  const definition = set.data?.reports.find((r) => r.id === report.data?.report);
  if (!set.data || !report.data || !definition) return <><PageHeader crumbs={crumbs} title={t("fallbackTitle")} /><Loading label={t("loading")} /></>;
  const context = { org, frameworkKey, set: set.data, definition, report: report.data };
  const count = report.data.missing_fields.length;
  const about = report.data.incident_id && report.data.incident_title ? { label: report.data.incident_title, href: orgIncident(org.organization_id, report.data.incident_id) } : null;
  return <div className="panel-grid">
    <PageHeader crumbs={[...crumbs, ...(about ? [about] : []), { label: title(definition) }]} title={title(definition)} description={t("intro")} />
    <RecordSummary state={{ needs: count > 0 ? [t("missing", { count })] : [], late: false, calm: t("nothingMissing") }} />
    {isContributor(org.role) ? <><ReportForm {...context} dirty={dirty} setDirty={setDirty} /><Workbook {...context} dirty={dirty} /></> : <ReportFacts {...context} />}
  </div>;
}

type Group = ReportDefinition["groups"][number];

function Instructions({ org, frameworkKey, group }: Pick<Context, "org" | "frameworkKey"> & { group: Group }) {
  const t = useTranslations("authorityReport");
  return <Link className="text-link underline" href={`${orgFramework(org.organization_id, frameworkKey)}#req-${group.requirement}`}>{t("instructions")}</Link>;
}

/** What a group still lacks in the saved stage. */
function GroupState({ group, report }: { group: Group; report: AuthorityReport }) {
  const t = useTranslations("authorityReport");
  const count = group.fields.filter((f) => report.missing_fields.includes(f.code)).length;
  return count > 0 ? <Badge state="formIncomplete">{t("missing", { count })}</Badge> : null;
}

/** Every answer in one form: closed groups are sent too, so a save never drops what they hold. */
function ReportForm({ org, frameworkKey, set, definition, report, dirty, setDirty }: Context & { dirty: boolean; setDirty: (dirty: boolean) => void }) {
  const t = useTranslations("authorityReport");
  const title = useTitle();
  const save = useSaveReport(org.organization_id, frameworkKey, report.id);
  const [stage, setStage] = useState(report.stage);
  useEffect(() => {
    if (!dirty) return;
    const warn = (e: BeforeUnloadEvent) => e.preventDefault();
    window.addEventListener("beforeunload", warn);
    return () => window.removeEventListener("beforeunload", warn);
  }, [dirty]);
  function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    if (save.isPending) return;
    const form = e.currentTarget;
    const invalid = form.querySelector<HTMLInputElement>(":is(input, select, textarea):invalid");
    if (invalid) { // the browser cannot point at a field in a closed group
      const group = invalid.closest("details");
      if (group) group.open = true;
      form.reportValidity();
      return;
    }
    const data = new FormData(form);
    const answers = Object.fromEntries(definition.groups.flatMap((g) => g.fields)
      .map((f) => [f.code, typed(f, data, report.answers[f.code])] as const).filter((x): x is [string, string | string[]] => x[1].length > 0));
    setDirty(false);
    save.mutate({ version: report.version, answers }, { onError: () => setDirty(true) });
  }
  return <form className="panel-grid" noValidate onSubmit={submit} onChange={(e) => {
    setDirty(true);
    const target = e.target as unknown as HTMLSelectElement;
    if (target.name === definition.stage_field) setStage(target.value || definition.stages[0]!);
  }}>
    {definition.groups.map((group) => {
      const fields = <div className="form-grid report-fields">{group.fields.map((field) =>
        <Field key={field.code} field={field} set={set} answer={report.answers[field.code]} stage={stage} missing={stage === report.stage && report.missing_fields.includes(field.code)} />)}
        <div className="form-actions"><button type="submit" className="button-primary" disabled={save.isPending}>{t(save.isPending ? "saving" : "save")}<span className="sr-only">{t("saveWhich", { group: title(group) })}</span></button>
          <span className="text-sm text-muted" role="status">{dirty ? t("unsaved") : save.isSuccess ? t("saved") : null}</span></div>
        {save.isError ? <ErrorMessage error={save.error} /> : null}
      </div>;
      const now = group.fields.some((f) => f.required_in?.includes(stage) || report.answers[f.code] !== undefined);
      return <Panel key={group.requirement} title={title(group)} description={<Instructions org={org} frameworkKey={frameworkKey} group={group} />} actions={<GroupState group={group} report={report} />}>
        <details open={now} className="report-group"><summary>{t(now ? "fields" : "later")}</summary>{fields}</details>
      </Panel>;
    })}
  </form>;
}

/** An answer as the API stores it; a blank one is empty. */
function typed(field: ReportField, data: FormData, before: string | string[] | undefined): string | string[] {
  if (field.type === "choices") return data.getAll(field.code).map(String);
  if (field.type === "duration") {
    const parts = UNITS.map((u) => String(data.get(`${field.code}.${u}`) ?? "").trim());
    return parts.every((p) => p === "") ? "" : parts.map((p, i) => p.padStart(i === 0 ? 3 : 2, "0")).join(":");
  }
  const value = String(data.get(field.code) ?? "");
  if (field.type !== "datetime" || !value) return value.trim();
  // The field shows minutes: the seconds of a moment nobody changed are kept.
  if (typeof before === "string" && localInput(new Date(before)) === value) return before;
  return new Date(value).toISOString().replace(/\.\d+Z$/, "Z");
}

function Field({ field, set, answer, stage, missing }: { field: ReportField; set: ReportSet; answer: string | string[] | undefined; stage: string; missing: boolean }) {
  const t = useTranslations("authorityReport");
  const title = useTitle();
  const note = useNote();
  const optionName = useOptionName();
  const id = `${useId()}-${field.code}`;
  const label = <><span className="report-code">{field.code}</span> {title(field)}</>;
  const rule = missing ? t("needed") : note(field) ?? (field.required_in?.includes(stage) ? null : t("optional"));
  const how = (["money", "percent", "datetime", "lei"] as const).find((x) => x === field.type);
  const hint = [missing && note(field) ? `${t("needed")} ${note(field)}` : rule, how ? t(`how.${how}`) : null].filter(Boolean).join(" ");
  const held = typeof answer === "string" ? answer : "";
  const shared = { id, name: field.code, className: "field", defaultValue: held, "aria-describedby": hint ? `${id}-hint` : undefined };
  const several = (children: ReactNode) => <fieldset aria-describedby={hint ? `${id}-hint` : undefined}><legend>{label}</legend>
    {hint ? <span id={`${id}-hint`} className={missing ? "form-hint report-missing" : "form-hint"}>{hint}</span> : null}{children}</fieldset>;
  if (field.type === "choices") return several(<div className={optionsOf(set, field).some((o) => o.es) ? "report-options" : "report-options report-options-short"}>{optionsOf(set, field).map((o) => {
    const name = optionName(o);
    return <span key={o.code} className="checkbox-row"><input id={`${id}-${o.code}`} name={field.code} value={o.code} type="checkbox" defaultChecked={answer?.includes(o.code)} /><label htmlFor={`${id}-${o.code}`} lang={name.lang}>{name.text}</label></span>;
  })}</div>);
  if (field.type === "duration") {
    const parts = held ? held.split(":").map(Number) : [];
    return several(<div className="report-duration">{UNITS.map((u, i) => <FormField key={u} id={`${id}-${u}`} label={t(`units.${u}`)}>
      <input id={`${id}-${u}`} name={`${field.code}.${u}`} className="field" type="number" inputMode="numeric" min={0} max={[999, 23, 59][i]} defaultValue={parts[i] ?? ""} /></FormField>)}</div>);
  }
  const control = () => {
    switch (field.type) {
      case "choice": return <select {...shared}><option value="">{t("choose")}</option>{optionsOf(set, field).map((o) => { const name = optionName(o); return <option key={o.code} value={o.code} lang={name.lang}>{name.text}</option>; })}</select>;
      case "long_text": return <textarea {...shared} rows={4} maxLength={10_000} />;
      case "datetime": return <input {...shared} type="datetime-local" max="9999-12-31T23:59" defaultValue={held ? localInput(new Date(held)) : ""} />;
      case "integer": return <input {...shared} type="number" inputMode="numeric" min={0} step={1} />;
      case "percent": return <input {...shared} type="number" inputMode="decimal" min={0} max={100} step="0.1" />;
      case "money": return <input {...shared} type="number" inputMode="decimal" min={0} step="0.01" />;
      case "email": return <input {...shared} type="email" maxLength={300} autoComplete="off" />;
      case "lei": return <input {...shared} type="text" maxLength={20} pattern="[A-Z0-9]{18}[0-9]{2}" title={t("how.lei")} autoComplete="off" autoCapitalize="characters" spellCheck={false} />;
      default: return <input {...shared} type="text" maxLength={300} autoComplete="off" />;
    }
  };
  return <FormField id={id} label={label} wide={field.type === "long_text"} hint={hint ? <span className={missing ? "report-missing" : undefined}>{hint}</span> : undefined}>{control()}</FormField>;
}

/** When a field is mandatory, in the official words. */
function useNote() {
  const t = useTranslations("authorityReport");
  const title = useTitle();
  return (field: ReportField) => field.note_es && field.note_en ? t("mandatory", { when: title({ title_es: field.note_es, title_en: field.note_en }) }) : null;
}

function Workbook({ org, frameworkKey, definition, report, dirty }: Context & { dirty: boolean }) {
  const t = useTranslations("authorityReport");
  const id = useId();
  const fill = useFillWorkbook(org.organization_id, frameworkKey, report.id);
  const [size, setSize] = useState(0);
  const book = definition.workbook;
  function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const file = new FormData(e.currentTarget).get("workbook") as File;
    fill.mutate(file, { onSuccess: (content) => saveFile(content, `${book.title.replace(/\.xlsx$/, "")}_${report.stage}.xlsx`) });
  }
  const tooLarge = size > MAX_WORKBOOK;
  return <Panel title={t("file.title", { authority: book.authority })} description={t("file.help", { authority: book.authority })}>
    <form className="form-grid" onSubmit={submit}>
      <p className="form-wide"><a className="action-link text-link underline" href={book.url} rel="noopener noreferrer" target="_blank">{t("file.get", { title: book.title, authority: book.authority })}</a></p>
      <FormField id={`${id}-file`} label={t("file.choose")} hint={t("file.chooseHelp")} error={tooLarge ? t("file.tooLarge") : undefined} wide>
        <input id={`${id}-file`} name="workbook" type="file" accept=".xlsx" required className="field" aria-describedby={`${id}-file-hint`} aria-invalid={tooLarge || undefined}
          onChange={(e) => { fill.reset(); setSize(e.target.files?.[0]?.size ?? 0); }} />
      </FormField>
      <div className="form-actions"><button type="submit" className="button-primary" disabled={dirty || tooLarge || fill.isPending} aria-describedby={dirty ? `${id}-dirty` : undefined}>{t(fill.isPending ? "file.pending" : "file.action")}</button></div>
      {dirty ? <p id={`${id}-dirty`} className="form-wide text-sm">{t("file.saveFirst")}</p> : null}
      {fill.isSuccess ? <p role="status" className="form-wide text-sm">{t("file.done", { authority: book.authority })}</p> : null}
      {fill.isError ? <ErrorMessage error={fill.error} /> : null}
    </form>
  </Panel>;
}

/** The report for whoever only reads it. */
function ReportFacts({ org, frameworkKey, set, definition, report }: Context) {
  const t = useTranslations("authorityReport");
  const title = useTitle();
  const show = useShown(set);
  return <>{definition.groups.map((group) => {
    const answered = group.fields.filter((f) => report.answers[f.code] !== undefined || report.missing_fields.includes(f.code));
    return <Panel key={group.requirement} title={title(group)} description={<Instructions org={org} frameworkKey={frameworkKey} group={group} />} actions={<GroupState group={group} report={report} />}>
      {answered.length === 0 ? <p className="text-muted">{t("noAnswers")}</p> : <Facts>{answered.map((f) => {
        const answer = report.answers[f.code];
        return <Fact key={f.code} label={`${f.code} ${title(f)}`}>{answer === undefined ? <span className="text-muted">{t("needed")}</span> : <span className="whitespace-pre-line">{show(f, answer)}</span>}</Fact>;
      })}</Facts>}
    </Panel>;
  })}</>;
}

function useShown(set: ReportSet) {
  const t = useTranslations("authorityReport");
  const optionName = useOptionName();
  const format = useFormatter();
  return (field: ReportField, answer: string | string[]): string => {
    const name = (code: string) => { const found = optionsOf(set, field).find((o) => o.code === code); return found ? optionName(found).text : code; };
    if (Array.isArray(answer)) return format.list(answer.map(name));
    switch (field.type) {
      case "choice": return name(answer);
      case "datetime": return format.dateTime(new Date(answer), { dateStyle: "medium", timeStyle: "short" });
      case "money": return format.number(Number(answer), { minimumFractionDigits: 2 });
      case "integer": return format.number(Number(answer));
      case "percent": return format.number(Number(answer) / 100, { style: "percent", maximumFractionDigits: 1 });
      case "duration": { const [days, hours, minutes] = answer.split(":").map(Number); return t("duration", { days: days!, hours: hours!, minutes: minutes! }); }
      default: return answer;
    }
  };
}
