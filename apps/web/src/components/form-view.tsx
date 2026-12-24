"use client";

import Link from "next/link";
import { useFormatter, useLocale, useTranslations } from "next-intl";
import { type FormEvent, useId, useState } from "react";
import { type FormColumn, type FormFinding, type FormOption, type FormPackage, type FormRecord, type FormRow, type FormTable, type OfficialForm, useAddFormRow, useBringIn, useForm, useFormPackage, useFormRecord, useRemoveFormRow, useUpdateFormRow } from "@/lib/api/forms";
import { type Membership, orgForm, orgFramework, orgFrameworks, orgHome, orgSuppliers } from "@/lib/org";
import { isContributor } from "@/lib/permissions";
import { Badge } from "@atesta/ui/badge";
import { ErrorMessage } from "@atesta/ui/error-message";
import { Fact, Facts } from "@atesta/ui/facts";
import { FormField } from "@atesta/ui/form";
import { Empty, LoadError, Loading, PageHeader, Panel } from "@atesta/ui/page-frame";
import { RecordSummary } from "./record-summary";
import { isoToday } from "./supplier-form";

type Context = { org: Membership; frameworkKey: string; form: OfficialForm; record: FormRecord };
type Named = { title_es: string; title_en: string };

function useTitle() {
  const english = useLocale() === "en";
  return (x: Named) => english ? x.title_en : x.title_es;
}

/** An option as a person reads it. Countries and currencies are ISO codes, named by the browser;
 *  a name the source has only in English is marked as such. */
function useOptionName() {
  const locale = useLocale();
  return (option: FormOption): { text: string; lang?: "en" } => {
    if (locale === "es" && option.es) return { text: option.es };
    if (option.en) return { text: option.en, lang: locale === "en" ? undefined : "en" };
    const iso = option.code.split(":").at(-1)!;
    const name = new Intl.DisplayNames(locale, { type: iso.length === 2 ? "region" : "currency" }).of(iso);
    return { text: name && name !== iso ? `${name} (${iso})` : iso };
  };
}

/** A column's value for a person: an option by its name, a date in the reader's format. */
function useShown(form: OfficialForm) {
  const option = useOptionName();
  const format = useFormatter();
  return (column: FormColumn, value: string): { text: string; lang?: "en" } => {
    const found = column.options ? form.options[column.options]?.find((o) => o.code === value) : undefined;
    if (found) return option(found);
    if (column.type === "date") return { text: format.dateTime(new Date(`${value}T00:00:00Z`), { dateStyle: "medium", timeZone: "UTC" }) };
    if (column.type === "money") return { text: format.number(Number(value), { minimumFractionDigits: 2 }) };
    return { text: value };
  };
}

/** How a row is told apart: its codes, then its first name, then where it came from. */
function useRowName(form: OfficialForm) {
  const t = useTranslations("officialForm");
  return (row: FormRow) => {
    const columns = form.tables.find((x) => x.code === row.table)!.columns;
    const codes = columns.filter((c) => c.key && c.type !== "choice" && c.type !== "integer").map((c) => row.shown[c.code]);
    const name = columns.filter((c) => !c.key && c.type === "text" && !c.via).map((c) => row.shown[c.code]).find(Boolean);
    const parts = [...new Set([...codes, name].filter((x): x is string => Boolean(x)))];
    if (row.origin_name && !parts.includes(row.origin_name)) parts.push(row.origin_name);
    return parts.length > 0 ? parts.join(" · ") : t("unnamed");
  };
}

/** An official form (official-forms spec): the tables an authority asks for, and their file. */
export function FormView({ org, frameworkKey, tableCode }: { org: Membership; frameworkKey: string; tableCode: string | null }) {
  const t = useTranslations("officialForm");
  const c = useTranslations("console");
  const title = useTitle();
  const form = useForm(org.organization_id, frameworkKey);
  const record = useFormRecord(org.organization_id, frameworkKey);
  const crumbs = [{ label: org.organization_name, href: orgHome(org.organization_id) }, { label: c("frameworks"), href: orgFrameworks(org.organization_id) },
    { label: t("framework"), href: orgFramework(org.organization_id, frameworkKey) }];
  const failed = form.error ?? record.error;
  if (failed) return <><PageHeader crumbs={crumbs} title={t("fallbackTitle")} /><LoadError error={failed} onRetry={() => { void form.refetch(); void record.refetch(); }} /></>;
  if (!form.data || !record.data) return <><PageHeader crumbs={crumbs} title={t("fallbackTitle")} /><Loading label={t("loading")} /></>;
  const context = { org, frameworkKey, form: form.data, record: record.data };
  const table = form.data.tables.find((x) => x.code === tableCode);
  const name = title(form.data);
  if (table) return <div className="panel-grid">
    <PageHeader crumbs={[...crumbs, { label: name, href: orgForm(org.organization_id, frameworkKey) }, { label: table.code }]} title={title(table)}
      description={<>{t("templateCode", { code: table.code })} <Link className="text-link underline" href={`${orgFramework(org.organization_id, frameworkKey)}#req-${table.requirement}`}>{t("instructions")}</Link></>} />
    <TableRows key={table.code} {...context} table={table} />
  </div>;
  return <div className="panel-grid">
    <PageHeader crumbs={[...crumbs, { label: name }]} title={name} description={t("intro")} />
    {record.data.rows.length > 0 ? <Summary findings={record.data.findings} /> : null}
    <Tables {...context} />
    {isContributor(org.role) ? <><BringIn {...context} /><Download {...context} /></> : null}
  </div>;
}

function Summary({ findings }: { findings: FormFinding[] }) {
  const t = useTranslations("officialForm");
  const blocking = findings.filter((f) => f.blocking).length;
  const rest = findings.length - blocking;
  return <RecordSummary state={{
    needs: [blocking > 0 && t("needs.blocking", { count: blocking }), rest > 0 && t("needs.rest", { count: rest })].filter((x): x is string => Boolean(x)),
    calm: t("needs.calm"),
  }} />;
}

/** The state of a table or a row: what stops the file first, then what the authority flags. */
function State({ findings, empty = false }: { findings: FormFinding[]; empty?: boolean }) {
  const t = useTranslations("officialForm");
  const blocking = findings.filter((f) => f.blocking).length;
  if (blocking > 0) return <Badge state="formBlocked">{t("state.blocked", { count: blocking })}</Badge>;
  if (findings.length > 0) return <Badge state="formIncomplete">{t("state.incomplete", { count: findings.length })}</Badge>;
  return empty ? <Badge state="formEmpty">{t("state.empty")}</Badge> : <Badge state="formComplete">{t("state.complete")}</Badge>;
}

function Tables({ org, frameworkKey, form, record }: Context) {
  const t = useTranslations("officialForm");
  const title = useTitle();
  return <Panel title={t("tables")} description={t("tablesHelp")}>
    <div className="table-region" role="region" aria-label={t("tablesState")} tabIndex={0}><table className="w-full text-left">
      <thead><tr><th scope="col">{t("table")}</th><th scope="col">{t("rows")}</th><th scope="col">{t("stateColumn")}</th></tr></thead>
      <tbody>{form.tables.map((table) => {
        const rows = record.rows.filter((r) => r.table === table.code).length;
        return <tr key={table.code}>
          <td data-label={t("table")}><Link href={orgForm(org.organization_id, frameworkKey, table.code)} className="text-link underline">{title(table)}</Link><span className="block font-mono text-sm text-muted">{table.code}</span></td>
          <td data-label={t("rows")} className="tabular-nums">{rows}</td>
          <td data-label={t("stateColumn")}><State findings={record.findings.filter((f) => f.table === table.code)} empty={rows === 0} /></td>
        </tr>;
      })}</tbody>
    </table></div>
  </Panel>;
}

function BringIn({ org, frameworkKey }: Context) {
  const t = useTranslations("officialForm");
  const bring = useBringIn(org.organization_id, frameworkKey);
  return <Panel title={t("bringIn.title")} description={t("bringIn.help")}>
    <div className="form-actions">
      <button type="button" className="dashboard-button" disabled={bring.isPending} onClick={() => bring.mutate(undefined)}>{t(bring.isPending ? "bringIn.pending" : "bringIn.action")}</button>
      <Link href={orgSuppliers(org.organization_id)} className="action-link text-link underline">{t("bringIn.suppliers")}</Link>
    </div>
    {bring.isSuccess ? <p role="status">{bring.data.suppliers + bring.data.contracts === 0 ? t("bringIn.nothing") : t("bringIn.done", { suppliers: bring.data.suppliers, contracts: bring.data.contracts })}</p> : null}
    {bring.isError ? <ErrorMessage error={bring.error} /> : null}
  </Panel>;
}

function Download({ org, frameworkKey, record }: Context) {
  const t = useTranslations("officialForm");
  const id = useId();
  const download = useFormPackage(org.organization_id, frameworkKey);
  const blocked = record.findings.some((f) => f.blocking);
  function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const data = new FormData(e.currentTarget);
    download.mutate({ reference_date: String(data.get("reference_date")), level: String(data.get("level")) as FormPackage["level"] }, {
      onSuccess: ({ name, content }) => {
        const url = URL.createObjectURL(content);
        Object.assign(document.createElement("a"), { href: url, download: name }).click();
        URL.revokeObjectURL(url);
      },
    });
  }
  return <Panel title={t("file.title")} description={t("file.help")}>
    <form className="form-grid" onSubmit={submit}>
      <FormField id={`${id}-date`} label={t("file.date")} hint={t("file.dateHelp")}>
        <input id={`${id}-date`} name="reference_date" type="date" className="field" required max={isoToday()} defaultValue={`${Number(isoToday().slice(0, 4)) - 1}-12-31`} aria-describedby={`${id}-date-hint`} />
      </FormField>
      <FormField id={`${id}-level`} label={t("file.level")}>
        <select id={`${id}-level`} name="level" className="field" defaultValue="individual">
          {(["individual", "consolidated"] as const).map((l) => <option key={l} value={l}>{t(`file.levels.${l}`)}</option>)}
        </select>
      </FormField>
      <div className="form-actions"><button type="submit" className="button-primary" disabled={blocked || download.isPending} aria-describedby={blocked ? `${id}-blocked` : undefined}>{t(download.isPending ? "file.pending" : "file.action")}</button></div>
      {blocked ? <p id={`${id}-blocked`} className="form-wide text-sm">{t("file.blocked")}</p> : null}
      {download.isSuccess ? <p role="status" className="form-wide text-sm">{t("file.done")}</p> : null}
      {download.isError ? <ErrorMessage error={download.error} /> : null}
    </form>
  </Panel>;
}

function TableRows(props: Context & { table: FormTable }) {
  const { org, frameworkKey, form, record, table } = props;
  const t = useTranslations("officialForm");
  const add = useAddFormRow(org.organization_id, frameworkKey);
  const [added, setAdded] = useState(0); // a new key empties the form once a row is stored
  const rows = record.rows.filter((r) => r.table === table.code);
  const general = record.findings.filter((f) => f.table === table.code && !f.row_id);
  return <>
    <Panel title={t("rows")}>
      {general.map((f) => <p key={f.problem} className="form-error">{t(`problems.${f.problem}`, { table: "" })}</p>)}
      {rows.length === 0 ? <Empty>{t("noRows")}</Empty> : <ul className="policy-list">{rows.map((row) => <TableRow key={row.id} {...props} row={row} />)}</ul>}
    </Panel>
    {isContributor(org.role) && !(table.single && rows.length > 0) ? <Panel title={t("addRow")} description={t("addRowHelp")}>
      <RowForm key={added} form={form} record={record} table={table} href={(code) => orgForm(org.organization_id, frameworkKey, code)}
        pending={add.isPending} error={add.error} submitLabel={t("add")}
        onSubmit={(values) => add.mutate({ table: table.code, values }, { onSuccess: () => setAdded((n) => n + 1) })} />
      {add.isSuccess ? <p role="status" className="text-sm">{t("added")}</p> : null}
    </Panel> : null}
  </>;
}

function TableRow({ org, frameworkKey, form, record, table, row }: Context & { table: FormTable; row: FormRow }) {
  const t = useTranslations("officialForm");
  const title = useTitle();
  const rowName = useRowName(form);
  const show = useShown(form);
  const update = useUpdateFormRow(org.organization_id, frameworkKey, row.id);
  const remove = useRemoveFormRow(org.organization_id, frameworkKey, row.id);
  const [mode, setMode] = useState<"read" | "edit" | "remove">("read");
  const findings = record.findings.filter((f) => f.row_id === row.id);
  const name = rowName(row);
  const which = <span className="sr-only">{t("which", { name })}</span>;
  return <li>
    <div className="policy-row">
      <div className="min-w-0 wrap-anywhere"><span>{name}</span>
        {row.origin ? <p className="text-sm text-muted">{t(`origins.${row.origin}`)}</p> : null}</div>
      <State findings={findings} />
      {isContributor(org.role) && mode === "read" ? <span className="official-form-actions">
        <button type="button" className="dashboard-button" onClick={() => setMode("edit")}>{t("edit")} {which}</button>
        <button type="button" className="dashboard-button" onClick={() => { remove.reset(); setMode("remove"); }}>{t("remove")} {which}</button>
      </span> : null}
    </div>
    {mode === "remove" ? <span className="confirm-row" role="group" aria-label={t("remove")}>
      <span>{t("removeConfirm")}</span>
      <button type="button" className="button-danger" disabled={remove.isPending} onClick={() => remove.mutate(undefined, { onError: () => setMode("read") })}>{t("remove")}</button>
      <button type="button" className="dashboard-button" onClick={() => setMode("read")}>{t("cancel")}</button>
    </span> : null}
    {remove.isError ? <ErrorMessage error={remove.error} /> : null}
    {mode === "edit" ? <div className="official-form-edit"><RowForm form={form} record={record} table={table} row={row} findings={findings} href={(code) => orgForm(org.organization_id, frameworkKey, code)}
      pending={update.isPending} error={update.error} submitLabel={t("save")}
      onSubmit={(values) => update.mutate({ values }, { onSuccess: () => setMode("read") })}
      onCancel={() => { update.reset(); setMode("read"); }} /></div>
      : <details className="row-section"><summary>{t("data")} {which}</summary>
        <Facts>{table.columns.map((column) => {
          const value = row.shown[column.code];
          const shown = value === undefined ? null : show(column, value);
          const problem = findings.find((f) => f.column === column.code);
          return <Fact key={column.code} label={title(column)}>
            {shown ? <span lang={shown.lang}>{shown.text}</span> : problem ? null : <span className="text-muted">{t("blank")}</span>}
            {problem ? <span className="form-error block"><Problem finding={problem} table={table} /></span> : null}
          </Fact>;
        })}</Facts>
        {findings.some((f) => !f.column) ? <p className="form-error">{t("problems.duplicate", { table: "" })}</p> : null}
      </details>}
  </li>;
}

function Problem({ finding, table }: { finding: FormFinding; table: FormTable }) {
  const t = useTranslations("officialForm");
  const listing = table.listed_in?.find((l) => finding.column && finding.column in l.columns);
  return <>{t(`problems.${finding.problem}`, { table: listing?.table ?? "" })}</>;
}

/** The columns of a table as fields. What repeats another row's data is not asked. */
function RowForm({ form, record, table, row, findings = [], href, pending, error, submitLabel, onSubmit, onCancel }: {
  form: OfficialForm; record: FormRecord; table: FormTable; row?: FormRow; findings?: FormFinding[]; href: (table: string) => string;
  pending: boolean; error: unknown; submitLabel: string; onSubmit: (values: Record<string, string>) => void; onCancel?: () => void;
}) {
  const t = useTranslations("officialForm");
  const title = useTitle();
  const id = useId();
  const columns = table.columns.filter((c) => !c.via);
  function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const data = new FormData(e.currentTarget);
    onSubmit(Object.fromEntries(columns.map((c) => [c.code, String(data.get(c.code) ?? "")] as const).filter(([, v]) => v.trim())));
  }
  return <form className="form-grid" onSubmit={submit}>
    {columns.map((column) => {
      const fieldId = `${id}-${column.code}`;
      const problem = findings.find((f) => f.column === column.code);
      const conditional = !column.required && (column.required_when?.length ?? 0) > 0;
      const none = column.type === "reference" && column.table !== table.code && !record.rows.some((r) => r.table === column.table);
      const hint = none ? <Link className="text-link underline" href={href(column.table!)}>{t("firstAdd", { table: column.table! })}</Link>
        : conditional ? t("conditional") : !column.required && !column.key ? t("optional") : undefined;
      return <FormField key={column.code} id={fieldId} label={title(column)} hint={hint} error={problem && !none ? <Problem finding={problem} table={table} /> : undefined}>
        <Control id={fieldId} column={column} value={row?.values[column.code] ?? ""} form={form} record={record} table={table} rowId={row?.id}
          describedBy={hint || problem ? `${fieldId}-hint` : undefined} invalid={Boolean(problem)} />
      </FormField>;
    })}
    <div className="form-actions"><button type="submit" className="button-primary" disabled={pending}>{submitLabel}</button>
      {onCancel ? <button type="button" className="dashboard-button" onClick={onCancel}>{t("cancel")}</button> : null}</div>
    {error ? <ErrorMessage error={error} /> : null}
  </form>;
}

function Control({ id, column, value, form, record, table, rowId, describedBy, invalid }: {
  id: string; column: FormColumn; value: string; form: OfficialForm; record: FormRecord; table: FormTable; rowId?: string; describedBy?: string; invalid: boolean;
}) {
  const t = useTranslations("officialForm");
  const optionName = useOptionName();
  const rowName = useRowName(form);
  const shared = { id, name: column.code, className: "field", defaultValue: value, "aria-describedby": describedBy, "aria-invalid": invalid || undefined };
  if (column.type === "choice") return <select {...shared}><option value="">{t("choose")}</option>
    {form.options[column.options!]!.map((o) => { const name = optionName(o); return <option key={o.code} value={o.code} lang={name.lang}>{name.text}</option>; })}</select>;
  if (column.type === "reference") return <select {...shared} defaultValue={value === rowId ? "self" : value}><option value="">{t("choose")}</option>
    {column.table === table.code ? <option value="self">{t("itself")}</option> : null}
    {record.rows.filter((r) => r.table === column.table && r.id !== rowId).map((r) => <option key={r.id} value={r.id}>{rowName(r)}</option>)}</select>;
  if (column.type === "date") return <input {...shared} type="date" max="9999-12-31" />;
  if (column.type === "integer" || column.type === "money") return <input {...shared} type="number" min={0} step={column.type === "money" ? "0.01" : 1} inputMode={column.type === "money" ? "decimal" : "numeric"} />;
  return <input {...shared} type="text" maxLength={255} autoComplete="off" />;
}
