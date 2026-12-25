"use client";

import { useTranslations } from "next-intl";
import { type FormEvent, useId, useRef, useState } from "react";
import { ErrorMessage } from "@atesta/ui/error-message";
import { LoadError, Loading, Panel } from "@atesta/ui/page-frame";
import { type Brand, type BrandIn, type Write, useBrand, useBrandWrites } from "@/lib/api/brand";
import { FOR_FRAME } from "@/lib/late-answers";
import { toLogo } from "@/lib/logo";
import type { Membership } from "@/lib/org";

/** The logo on its white plate, so a dark one reads on any theme. The name beside it says the same. */
function Logo({ logo }: { logo: string }) {
  // eslint-disable-next-line @next/next/no-img-element -- a small data URL from the API, never an address
  return <span className="brand-plate"><img src={`data:image/png;base64,${logo}`} alt="" /></span>;
}

/** "Preparado con …" on the cover of what an auditor or the management reads (consultancy-brand spec). */
export function PreparedWith({ orgId }: { orgId: string }) {
  const t = useTranslations("consultancyBrand");
  const query = useBrand(orgId);
  // A document must not go out without the name because one request failed: say so, and let them retry.
  if (query.isError) return <div className="screen-only"><LoadError error={query.error} onRetry={() => void query.refetch()} /></div>;
  const brand = query.data;
  if (!brand) return null;
  return <div className="brand-cover">{brand.logo ? <Logo logo={brand.logo} /> : null}
    <p><span className="text-sm text-muted">{t("preparedWith")}</span> <strong>{brand.name}</strong>
      {brand.contact ? <span className="block text-sm text-muted">{brand.contact}</span> : null}</p></div>;
}

/** In the top bar, after the organization: who helps with it, beside the Atesta name. */
export function TopbarBrand({ orgId }: { orgId: string }) {
  const t = useTranslations("consultancyBrand");
  const brand = useBrand(orgId, true, FOR_FRAME).data;
  if (!brand) return null;
  return <span className="topbar-org topbar-brand"><span className="sr-only">{t("preparedWith")} {brand.logo ? brand.name : null}</span>
    {brand.logo ? <Logo logo={brand.logo} /> : <span>{brand.name}</span>}</span>;
}

/** The three fields. The picture is redrawn as a small PNG here; the API checks it again. */
function BrandFields({ value, onChange, onWorking }: {
  value: BrandIn; onChange: (change: (now: BrandIn) => BrandIn) => void; /** While a picture is being redrawn. */ onWorking: (working: boolean) => void;
}) {
  const t = useTranslations("consultancyBrand");
  const id = useId();
  const [unreadable, setUnreadable] = useState(false);
  const latest = useRef(0);
  const pick = async (input: HTMLInputElement) => {
    const file = input.files?.[0];
    if (!file) return;
    const turn = ++latest.current;
    onWorking(true);
    const logo = await toLogo(file);
    if (turn !== latest.current) return; // another picture was chosen meanwhile
    onWorking(false);
    input.value = ""; // so the same file can be chosen again after removing it
    setUnreadable(logo === null);
    if (logo) onChange((now) => ({ ...now, logo }));
  };
  return <>
    <span><label htmlFor={`${id}-name`}>{t("name")}</label>
      <input id={`${id}-name`} required maxLength={80} value={value.name} onChange={(e) => onChange((now) => ({ ...now, name: e.target.value }))} /></span>
    <span><label htmlFor={`${id}-contact`}>{t("contact")}</label>
      <input id={`${id}-contact`} maxLength={120} value={value.contact} aria-describedby={`${id}-contact-help`} onChange={(e) => onChange((now) => ({ ...now, contact: e.target.value }))} />
      <span id={`${id}-contact-help`} className="text-sm text-muted">{t("contactHelp")}</span></span>
    <span><label htmlFor={`${id}-logo`}>{t("logo")}</label>
      <input id={`${id}-logo`} type="file" accept="image/png,image/jpeg,image/webp" aria-describedby={`${id}-logo-help`} onChange={(e) => void pick(e.currentTarget)} />
      <span id={`${id}-logo-help`} className="text-sm text-muted">{t("logoHelp")}</span></span>
    {unreadable ? <p role="alert">{t("logoUnreadable")}</p> : null}
    {value.logo ? <p className="brand-preview"><Logo logo={value.logo} />
      <button type="button" className="dashboard-button" onClick={() => onChange((now) => ({ ...now, logo: null }))}>{t("logoRemove")}</button></p> : null}
  </>;
}

const EMPTY: BrandIn = { name: "", contact: "", logo: null };
const editable = (brand: Brand | null | undefined): BrandIn => brand ? { name: brand.name, contact: brand.contact, logo: brand.logo } : EMPTY;

/** In Settings: the owner sees who appears beside Atesta in this organization, and can take it out. */
export function BrandPanel({ org }: { org: Membership }) {
  const t = useTranslations("consultancyBrand");
  const query = useBrand(org.organization_id);
  if (query.isPending || query.isError) return <Panel title={t("settingsTitle")}>
    {query.isPending ? <Loading label={t("loading")} /> : <LoadError error={query.error} onRetry={() => void query.refetch()} />}</Panel>;
  // Keyed by what is saved, so the form starts from it after each change.
  return <BrandEditor key={query.data?.set_at ?? "none"} org={org} brand={query.data} title={t("settingsTitle")} />;
}

function BrandEditor({ org, brand, title }: { org: Membership; brand: Brand | null; title: string }) {
  const t = useTranslations("consultancyBrand");
  const writes = useBrandWrites();
  const [value, setValue] = useState(editable(brand));
  const [working, setWorking] = useState(false);
  const [state, setState] = useState<{ busy: boolean; error: Error | null }>({ busy: false, error: null });
  const run = async (write: Write) => {
    setState({ busy: true, error: null });
    try { await write(); setState({ busy: false, error: null }); } catch (error) { setState({ busy: false, error: error as Error }); }
  };
  const submit = (e: FormEvent) => { e.preventDefault(); void run(() => writes.set(org.organization_id, value)); };
  return <Panel title={title} className="panel-flow" help={t("settingsHelp")}>
    {brand ? <PreparedWith orgId={org.organization_id} /> : <p className="text-muted">{t("nobody")}</p>}
    <details className="row-section"><summary>{brand ? t("change") : t("add")}</summary>
      <form className="register-form" onSubmit={submit}>
        <BrandFields value={value} onChange={setValue} onWorking={setWorking} />
        <div className="form-actions"><button type="submit" className="button-primary" disabled={state.busy || working}>{t("save")}</button></div>
      </form></details>
    {state.error ? <ErrorMessage error={state.error} /> : null}
    {brand ? <p><button type="button" className="dashboard-button" disabled={state.busy} onClick={() => void run(() => writes.remove(org.organization_id))}>{t("remove", { name: brand.name })}</button></p> : null}
  </Panel>;
}

type Result = { org: Membership; error: Error | null };

/** From the portfolio: one brand for the clients that the person picks, one request for each. */
export function BrandForClients({ clients }: { clients: Membership[] }) {
  const t = useTranslations("consultancyBrand");
  const first = useBrand(clients[0]!.organization_id);
  const writes = useBrandWrites();
  const [typed, setTyped] = useState<BrandIn | null>(null);
  const [picked, setPicked] = useState<string[]>([]);
  const [results, setResults] = useState<Result[]>([]);
  const [busy, setBusy] = useState(false);
  const [working, setWorking] = useState(false);
  const value = typed ?? editable(first.data);
  const saved = results.filter((r) => !r.error);
  const failed = results.filter((r) => r.error);
  const submit = async (e: FormEvent) => {
    e.preventDefault();
    setBusy(true);
    setResults([]);
    const done: Result[] = [];
    for (const org of clients.filter((c) => picked.includes(c.organization_id))) {
      try { await writes.set(org.organization_id, value); done.push({ org, error: null }); } catch (error) { done.push({ org, error: error as Error }); }
      setResults([...done]);
    }
    setPicked(done.filter((r) => r.error).map((r) => r.org.organization_id)); // only what failed is left to try again
    setBusy(false);
  };
  const all = picked.length === clients.length;
  return <Panel title={t("clientsTitle")} help={t("clientsHelp")}>
    <form className="register-form" onSubmit={(e) => void submit(e)}>
      <BrandFields value={value} onChange={(change) => setTyped((now) => change(now ?? editable(first.data)))} onWorking={setWorking} />
      <fieldset disabled={busy}><legend>{t("clients")}</legend>
        <p><button type="button" className="dashboard-button" onClick={() => setPicked(all ? [] : clients.map((c) => c.organization_id))}>{all ? t("pickNone") : t("pickAll")}</button></p>
        <ul className="framework-choice">{clients.map((c) => <li key={c.organization_id}><label>
          <input type="checkbox" checked={picked.includes(c.organization_id)} onChange={() => setPicked((now) => now.includes(c.organization_id) ? now.filter((x) => x !== c.organization_id) : [...now, c.organization_id])} />
          <span>{c.organization_name}</span></label></li>)}</ul></fieldset>
      <p className="text-sm text-muted">{t("replaces")}</p>
      <div className="form-actions"><button type="submit" className="button-primary" disabled={busy || working || picked.length === 0}>{t("apply", { count: picked.length })}</button></div>
    </form>
    <p role="status">{busy ? t("saving", { done: results.length }) : saved.length > 0 ? t("saved", { count: saved.length }) : null}</p>
    {!busy && failed.length > 0 ? <div role="alert"><p>{t("failed", { count: failed.length })}</p>
      <ul className="dossier-list">{failed.map((r) => <li key={r.org.organization_id}>{r.org.organization_name}: <ErrorMessage error={r.error!} /></li>)}</ul></div> : null}
  </Panel>;
}
