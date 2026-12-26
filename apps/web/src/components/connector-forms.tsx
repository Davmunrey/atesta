"use client";

import { useTranslations } from "next-intl";
import { type FormEvent, type ReactNode, useId, useState } from "react";
import { ErrorMessage } from "@atesta/ui/error-message";
import { Empty, LoadError, Loading } from "@atesta/ui/page-frame";
import type { Connection } from "@/lib/api/connections";
import { ConnectorLogo } from "./connector-logo";
import { useByHand } from "@/lib/api/by-hand";
import { useConnection } from "@/lib/api/connections";
import { type Connector, type ConnectorDetail, useConnector, useConnectors, useLastScan, useStoreKey } from "@/lib/api/connectors";

const plain = (text: string) => text.normalize("NFD").replace(/\p{M}/gu, "").toLowerCase();

/** The services Grulla reads: the two it guides step by step, then every application with a key. Last,
 *  marked as such, those whose evidence is uploaded by hand; `readable` is false for who cannot connect. */
export function ServiceList({ orgId, readable, guided, onChoose }: { orgId: string; readable: boolean; guided: Pick<Connector, "key" | "name">[]; onChoose: (key: string) => void }) {
  const t = useTranslations("connections");
  const h = useTranslations("byHand");
  const connectors = useConnectors(orgId, readable);
  const byHand = useByHand(orgId);
  const lists = readable ? [connectors, byHand] : [byHand];
  const pending = lists.some((l) => l.isPending);
  const failed = lists.filter((l) => l.isError);
  const [search, setSearch] = useState("");
  const id = useId();
  const words = plain(search).split(/\s+/).filter(Boolean);
  const matches = (name: string, category: string) => words.every((w) => plain(`${name} ${category}`).includes(w));
  const category = (c: string) => t(`categories.${c as "cloud"}`);
  const items = [
    ...(readable ? guided : []).map((s) => ({ ...s, detail: t("guided") })),
    ...(connectors.data?.enabled ? connectors.data.items : []).map((c) => ({ key: c.key, name: c.name, detail: `${category(c.category)} · ${t("checks", { count: c.checks })}` })),
    ...(byHand.data?.services ?? []).map((s) => ({ key: s.key, name: s.name, detail: `${category(s.category)} · ${h("mark")}` })),
  ].filter((s) => matches(s.name, s.detail));
  return <>
    <label htmlFor={id} className="dashboard-search-label">{t("searchService")}</label>
    <input id={id} type="search" className="dashboard-search" value={search} onChange={(e) => setSearch(e.target.value)} autoComplete="off" spellCheck={false} />
    <p className="sr-only" role="status">{pending ? "" : t("servicesFound", { count: items.length })}</p>
    {items.length > 0 ? <ul className="service-list">{items.map((s) => <li key={s.key}>
      <button type="button" onClick={() => onChoose(s.key)}><span className="service-name"><ConnectorLogo provider={s.key} />{s.name}</span><span className="text-sm text-muted">{s.detail}</span></button>
    </li>)}</ul> : pending ? null : <Empty>{t("noService")}</Empty>}
    {pending ? <Loading label={t("loading")} /> : failed[0] ? <LoadError error={failed[0].error} onRetry={() => failed.forEach((l) => void l.refetch())} /> : null}
    {connectors.data?.enabled === false ? <p className="mt-4 text-sm text-muted">{t("keysUnavailable")}</p> : null}
    <p className="service-marks">{t("trademarks")}</p>
  </>;
}

/** The steps in the vendor's own console, then the form for the key they end in. */
export function ConnectKey({ orgId, connector, onDone }: { orgId: string; connector: string; onDone: () => void }) {
  const t = useTranslations("connections");
  const detail = useConnector(orgId, connector);
  if (detail.isPending) return <Loading label={t("loading")} />;
  if (detail.isError) return <LoadError error={detail.error} onRetry={() => void detail.refetch()} />;
  return <><h3 className="service-name"><ConnectorLogo provider={detail.data.key} />{detail.data.name}</h3><Steps connector={detail.data} />
    <KeyForm orgId={orgId} connector={detail.data} onDone={onDone} />
    <Reads connector={detail.data} /></>;
}

/** A new key for a connection that has one; what identifies the account stays once verified. */
export function ReplaceKey({ orgId, connection, onDone }: { orgId: string; connection: Connection; onDone: () => void }) {
  const t = useTranslations("connections");
  const connector = useConnector(orgId, connection.provider);
  const detail = useConnection(orgId, connection.id, true);
  if (connector.isError) return <LoadError error={connector.error} onRetry={() => void connector.refetch()} />;
  if (detail.isError) return <LoadError error={detail.error} onRetry={() => void detail.refetch()} />;
  if (connector.isPending || detail.isPending) return <Loading label={t("loading")} />;
  return <><Steps connector={connector.data} />
    <KeyForm orgId={orgId} connector={connector.data} replacing={{ id: connection.id, account: detail.data.account, pinned: connection.tenant_id !== null }} onDone={onDone} /></>;
}

function Steps({ connector: c }: { connector: ConnectorDetail }) {
  const t = useTranslations("connections");
  return <div className="connector-steps">
    <ol className="setup-steps">{c.setup.map((step) => <li key={step}>{step}</li>)}</ol>
    <p className="text-sm"><a href={c.documentation} className="text-link underline" rel="noopener noreferrer" target="_blank">{t("vendorHelp", { name: c.name })}</a></p>
  </div>;
}

type Replacing = { id: string; account: Record<string, string>; pinned: boolean };

function KeyForm({ orgId, connector: c, replacing, onDone }: { orgId: string; connector: ConnectorDetail; replacing?: Replacing; onDone: () => void }) {
  const t = useTranslations("connections");
  const store = useStoreKey(orgId);
  const id = useId();
  const typed = replacing?.pinned ? [] : c.account;
  function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const data = new FormData(e.currentTarget);
    const values = (kind: string, fields: ConnectorDetail["account"]) => Object.fromEntries(fields.map((f) => [f.id, String(data.get(`${kind}.${f.id}`) ?? "").trim()]));
    store.mutate({
      connector: c.key, ...(replacing ? { connection: replacing.id } : { name: String(data.get("display_name") ?? "").trim() }),
      account: replacing?.pinned ? replacing.account : values("account", c.account), credential: values("credential", c.credential),
    }, { onSuccess: onDone });
  }
  const field = (name: string, label: string, control: ReactNode) => <span key={name}><label htmlFor={`${id}${name}`}>{label}</label>{control}</span>;
  return <form onSubmit={submit} className="routine-form" autoComplete="off">
    {typed.map((f) => field(`account.${f.id}`, f.label, f.choices.length > 0
      ? <select id={`${id}account.${f.id}`} name={`account.${f.id}`} defaultValue={replacing?.account[f.id] ?? f.choices[0]}>{f.choices.map((v) => <option key={v}>{v}</option>)}</select>
      : <input id={`${id}account.${f.id}`} name={`account.${f.id}`} required maxLength={200} defaultValue={replacing?.account[f.id]} autoComplete="off" autoCapitalize="none" spellCheck={false} />))}
    {c.credential.map((f) => field(`credential.${f.id}`, f.label,
      f.multiline
        ? <textarea id={`${id}credential.${f.id}`} name={`credential.${f.id}`} rows={6} required maxLength={4096} autoComplete="off" autoCapitalize="none" spellCheck={false} aria-describedby={`${id}kept`} />
        : <input id={`${id}credential.${f.id}`} name={`credential.${f.id}`} type="password" required maxLength={4096} autoComplete="off" aria-describedby={`${id}kept`} />))}
    {replacing ? null : field("display_name", t("name"), <input id={`${id}display_name`} name="display_name" maxLength={100} placeholder={c.name} />)}
    <p id={`${id}kept`} className="routine-form-wide text-sm text-muted">{t("keyKept")}</p>
    <div className="form-actions"><button type="submit" className="button-primary" disabled={store.isPending}>{t(replacing ? "replaceKeyButton" : "connectKey")}</button></div>
    {store.isError ? <ErrorMessage error={store.error} /> : null}
  </form>;
}

/** What Grulla reads and what it cannot show about the key: said before the key is handed over. */
function Reads({ connector: c }: { connector: ConnectorDetail }) {
  const t = useTranslations("connections");
  return <div className="connector-reads">
    <h3 className="font-medium">{t("reads")}</h3>
    <ul className="dossier-list text-sm">{c.reads.map((r) => <li key={r.id}>{r.title}</li>)}</ul>
    {c.limits.map((limit) => <p key={limit} className="text-sm text-muted">{t(`limits.${limit as "credential_kind_not_readable"}`)}</p>)}
    {c.tested_on === null ? <p className="text-sm text-muted">{t("notTested", { name: c.name })}</p> : null}
  </div>;
}

/** The disclosure of a connected application: why it is not active, and what is read. */
export function ConnectorAccess({ orgId, connection }: { orgId: string; connection: Connection }) {
  const t = useTranslations("connections");
  const connector = useConnector(orgId, connection.provider);
  const detail = useConnection(orgId, connection.id, true);
  const last = detail.data?.last_verification;
  if (connector.isPending || detail.isPending) return <Loading label={t("loading")} />;
  if (connector.isError) return <LoadError error={connector.error} onRetry={() => void connector.refetch()} />;
  if (detail.isError) return <LoadError error={detail.error} onRetry={() => void detail.refetch()} />;
  return <div className="permission-detail">
    {[["keyMissing", last?.missing], ["keyExtra", last?.extra]].map(([label, codes]) => codes && codes.length > 0 ? <div key={label as string}>
      <p className="text-sm font-medium">{t(label as "keyMissing")}</p><ul className="permission-list">{(codes as string[]).map((p) => <li key={p}>{p}</li>)}</ul></div> : null)}
    <Reads connector={connector.data} />
  </div>;
}

const REASONS = {
  "scanning.tenant_mismatch": "keyOtherAccount",
  "scanning.account_already_connected": "keyAccountConnected",
  "scanning.key_unavailable": "keyUnavailable",
} as const;

/** Under the state of a connection whose verification ended without an answer. */
export function WhyNotVerified({ orgId, connectionId }: { orgId: string; connectionId: string }) {
  const t = useTranslations("connections");
  const code = useLastScan(orgId, connectionId, true).data?.error_code;
  if (!code) return null;
  return <span className="block text-sm text-muted">{t(REASONS[code as keyof typeof REASONS] ?? "keyNoAnswer")}</span>;
}
