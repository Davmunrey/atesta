"use client";

import { useFormatter, useTranslations } from "next-intl";
import { type FormEvent, useId, useState } from "react";
import { type AccessReview, useRecordRemovals } from "@/lib/api/routines";
import { isoToday } from "@/lib/today";
import { Badge } from "@atesta/ui/badge";
import { ErrorMessage } from "@atesta/ui/error-message";
import { SidePanel } from "@atesta/ui/overlay";

type Entry = AccessReview["entries"][number];
const OUTCOMES = ["removed", "kept"] as const;
type Outcome = (typeof OUTCOMES)[number];

/** What became of one account that the review decided to remove: what a later reading of the system says
 *  (issue 858) and what a person recorded (issue 815). */
export function Removal({ entry: { account, removal, check, fate }, onRecord }: { entry: Entry; onRecord?: () => void }) {
  const t = useTranslations("routines.access.removals");
  const format = useFormatter();
  const read = check ? format.dateTime(new Date(check.read_at), { dateStyle: "medium" }) : "";
  const gone = fate === "read" ? <Badge state="removalRecorded">{t("gone", { date: read })}</Badge> : null;
  const back = check?.gone_at ? <span className="block text-sm text-muted">{t("wasGone", { date: format.dateTime(new Date(check.gone_at), { dateStyle: "medium" }) })}</span> : null;
  const seen = check && check.state !== "gone" && (fate === "pending" || (fate === "recorded" && check.state !== "listed"))
    ? <span className="block text-sm text-muted">{t(`seen.${check.state}`, { date: read })}</span> : null;
  if (!removal) return gone ? <>{gone}{onRecord ? <button type="button" className="action-link block" aria-label={t("addFor", { account })} onClick={onRecord}>{t("add")}</button> : null}</> : <><Badge state="removalMissing">{t("missing")}</Badge>{seen}{back}</>;
  const date = format.dateTime(new Date(`${removal.done_on}T00:00:00Z`), { dateStyle: "medium", timeZone: "UTC" });
  const said = <span className="block text-sm">{t("saidRemoved", { date })}</span>;
  return <>
    {gone ? <>{gone}{said}</> : fate === "contradicted" ? <><Badge state="removalContradicted">{t(back ? "back" : "contradicted", { date: read })}</Badge>{back}{said}</>
      : <Badge state="removalRecorded">{t(`done.${removal.outcome}`, { date })}</Badge>}
    {seen}
    <span className="block text-sm typed-lines">{removal.note}</span>
    <span className="flex flex-wrap items-center gap-x-4">
      {removal.reference_url ? <a href={removal.reference_url} className="text-link underline text-sm" rel="noopener noreferrer" target="_blank">{t("proof")}</a> : null}
      {onRecord ? <button type="button" className="action-link" aria-label={t("correctFor", { account })} onClick={onRecord}>{t("correct")}</button> : null}
    </span>
  </>;
}

/** One record for the accounts chosen. None is chosen beforehand when there are several: each tick
 *  says that somebody checked that account. */
export function RecordRemovals({ orgId, reviewId, entries, onClose }: { orgId: string; reviewId: string; entries: Entry[]; onClose: () => void }) {
  const t = useTranslations("routines.access.removals");
  const id = useId();
  const save = useRecordRemovals(orgId, reviewId);
  const [picked, setPicked] = useState<string[]>(entries.length === 1 ? [entries[0]!.id] : []);
  const [outcome, setOutcome] = useState<Outcome>("removed");
  const today = isoToday();
  const chosen = entries.filter((e) => picked.includes(e.id)).map((e) => e.id); // not one that somebody else recorded meanwhile
  const toggle = (entry: string) => setPicked((now) => now.includes(entry) ? now.filter((x) => x !== entry) : [...now, entry]);
  const submit = (e: FormEvent<HTMLFormElement>) => {
    e.preventDefault();
    const data = new FormData(e.currentTarget);
    save.mutate({ entry_ids: chosen, outcome, done_on: String(data.get("done_on")), note: String(data.get("note")), reference_url: String(data.get("reference_url") ?? "") || null }, { onSuccess: onClose });
  };
  return <SidePanel title={t("record")} description={t("help")} onClose={onClose}>
    <form onSubmit={submit} className="register-form">
      <fieldset><legend>{t("which")}</legend>
        {entries.length > 1 ? <button type="button" className="action-link" onClick={() => setPicked(entries.map((e) => e.id))}>{t("all")}</button> : null}
        <div className="risk-choices">{entries.map((e) => <label key={e.id} className="checkbox-row"><input type="checkbox" checked={picked.includes(e.id)} onChange={() => toggle(e.id)} />
          <span>{e.account}{e.detail ? <span className="text-muted"> · {e.detail}</span> : null}</span></label>)}</div></fieldset>
      <fieldset><legend>{t("outcome")}</legend>
        {OUTCOMES.map((o) => <label key={o} className="radio"><input type="radio" name="outcome" value={o} checked={outcome === o} onChange={() => setOutcome(o)} />{t(`outcomes.${o}`)}</label>)}</fieldset>
      <label htmlFor={`${id}-on`}>{t(`on.${outcome}`)}</label>
      <input id={`${id}-on`} name="done_on" type="date" required defaultValue={today} max={today} />
      <label htmlFor={`${id}-note`}>{t(`note.${outcome}`)}</label>
      <textarea id={`${id}-note`} name="note" required maxLength={1000} rows={3} aria-describedby={`${id}-note-help`} />
      <p id={`${id}-note-help`} className="text-sm text-muted">{t(`noteHelp.${outcome}`)}</p>
      <label htmlFor={`${id}-link`}>{t("link")}</label>
      <input id={`${id}-link`} name="reference_url" type="url" pattern="https://.*" maxLength={2000} />
      {save.isError ? <ErrorMessage error={save.error} /> : null}
      <div className="form-actions"><button type="submit" className="button-primary" disabled={save.isPending || chosen.length === 0}>{t("save")}</button></div>
    </form>
  </SidePanel>;
}
