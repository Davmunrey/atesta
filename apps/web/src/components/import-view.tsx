"use client";

import Link from "next/link";
import { useLocale, useTranslations } from "next-intl";
import { type FormEvent, type ReactNode, useEffect, useId, useRef, useState } from "react";
import {
  type ImportField, type ImportOptions, type ImportPreview, type ImportResult, type ImportRow, type ImportTarget,
  importTemplateUrl, MAX_IMPORT_BYTES, MAX_IMPORT_ROWS, useApplyImport, usePreviewImport,
} from "@/lib/api/imports";
import { useSingleMutate } from "@/lib/api/routines";
import { type Membership, orgFramework, orgHome, orgRiskAnalysis, orgSuppliers } from "@/lib/org";
import { isContributor } from "@/lib/permissions";
import { ApiError } from "@atesta/ui/api-error";
import { ErrorMessage } from "@atesta/ui/error-message";
import { fileSize } from "@atesta/ui/format";
import { Icon } from "@atesta/ui/icons";
import { Loading, PageHeader, Panel } from "@atesta/ui/page-frame";

const SHOWN_ROWS = 50;

/** Said before the file is sent; the API checks it again. */
function refusal(file: File): ApiError | null {
  if (!/\.(xlsx|csv)$/i.test(file.name)) return new ApiError(415, "import.file_type");
  if (file.size === 0) return new ApiError(422, "import.file_empty");
  return file.size > MAX_IMPORT_BYTES ? new ApiError(413, "import.file_too_large") : null;
}

/** Bring a spreadsheet into a register (spreadsheet-import spec): file, preview, confirmation. */
export function ImportView({ org, target }: { org: Membership; target: ImportTarget }) {
  const t = useTranslations("import");
  const locale = useLocale();
  const orgId = org.organization_id;
  const preview = usePreviewImport(orgId, target, locale);
  const apply = useApplyImport(orgId, target, locale);
  const applyOnce = useSingleMutate(apply); // a double click sends one request
  const [file, setFile] = useState<File | null>(null);
  const [refused, setRefused] = useState<ApiError | null>(null);
  const [options, setOptions] = useState<ImportOptions>({});
  const [result, setResult] = useState<{ done: ImportResult; errors: number } | null>(null);
  const [attempt, setAttempt] = useState(0); // a new file input after each import
  const fileId = useId();
  const back = target.kind === "register" ? orgFramework(orgId, target.framework) : target.kind === "assets" ? orgRiskAnalysis(orgId, target.analysis) : orgSuppliers(orgId);
  const backLabel = t(({ register: "backRegister", suppliers: "backSuppliers", assets: "backAssets" } as const)[target.kind]);

  const check = (chosen: File, next: ImportOptions) => { apply.reset(); setOptions(next); preview.mutate({ file: chosen, options: next }); };
  const choose = (chosen: File | null) => {
    const problem = chosen ? refusal(chosen) : null;
    setFile(chosen && !problem ? chosen : null);
    setRefused(problem);
    preview.reset();
    apply.reset();
    if (chosen && !problem) check(chosen, {});
  };
  const restart = () => { choose(null); setResult(null); setAttempt(attempt + 1); };
  const seen = file ? preview.data : undefined;

  return <div className="panel-grid">
    <PageHeader crumbs={[{ label: org.organization_name, href: orgHome(orgId) }, { label: backLabel, href: back }, { label: t("title") }]} title={t(target.kind)} description={t("intro")} />
    {!isContributor(org.role) ? <Panel><p>{t("readOnly")}</p></Panel>
      : result ? <Done result={result.done} errors={result.errors} back={<Link className="button-primary" href={back}>{backLabel}</Link>} onAnother={restart} />
      : <>
        <Panel title={t("chooseTitle")}>
          <div className="import-file">
            <label htmlFor={fileId}>{t("file")}</label>
            <input key={attempt} id={fileId} type="file" className="field" accept=".xlsx,.csv" aria-describedby={`${fileId}-help`} disabled={apply.isPending} onChange={(e) => choose(e.target.files?.[0] ?? null)} />
            <p id={`${fileId}-help`} className="text-sm text-muted">{t("fileHelp", { size: fileSize(locale, MAX_IMPORT_BYTES), rows: MAX_IMPORT_ROWS })}</p>
            <a className="text-link underline action-link" href={importTemplateUrl(orgId, target, locale)} download>{t("template")}</a>
          </div>
          {refused ? <ErrorMessage error={refused} /> : null}
          {preview.isPending ? <Loading label={t("reading")} /> : null}
          {preview.isError ? <ErrorMessage error={preview.error} /> : null}
        </Panel>
        {file && seen ? <Review key={seen.fingerprint + JSON.stringify(options)} seen={seen} options={options} busy={preview.isPending || apply.isPending} importing={apply.isPending} error={apply.error}
          onCheck={(next) => check(file, next)}
          onApply={(rows) => applyOnce({ file, options: { ...options, sheet: seen.sheet, header_row: seen.header_row, columns: seen.columns, fingerprint: seen.fingerprint, rows } },
            { onSuccess: (done) => setResult({ done, errors: seen.counts.error ?? 0 }) })} /> : null}
      </>}
  </div>;
}

function Done({ result, errors, back, onAnother }: { result: ImportResult; errors: number; back: ReactNode; onAnother: () => void }) {
  const t = useTranslations("import");
  const box = useRef<HTMLDivElement>(null);
  useEffect(() => { box.current?.focus(); }, []);
  return <Panel title={t("doneTitle")}>
    <div ref={box} tabIndex={-1} role="status" className="import-done">
      <p>{t("done", { added: result.added, changed: result.changed })}</p>
      {errors > 0 ? <p>{t("leftErrors", { count: errors })}</p> : null}
    </div>
    <div className="form-actions">{back}<button type="button" className="dashboard-button" onClick={onAnother}>{t("another")}</button></div>
  </Panel>;
}

/** What Atesta understood, what it needs to know, and the rows to confirm. */
function Review({ seen, options, busy, importing, error, onCheck, onApply }: {
  seen: ImportPreview; options: ImportOptions; busy: boolean; importing: boolean; error: unknown;
  onCheck: (options: ImportOptions) => void; onApply: (rows: number[]) => void;
}) {
  const t = useTranslations("import");
  const [stale, setStale] = useState(false);
  const rows = (state: ImportRow["state"]) => seen.rows.filter((r) => r.state === state);
  const added = rows("new"), changed = rows("change"), errors = rows("error");
  const [ticked, setTicked] = useState(() => new Set(added.map((r) => r.row)));
  const count = (of: ImportRow[]) => of.filter((r) => ticked.has(r.row)).length;
  const table = { fields: seen.fields, ticked, onTick: setTicked, disabled: busy };
  const conflict = error instanceof ApiError && error.code === "import.changed";
  return <>
    <Understood seen={seen} options={options} busy={busy} onEdit={setStale} onCheck={onCheck} />
    {seen.key_field in seen.columns ? <Panel title={t("reviewTitle")}>
      <div className="import-review">
        {added.length + changed.length + errors.length === 0 ? <p>{t("nothing")}</p> : null}
        {errors.length ? <Rows {...table} rows={errors} title={t("errorTitle")} help={t("errorHelp")} /> : null}
        {changed.length ? <Rows {...table} rows={changed} title={t("changeTitle")} help={t("changeHelp")} selectable /> : null}
        {added.length ? <Rows {...table} rows={added} title={t("newTitle")} help={t("newHelp")} selectable /> : null}
        {seen.counts.same ? <p className="text-sm text-muted">{t("same", { count: seen.counts.same })}</p> : null}
        {seen.counts.skipped ? <p className="text-sm text-muted">{t("skipped", { count: seen.counts.skipped })}</p> : null}
      </div>
      {error ? <ErrorMessage error={error} /> : null}
      {added.length + changed.length ? <div className="form-actions import-actions">
        {conflict ? <button type="button" className="button-primary" disabled={busy} onClick={() => onCheck(options)}>{t("reload")}</button>
          : <button type="button" className="button-primary" disabled={busy || stale || ticked.size === 0} onClick={() => onApply([...ticked])}>{importing ? t("importing") : t("submit", { count: ticked.size })}</button>}
        <p className="text-sm text-muted" role="status">{stale ? t("stale") : t("effect", { added: count(added), changed: count(changed) })}</p>
      </div> : null}
    </Panel> : null}
  </>;
}

/** The sheet, the columns, the unknown values and what the file lacks, all correctable. */
function Understood({ seen, options, busy, onEdit, onCheck }: {
  seen: ImportPreview; options: ImportOptions; busy: boolean; onEdit: (stale: boolean) => void; onCheck: (options: ImportOptions) => void;
}) {
  const t = useTranslations("import");
  const id = useId();
  const labels = new Map(seen.fields.map((f) => [f.key, f]));
  const keyMissing = !(seen.key_field in seen.columns);
  // A value already given stays on screen, so it can be corrected.
  const lacking = [...new Set([...Object.keys(seen.missing_values), ...Object.keys(options.defaults ?? {})])].map((key) => labels.get(key)).filter((f) => f !== undefined);
  const submit = (e: FormEvent<HTMLFormElement>) => {
    e.preventDefault();
    const data = new FormData(e.currentTarget);
    const text = (name: string) => String(data.get(name) ?? "");
    const sheet = text("sheet") || seen.sheet;
    const header = Number(text("header_row")) || seen.header_row;
    const values: Record<string, Record<string, string>> = {};
    seen.unknown_values.forEach((u, i) => {
      const meaning = text(`value-${i}`);
      if (meaning !== "?") (values[u.field] ??= {})[u.value] = meaning;
    });
    const defaults = Object.fromEntries(lacking.map((f) => [f.key, text(`default-${f.key}`).trim()]).filter(([, v]) => v));
    // Another sheet or header has other columns and values: Atesta recognises them again.
    if (sheet !== seen.sheet) onCheck({ sheet, defaults });
    else if (header !== seen.header_row) onCheck({ sheet, header_row: header, defaults });
    else onCheck({
      sheet, header_row: header, values, defaults,
      columns: Object.fromEntries(seen.fields.map((f) => [f.key, text(`column-${f.key}`)]).filter(([, v]) => v !== "").map(([k, v]) => [k, Number(v)])),
    });
  };
  const title = (c: ImportPreview["file_columns"][number]) => t("columnOption", { letter: c.letter, title: c.title || t("untitled", { sample: c.sample }) });
  return <Panel title={t("understoodTitle")}>
    <p>{t("understood", { sheet: seen.sheet, row: seen.header_row, matched: new Set(Object.values(seen.columns)).size, total: seen.file_columns.length })}</p>
    {keyMissing ? <p className="import-ask"><Icon name="missing" />{t("keyMissing", { field: labels.get(seen.key_field)?.label ?? "" })}</p> : null}
    <form onSubmit={submit} onChange={() => onEdit(true)} className="import-form">
      {seen.unknown_values.length ? <fieldset disabled={busy}><legend>{t("unknownTitle")}</legend>
        <div className="import-fields">{seen.unknown_values.map((u, i) => <span key={`${u.field}:${u.value}`}>
          <label htmlFor={`${id}-value-${i}`}>{t("unknown", { value: u.value, field: labels.get(u.field)?.label ?? "", count: u.count })}</label>
          <select id={`${id}-value-${i}`} name={`value-${i}`} className="field" defaultValue={u.meaning ?? "?"}>
            <option value="?" disabled={u.meaning === null}>{t("chooseMeaning")}</option>
            {labels.get(u.field)?.choices.filter((c) => c.key).map((c) => <option key={c.key} value={c.key}>{c.label}</option>)}
            <option value="">{t("ignore")}</option>
          </select></span>)}</div></fieldset> : null}
      {lacking.length ? <fieldset disabled={busy}><legend>{t("missingTitle")}</legend>
        <p className="text-sm text-muted">{t("missingHelp")}</p>
        <div className="import-fields">{lacking.map((f) => <DefaultField key={f.key} id={`${id}-default-${f.key}`} field={f} count={seen.missing_values[f.key]} value={options.defaults?.[f.key] ?? ""} />)}</div></fieldset> : null}
      <details open={keyMissing}><summary>{t("adjust")}</summary>
        <fieldset disabled={busy}><legend className="sr-only">{t("adjust")}</legend>
          <div className="import-fields">
            {seen.sheets.length > 1 ? <span><label htmlFor={`${id}-sheet`}>{t("sheet")}</label>
              <select id={`${id}-sheet`} name="sheet" className="field" defaultValue={seen.sheet}>{seen.sheets.map((s) => <option key={s} value={s}>{s}</option>)}</select></span> : null}
            <span><label htmlFor={`${id}-header`}>{t("headerRow")}</label>
              <input id={`${id}-header`} name="header_row" type="number" min={1} required className="field" defaultValue={seen.header_row} /></span>
            {seen.fields.map((f) => <span key={f.key}><label htmlFor={`${id}-${f.key}`}>{f.label}</label>
              <select id={`${id}-${f.key}`} name={`column-${f.key}`} className="field" defaultValue={seen.columns[f.key] ?? ""}>
                <option value="">{t("noColumn")}</option>
                {seen.file_columns.map((c) => <option key={c.index} value={c.index}>{title(c)}</option>)}
              </select></span>)}
          </div></fieldset></details>
      <div className="form-actions"><button type="submit" className="dashboard-button" disabled={busy}>{t("update")}</button></div>
    </form>
  </Panel>;
}

function DefaultField({ id, field, count, value }: { id: string; field: ImportField; count: number | undefined; value: string }) {
  const t = useTranslations("import");
  const common = { id, name: `default-${field.key}`, className: "field", defaultValue: value };
  return <span><label htmlFor={id}>{count ? t("missing", { field: field.label, count }) : t("given", { field: field.label })}</label>
    {field.kind === "choice" ? <select {...common}><option value="">{t("ignore")}</option>
      {field.choices.filter((c) => c.key).map((c) => <option key={c.key} value={c.key}>{c.label}</option>)}</select>
      : <input {...common} type={field.kind === "number" ? "number" : field.kind === "date" ? "date" : "text"} />}</span>;
}

function Rows({ title, help, rows, fields, ticked, onTick, selectable = false, disabled }: {
  title: string; help: string; rows: ImportRow[]; fields: ImportField[]; ticked: Set<number>; onTick: (rows: Set<number>) => void; selectable?: boolean; disabled: boolean;
}) {
  const t = useTranslations("import");
  const id = useId();
  const [all, setAll] = useState(false);
  const labels = new Map(fields.map((f) => [f.key, f.label]));
  const chosen = rows.filter((r) => ticked.has(r.row)).length;
  const some = useRef<HTMLInputElement>(null);
  useEffect(() => { if (some.current) some.current.indeterminate = chosen > 0 && chosen < rows.length; }, [chosen, rows.length]);
  const set = (numbers: number[], on: boolean) => {
    const next = new Set(ticked);
    numbers.forEach((n) => { if (on) next.add(n); else next.delete(n); });
    onTick(next);
  };
  const shown = all ? rows : rows.slice(0, SHOWN_ROWS);
  return <section className="import-rows">
    <h3 id={id}>{title} <span className="dashboard-count">{rows.length}</span></h3>
    <p className="text-sm text-muted">{help}</p>
    {selectable ? <label className="checkbox-row"><input ref={some} type="checkbox" checked={chosen === rows.length} disabled={disabled} onChange={(e) => set(rows.map((r) => r.row), e.target.checked)} />{t("all")}</label> : null}
    <div className="table-region" role="region" aria-labelledby={id} tabIndex={0}><table className="w-full text-left">
      <thead><tr><th scope="col">{t("row")}</th><th scope="col">{t("item")}</th><th scope="col">{t(selectable ? "detail" : "problem")}</th></tr></thead>
      <tbody>{shown.map((r) => <tr key={r.row}>
        <td data-label={t("row")} className="tabular-nums">{selectable
          ? <label className="import-tick"><input type="checkbox" checked={ticked.has(r.row)} disabled={disabled} aria-label={t("include", { row: r.row, title: r.title })} onChange={(e) => set([r.row], e.target.checked)} />{r.row}</label>
          : r.row}</td>
        <td data-label={t("item")}>{r.title}</td>
        <td data-label={t(selectable ? "detail" : "problem")}><ul className="import-detail">
          {r.problems.map((p, i) => <li key={i}>{p.message}</li>)}
          {r.changes.map((c) => <li key={c.field}>{r.state === "change"
            ? t("changed", { field: labels.get(c.field) ?? "", before: c.before || t("empty"), after: c.after || t("empty") })
            : t("added", { field: labels.get(c.field) ?? "", after: c.after })}</li>)}
        </ul></td>
      </tr>)}</tbody>
    </table></div>
    {rows.length > shown.length ? <button type="button" className="dashboard-button" onClick={() => setAll(true)}>{t("showAll", { count: rows.length })}</button> : null}
  </section>;
}
