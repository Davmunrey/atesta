"use client";

import { useFormatter, useNow, useTranslations } from "next-intl";
import { Component, type ReactNode, useEffect, useId, useRef, useState } from "react";
import { Badge } from "@atesta/ui/badge";
import { DossierDocument } from "@/components/dossier-view";
import { LanguageSelect, type OutgoingLanguage } from "@/components/outgoing";
import { copyKeys } from "@/lib/api/copies";
import type { Dossier } from "@/lib/api/dossier";
import { OwnSample } from "./own-sample";
import { RepeatedDraws } from "./repeated-draws";
import { isZip, openZip, type ZipEntry } from "@/lib/document/unzip";
import { checkCopy, comparePacked, type CopyCheck, documentsOf, inGroups, type ListedDocument, MAX_COPY_BYTES, type Packed, packedCopy, sha256Hex, type VerifiedCopy } from "@/lib/verifiable-copy";

const NAMES = 100; // of the files that the copy does not list: anyone may have made the ZIP
type Result = CopyCheck | { state: "unchecked" | "unreadable" };
const PROVES = ["origin", "whole", "date"] as const;
const NOT = ["truth", "identity", "current", "legal"] as const;

/** The text of the copy, and what travels with it when the file is a ZIP; null for a ZIP that cannot be read. */
async function contentOf(file: File): Promise<{ text: string; packed: ZipEntry[] | null } | null> {
  if (!await isZip(file)) return { text: file.size > MAX_COPY_BYTES ? "" : await file.text(), packed: null };
  try {
    const entries = await openZip(file);
    const copy = packedCopy(entries);
    return { text: copy ? new TextDecoder().decode(await copy.read(MAX_COPY_BYTES)) : "", packed: entries.filter((e) => e !== copy) };
  } catch {
    return null;
  }
}

/** /verify (verifiable-dossier spec): someone with no account checks a copy they were sent. The file is read here,
 *  and only the public keys come from Grulla: nothing about the file leaves the browser. */
export function VerifyCopy() {
  const t = useTranslations("verify");
  const [checked, setChecked] = useState<{ turn: number; file: File; result: Result; packed: ZipEntry[] | null } | null>(null);
  const [busy, setBusy] = useState(false);
  const latest = useRef(0);
  const check = async (file: File) => {
    const turn = ++latest.current;
    setBusy(true);
    let result: Result;
    let packed: ZipEntry[] | null = null;
    try {
      const read = await contentOf(file);
      // Read at every check: a key added since the page opened would make a genuine copy look foreign.
      const keys = read && await copyKeys();
      if (!read || !keys) result = { state: "unreadable" };
      else {
        packed = read.packed;
        result = keys.length === 0 ? { state: "unchecked" } : await checkCopy(read.text, keys);
      }
    } catch {
      result = { state: "unchecked" };
    }
    if (turn !== latest.current) return; // another file was chosen meanwhile
    setBusy(false);
    setChecked({ turn, file, result, packed });
  };
  const result = checked?.result;
  return <>
    <div className="policy-heading verify-heading"><h1 className="page-title">{t("title")}</h1><p>{t("sub")}</p></div>
    <div className="verify">
      <div className="verify-check">
        <FileField label={t(result ? "another" : "choose")} help={t("chooseHelp")} onFiles={([f]) => void check(f!)} />
        <div role="status" className="verify-result" data-state={busy ? undefined : result?.state}>
          {busy ? <p>{t("checking")}</p> : result && checked ? <Answer result={result} name={checked.file.name} /> : null}</div>
        {!busy && result?.state === "unchecked" && checked ? <p className="screen-only"><button type="button" className="button-primary" onClick={() => void check(checked.file)}>{t("retry")}</button></p> : null}
      </div>
      <Limits />
    </div>
    {!busy && checked && result?.state === "authentic" ? <Unreadable key={checked.turn} text={t("state.newer.body")}><Authentic copy={result.copy} sha256={result.sha256} packed={checked.packed} /></Unreadable> : null}
  </>;
}

/** A file, or several, chosen or dropped on it: the browser's own field takes both. */
function FileField({ label, help, multiple, onFiles }: { label: string; help: string; multiple?: boolean; onFiles: (files: File[]) => void }) {
  const id = useId();
  return <div className="verify-file screen-only"><label htmlFor={id}>{label}</label>
    <input id={id} type="file" multiple={multiple} aria-describedby={`${id}-help`} onChange={(e) => { const files = [...(e.target.files ?? [])]; if (files.length > 0) onFiles(files); e.target.value = ""; }} />
    <p id={`${id}-help`} className="text-sm text-muted">{help}</p></div>;
}

const SEVERITY = { authentic: "done", newer: "done", changed: "overdue", unknownKey: "overdue", notACopy: "missing", unreadable: "missing", unchecked: "pending" } as const;

function Answer({ result, name }: { result: Result; name: string }) {
  const t = useTranslations("verify");
  const format = useFormatter();
  const now = useNow();
  if (result.state !== "authentic") return <>
    <Badge severity={SEVERITY[result.state]}>{t(`state.${result.state}.badge`)}</Badge>
    <p className="verify-answer">{t(`state.${result.state}.title`)}</p><p>{t(`state.${result.state}.body`)}</p>
    <p className="text-sm text-muted wrap-anywhere">{name}</p></>;
  const { copy } = result;
  const issued = new Date(copy.dossier.generated_at);
  return <>
    <Badge severity="done">{t("state.authentic.badge")}</Badge>
    <p className="verify-answer">{t("state.authentic.title", { date: format.dateTime(issued, { dateStyle: "long" }), ago: format.relativeTime(issued, now) })}</p>
    <p>{t("state.authentic.body")}</p>
    <dl className="dossier-facts">
      <div><dt>{t("organization")}</dt><dd>{copy.organization}</dd></div>
      <div><dt>{t("framework")}</dt><dd>{copy.dossier.framework_name}</dd></div>
      <div><dt>{t("holds")}</dt><dd>{t(`contents.${copy.contents}`)}</dd></div>
    </dl>
  </>;
}

/** What the check says and what it does not, always in view: it is the reader's to weigh (claims-honesty). */
function Limits() {
  const t = useTranslations("verify");
  return <aside className="verify-limits" aria-label={t("limits")}>
    <div><h2>{t("proves.title")}</h2><ul>{PROVES.map((k) => <li key={k}>{t(`proves.${k}`)}</li>)}</ul></div>
    <div><h2>{t("not.title")}</h2><ul>{NOT.map((k) => <li key={k}>{t(`not.${k}`)}</li>)}</ul></div>
  </aside>;
}

function Authentic({ copy, sha256, packed }: { copy: VerifiedCopy; sha256: string; packed: ZipEntry[] | null }) {
  const t = useTranslations("verify");
  const o = useTranslations("outgoing");
  const [language, setLanguage] = useState<OutgoingLanguage>("en");
  return <>
    {packed ? <PackedDocuments dossier={copy.dossier} files={packed} /> : null}
    {copy.contents === "complete" ? <><OwnSample dossier={copy.dossier} organization={copy.organization} language={language} /><RepeatedDraws samples={copy.dossier.samples ?? []} /><Documents dossier={copy.dossier} /></> : null}
    <section className="verify-dossier" aria-labelledby="copy-content">
      <div className="verify-dossier-head screen-only"><h2 id="copy-content">{t("content")}</h2>
        <LanguageSelect label={o("document")} value={language} onChange={setLanguage} />
        <button type="button" className="dashboard-button" onClick={() => window.print()}>{t("print")}</button></div>
      <DossierDocument d={copy.dossier} language={language} organization={copy.organization} prepared={<PreparedBy by={copy.prepared_by} />}
        fingerprint={<div className="verify-fingerprint"><dt lang="en">{t("fingerprint")}</dt><dd className="copy-fingerprint">{inGroups(sha256)}</dd></div>} />
    </section>
  </>;
}

function PreparedBy({ by }: { by: VerifiedCopy["prepared_by"] }) {
  const t = useTranslations("consultancyBrand");
  return by ? <p><span className="text-sm text-muted">{t("preparedWith")}</span> <strong>{by.name}</strong>{by.contact ? <span className="block text-sm text-muted">{by.contact}</span> : null}</p> : null;
}

/** What came in the same ZIP, once the signature of the copy holds: which of its documents are here, which are
 *  not, and which files it does not list (auditor-package spec). */
function PackedDocuments({ dossier, files }: { dossier: VerifiedCopy["dossier"]; files: ZipEntry[] }) {
  const t = useTranslations("verify.packed");
  const d = useTranslations("verify.document");
  const [done, setDone] = useState(0);
  const [found, setFound] = useState<Packed | null>(null);
  useEffect(() => {
    let waiting = true;
    void comparePacked(dossier, files, (n) => { if (waiting) setDone(n); return waiting; }).then((p) => { if (waiting) setFound(p); });
    return () => { waiting = false; };
  }, [dossier, files]);
  const blocked = found?.here.filter((x) => x.blocked) ?? [];
  return <section className="verify-documents screen-only" aria-labelledby="verify-packed">
    <h2 id="verify-packed">{t("title")}</h2>
    {found === null ? <p className="tabular-nums">{t("comparing", { done: Math.min(done + 1, files.length), files: files.length })}</p> : null}
    <div role="status">{found === null ? null : found.total === 0 ? <p>{t("noneListed")}</p> : <>
      <Badge severity={found.missing.length === 0 ? "done" : "missing"}>{found.missing.length === 0 ? t("all") : t("some", { count: found.missing.length })}</Badge>
      <p>{t("here", { here: found.total - found.missing.length, total: found.total })}</p></>}</div>
    {found && blocked.length > 0 ? <div><Badge severity="overdue">{d("blocked")}</Badge><p className="text-sm text-muted">{t("blockedHelp")}</p>
      <ul className="verify-names">{blocked.map((x) => <li key={`${x.name} ${x.collectedAt}`}>{x.name}</li>)}</ul></div> : null}
    {found && found.missing.length > 0 ? <div><h3>{t("missing")}</h3><p className="text-sm text-muted">{t("missingHelp")}</p>
      <ul className="verify-names">{found.missing.map((x) => <li key={`${x.name} ${x.collectedAt}`}>{t("supports", { name: x.name, count: x.measures.length, measures: x.measures.join(", ") })}</li>)}</ul></div> : null}
    {found && found.foreign.length > 0 ? <div><h3>{t("foreign", { count: found.foreign.length })}</h3><p className="text-sm text-muted">{t("foreignHelp")}</p>
      <ul className="verify-names">{found.foreign.slice(0, NAMES).map((name, i) => <li key={i}>{name}</li>)}{found.foreign.length > NAMES ? <li>{t("more", { count: found.foreign.length - NAMES })}</li> : null}</ul></div> : null}
    {found && found.here.length > 0 ? <details><summary>{t("see")}</summary>
      <ul className="verify-names">{found.here.map((x) => <li key={`${x.name} ${x.collectedAt}`}>{t("supports", { name: x.name, count: x.measures.length, measures: x.measures.join(", ") })}</li>)}</ul></details> : null}
  </section>;
}

type Found = { name: string; listed: ListedDocument[] | null }; // null: it could not be read

/** The documents travel apart from the dossier: each is compared with the SHA-256 that the signed copy lists. */
function Documents({ dossier }: { dossier: Dossier }) {
  const t = useTranslations("verify.document");
  const format = useFormatter();
  const [found, setFound] = useState<Found[]>([]);
  const latest = useRef(0);
  const compare = async (files: File[]) => {
    const turn = ++latest.current;
    const next: Found[] = [];
    for (const file of files) { // one at a time: each is held whole in memory
      try { next.push({ name: file.name, listed: documentsOf(dossier).get(await sha256Hex(await file.arrayBuffer())) ?? [] }); } catch { next.push({ name: file.name, listed: null }); }
    }
    if (turn === latest.current) setFound(next);
  };
  return <section className="verify-documents screen-only" aria-labelledby="verify-documents">
    <h2 id="verify-documents">{t("title")}</h2>
    <FileField label={t("choose")} help={t("help")} multiple onFiles={(files) => void compare(files)} />
    <div role="status">{found.map(({ name, listed }, i) => listed === null ? <p key={i} className="wrap-anywhere">{t("unreadable", { name })}</p> : listed.length === 0
      ? <div key={i}><Badge severity="missing">{t("missing")}</Badge><p className="wrap-anywhere">{t("missingBody", { name })}</p></div>
      : listed.map((x) => <div key={`${i} ${x.name} ${x.collectedAt}`}><Badge severity={x.blocked ? "overdue" : "done"}>{t(x.blocked ? "blocked" : "same")}</Badge>
        <p className="wrap-anywhere">{t("sameBody", { name: x.name, date: format.dateTime(new Date(x.collectedAt), { dateStyle: "long" }), count: x.measures.length, measures: format.list(x.measures, { type: "conjunction" }) })}</p></div>))}</div>
  </section>;
}

/** An authentic copy that this version cannot draw is still authentic: say that, not a blank page. */
class Unreadable extends Component<{ text: string; children: ReactNode }, { failed: boolean }> {
  override state = { failed: false };
  static getDerivedStateFromError() { return { failed: true }; }
  override render() { return this.state.failed ? <p role="alert" className="notice">{this.props.text}</p> : this.props.children; }
}
