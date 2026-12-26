"use client";

import { useFormatter, useTimeZone, useTranslations } from "next-intl";
import { type FormEvent, useEffect, useRef, useState } from "react";
import { CopyButton } from "@/components/copy-button";
import { outgoing, type OutgoingLanguage } from "@/components/outgoing";
import { type CopyContents, type IssuedCopy, newest, packagePath, useCopies, useIssueCopy } from "@/lib/api/copies";
import type { Months } from "@/lib/api/dossier";
import { fileName } from "@/lib/document";
import { localDay } from "@/lib/document/dates";
import { saveFile } from "@/lib/download";
import type { Membership } from "@/lib/org";
import { inGroups } from "@/lib/verifiable-copy";
import { ErrorMessage } from "@atesta/ui/error-message";
import { SidePanel } from "@atesta/ui/overlay";
import { LoadError, Loading } from "@atesta/ui/page-frame";

type Choice = CopyContents | "package";
const CHOICES: Choice[] = ["package", "complete", "applicability"];
const PACKAGE_STARTS = 90_000; // a package that has not joined the list by then did not start
type Props = { org: Membership; language: OutgoingLanguage; frameworkKey: string; frameworkName: string; months: Months };

/** On the dossier: a signed copy that whoever receives it can check without an account (verifiable-dossier spec). */
export function VerifiableCopies(props: Props) {
  const t = useTranslations("verifiable");
  const [open, setOpen] = useState(false);
  return <>
    <button type="button" className="dashboard-button" aria-haspopup="dialog" onClick={() => setOpen(true)}>{t("open")}</button>
    {open ? <SidePanel title={t("title")} description={t("intro")} onClose={() => setOpen(false)}><Copies {...props} /></SidePanel> : null}
  </>;
}

function Copies(props: Props) {
  const { org, frameworkKey } = props;
  const t = useTranslations("verifiable");
  const format = useFormatter();
  const [before, setBefore] = useState<string | null>(null); // the newest copy when a package was asked for
  const [late, setLate] = useState(false);
  const query = useCopies(org.organization_id, frameworkKey, late ? null : before);
  useEffect(() => { // the browser does not tell the page that a download failed: the copy never joins the list
    if (before === null) return;
    const timer = setTimeout(() => setLate(true), PACKAGE_STARTS);
    return () => clearTimeout(timer);
  }, [before]);
  if (query.isPending) return <Loading label={t("loading")} />;
  // A failed refresh keeps the copy just issued on screen: its file exists nowhere else.
  if (query.data === undefined) return <LoadError error={query.error} onRetry={() => void query.refetch()} />;
  const { available, copies } = query.data;
  const issues = org.role === "owner" || org.role === "admin";
  return <>
    {!available ? <p className="notice">{t("unavailable")}</p> : issues ? <Issue {...props} failed={late && newest(query.data) === before} onPackage={(asked) => { setLate(false); setBefore(asked ? newest(query.data) : null); }} /> : <p className="notice">{t("adminsOnly")}</p>}
    <section className="copies-issued" aria-labelledby="copies-issued"><h3 id="copies-issued">{t("issued")}</h3>
      {copies.length === 0 ? <p className="text-muted">{t("noneIssued")}</p>
        : <ul>{copies.map((c) => <li key={c.sha256}>
          <p>{format.dateTime(new Date(c.issued_at), { dateStyle: "long", timeStyle: "short" })} · {typeof c.documents === "number" ? `${t("contents.package")} · ${t("withDocuments", { count: c.documents })}` : t(`contents.${c.contents}`)}</p>
          <p className="copy-fingerprint"><span className="sr-only">{t("fingerprint")}: </span>{inGroups(c.sha256)}</p></li>)}</ul>}
    </section>
  </>;
}

function Issue({ org, language, frameworkKey, frameworkName, months, failed, onPackage }: Props & { failed: boolean; onPackage: (asked: boolean) => void }) {
  const t = useTranslations("verifiable");
  const words = outgoing(language); // the file and its message go to someone else
  const zone = useTimeZone();
  const [contents, setContents] = useState<Choice>("package");
  const [packed, setPacked] = useState(false);
  const nameOf = (copy: IssuedCopy) => fileName({ name: `${words(`verifiable.fileName.${copy.contents}`)} ${frameworkName} ${org.organization_name}`, stamp: localDay(copy.issued_at, zone) }, "json");
  const save = (copy: IssuedCopy) => saveFile(new Blob([JSON.stringify(copy.file)], { type: "application/json" }), nameOf(copy));
  const issue = useIssueCopy(org.organization_id, frameworkKey, months, save);
  // What was pressed goes away, so the focus follows to what took its place.
  const place = useRef<HTMLDivElement>(null);
  const pressed = useRef(false);
  const done = packed || issue.data !== undefined;
  useEffect(() => { if (pressed.current) place.current?.querySelector<HTMLElement>(done ? ".copy-ready" : "input:checked")?.focus(); }, [done]);
  const submit = (e: FormEvent) => { e.preventDefault(); if (contents === "package") return; pressed.current = true; issue.mutate(contents); };
  const again = () => { setPacked(false); onPackage(false); issue.reset(); };
  const packageLink = packagePath(org.organization_id, frameworkKey, months);
  if (packed && failed) return <div ref={place}><p role="alert" className="notice">{t("packageFailed")}</p>
    <div className="form-actions"><button type="button" className="dashboard-button" onClick={again}>{t("another")}</button></div></div>;
  if (done) {
    const message = words(`verifiable.message.${issue.data?.contents ?? "package"}`, { framework: frameworkName, organization: org.organization_name, address: new URL("/verify", window.location.origin).href });
    return <div ref={place}><div className="copy-ready" role="group" aria-labelledby="copy-ready" tabIndex={-1}>
      <p id="copy-ready">{issue.data ? <><strong>{t("ready")}</strong> {t("readyHelp", { file: nameOf(issue.data) })}</> : <><strong>{t("packageStarted")}</strong> {t("packageHelp")}</>}</p>
      <p className="copy-message" lang={language}>{message}</p>
      <CopyButton text={message} label={t("copyMessage")} />
      <div className="form-actions">{issue.data ? <button type="button" className="dashboard-button" onClick={() => save(issue.data)}>{t("saveAgain")}</button> : null}
        <button type="button" className="dashboard-button" onClick={again}>{t("another")}</button></div>
    </div></div>;
  }
  return <div ref={place}><form className="register-form" onSubmit={submit}>
    <fieldset className="copy-contents"><legend>{t("choose")}</legend>
      {CHOICES.map((c) => <label key={c}><input type="radio" name="contents" value={c} checked={contents === c} onChange={() => setContents(c)} />
        <span>{t(`contents.${c}`)}<span className="block text-sm text-muted">{t(`contentsHelp.${c}`)}</span></span></label>)}</fieldset>
    <div className="form-actions">{contents === "package"
      ? <a className="button-primary action-link" href={packageLink} download onClick={() => setTimeout(() => { pressed.current = true; onPackage(true); setPacked(true); })}>{t("create")}</a>
      : <button type="submit" className="button-primary" disabled={issue.isPending}>{t("create")}</button>}</div>
    {issue.isError ? <ErrorMessage error={issue.error} /> : null}
  </form></div>;
}
