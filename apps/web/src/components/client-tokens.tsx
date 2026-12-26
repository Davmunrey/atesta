"use client";

import { useTranslations } from "next-intl";
import { type FormEvent, useEffect, useId, useRef, useState } from "react";
import { type CreatedToken, useCreateClientToken } from "@/lib/api/tokens";
import { csvRows, safe } from "@/lib/document/text";
import { saveFile } from "@/lib/download";
import { useKeepOnBack, useKeepWriting } from "@/lib/keep-writing";
import { type Membership, orgIntegrations } from "@/lib/org";
import { isoToday } from "@/lib/today";
import { ApiError, NetworkError } from "@atesta/ui/api-error";
import { Panel } from "@atesta/ui/page-frame";
import { AccessFields, useAccess } from "./access-fields";
import { ClientPicker, NotDone, type Result } from "./client-picker";

/** Refused or never sent, so there is no token. Anything else, such as a cut, may have come after it was created. */
const refused = (error: unknown) => error instanceof ApiError ? error.status < 500 : error instanceof NetworkError && !error.unconfirmed;

type Made = { org: Membership; token: CreatedToken };

/** From the portfolio: a token for each client picked, one request each. Every client keeps its own,
 *  which it sees and can revoke, so a leaked one opens one client (api-integrators spec, part D). */
export function ClientTokens({ clients }: { clients: Membership[] }) {
  const t = useTranslations("clientTokens");
  const i = useTranslations("integrations");
  const create = useCreateClientToken();
  const access = useAccess();
  const name = useId();
  const [picked, setPicked] = useState<string[]>([]);
  const [made, setMade] = useState<Made[]>([]);
  const [kept, setKept] = useState(0); // how many of them are in a file or on the clipboard
  const [failed, setFailed] = useState<Result[]>([]);
  const [unknown, setUnknown] = useState<Membership[]>([]); // no answer: a token may exist there
  const [progress, setProgress] = useState<number | null>(null);
  const running = useRef(false); // a second press can arrive before React disables the button
  const here = useRef(true);
  useEffect(() => { here.current = true; return () => { here.current = false; }; }, []);
  const busy = progress !== null;
  const unsaved = busy || made.length > kept;
  useKeepWriting(unsaved, t("leave"));
  useKeepOnBack(unsaved, t("leave"));
  async function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    if (running.current) return;
    const chosen = access.read(e.currentTarget);
    if (!chosen) return;
    const body = { name: String(new FormData(e.currentTarget).get("name") ?? ""), ...chosen };
    running.current = true;
    const missed: Result[] = [];
    const lost: Membership[] = [];
    setFailed([]);
    setUnknown([]);
    let done = 0;
    for (const org of clients.filter((c) => picked.includes(c.organization_id))) {
      if (!here.current) return; // nobody would see the next ones
      setProgress(done++);
      try { const token = await create(org.organization_id, body); setMade((now) => [...now, { org, token }]); }
      catch (error) { if (refused(error)) missed.push({ org, error: error as Error }); else lost.push(org); }
    }
    setFailed(missed);
    setUnknown(lost);
    setPicked(missed.map((r) => r.org.organization_id)); // only what failed is left to try again
    setProgress(null);
    running.current = false;
  }
  return <>
    <Panel title={t("formTitle")} help={t("help")}>
      <form className="routine-form" onSubmit={(e) => void submit(e)}>
        <span><label htmlFor={name}>{i("name")}</label><input id={name} name="name" required maxLength={100} placeholder={i("namePlaceholder")} /></span>
        <AccessFields access={access} />
        <ClientPicker clients={clients} picked={picked} onPick={setPicked} disabled={busy} />
        <div className="form-actions"><button type="submit" className="button-primary" disabled={busy || picked.length === 0}>{t("apply", { count: picked.length })}</button></div>
      </form>
      <p role="status">{busy ? t("creating", { done: progress }) : null}</p>
      {!busy && failed.length > 0 ? <NotDone label={t("failed", { count: failed.length })} failed={failed} /> : null}
      {!busy && unknown.length > 0 ? <div role="alert"><p>{t("unknown", { count: unknown.length })}</p>
        <ul className="dossier-list">{unknown.map((org) => <li key={org.organization_id}><a href={orgIntegrations(org.organization_id)} target="_blank" rel="noopener" className="underline">{t("check", { name: org.organization_name })}</a></li>)}</ul></div> : null}
    </Panel>
    {made.length > 0 && !busy ? <TokenList made={made} onKept={() => setKept(made.length)} /> : null}
  </>;
}

/** Every token of this visit, shown once: Grulla keeps only their fingerprints. */
function TokenList({ made, onKept }: { made: Made[]; onKept: () => void }) {
  const t = useTranslations("clientTokens");
  const id = useId();
  const [copied, setCopied] = useState(0);
  const list = useRef<HTMLTextAreaElement>(null);
  useEffect(() => { list.current?.focus(); }, [made.length]); // it is below the form, and shown only now
  // Pasted in a spreadsheet, each line is two cells: a name is never a formula, nor a third cell.
  const lines = made.map(({ org, token }) => `${safe(org.organization_name).replace(/\s+/g, " ")}\t${token.token}`).join("\n");
  async function copy() {
    try { await navigator.clipboard.writeText(lines); setCopied(made.length); onKept(); }
    catch { setCopied(0); } // the text stays selectable for a manual copy
  }
  function download() {
    const columns = [t("organization"), t("organizationId"), t("name"), t("token"), t("expires")];
    const rows = made.map(({ org, token }) => [org.organization_name, org.organization_id, token.name, token.token, token.expires_at.slice(0, 10)]);
    saveFile(new Blob([csvRows([columns, ...rows])], { type: "text/csv;charset=utf-8" }), `api-tokens-${isoToday()}.csv`);
    onKept();
  }
  return <Panel title={t("created", { count: made.length })}>
    <p id={`${id}-once`}>{t("once")}</p>
    <div className="routine-form">
      <span className="routine-form-wide"><label htmlFor={id}>{t("list")}</label>
        <textarea ref={list} id={id} readOnly aria-describedby={`${id}-once`} wrap="off" rows={Math.min(made.length + 1, 12)} className="code-example" value={lines} onFocus={(e) => e.currentTarget.select()} /></span>
      <div className="form-actions"><button type="button" className="button-primary" onClick={download}>{t("download")}</button>
        <button type="button" className="dashboard-button" onClick={() => void copy()}>{copied === made.length ? t("copied") : t("copy")}</button></div>
    </div>
  </Panel>;
}
