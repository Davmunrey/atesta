"use client";

import { useTranslations } from "next-intl";
import { type FormEvent, useEffect, useId, useRef, useState } from "react";
import { type PolicyText, useSavePolicyText, useSingleMutate } from "@/lib/api/routines";
import { fillGaps } from "@/lib/policy-text";
import { ApiError } from "@atesta/ui/api-error";
import { ErrorMessage } from "@atesta/ui/error-message";
import { PolicyChanges, PolicyDocument } from "./policy-document";

type Target = { orgId: string; policyId: string };

const isStale = (error: unknown) => error instanceof ApiError && error.code === "compliance.policy_text_stale";

/** Asks before unsaved writing is lost: closing the tab, or following a link inside the app. */
function useKeepWriting(dirty: boolean, question: string) {
  useEffect(() => {
    if (!dirty) return;
    const unload = (e: BeforeUnloadEvent) => e.preventDefault();
    const click = (e: MouseEvent) => {
      const link = e.target instanceof Element ? e.target.closest("a[href]") : null;
      if (!link || link.getAttribute("target") === "_blank" || e.ctrlKey || e.metaKey || e.shiftKey) return;
      if (!window.confirm(question)) { e.preventDefault(); e.stopPropagation(); }
    };
    window.addEventListener("beforeunload", unload);
    document.addEventListener("click", click, true);
    return () => { window.removeEventListener("beforeunload", unload); document.removeEventListener("click", click, true); };
  }, [dirty, question]);
}

/** What only the customer knows, asked once each and placed everywhere in the text. */
export function GapForm({ orgId, policyId, text }: Target & { text: PolicyText }) {
  const t = useTranslations("routines.policy");
  const save = useSavePolicyText(orgId, policyId);
  const saveOnce = useSingleMutate(save);
  const id = useId();
  const [values, setValues] = useState<Record<string, string>>({});
  const filled = fillGaps(text.body, values);
  useKeepWriting(filled !== text.body && !save.isPending, t("leave"));
  function submit(e: FormEvent) {
    e.preventDefault();
    saveOnce({ body: filled, based_on: text.number, note: "" }, { onSuccess: () => setValues({}) });
  }
  return <section className="policy-gaps" aria-labelledby={`${id}-title`}>
    <h3 id={`${id}-title`}>{t("gapsTitle", { count: text.gaps.length })}</h3>
    <p className="text-sm text-muted">{t("gapsHelp")}</p>
    <form onSubmit={submit} className="routine-form">
      {text.gaps.map((gap, i) => <span key={gap}><label htmlFor={`${id}-${i}`}>{gap || t("gapUnnamed")}</label>
        <input id={`${id}-${i}`} value={values[gap] ?? ""} maxLength={300} onChange={(e) => setValues({ ...values, [gap]: e.target.value })} /></span>)}
      <div className="form-actions"><button type="submit" className="button-primary" disabled={save.isPending || filled === text.body}>{t("gapsSave")}</button></div>
      {save.isError ? <ErrorMessage error={save.error} /> : null}
    </form>
  </section>;
}

/** The whole text, edited by hand. When someone else saved first nothing is lost: the writer sees
 *  the difference and may save theirs as the next text. */
export function PolicyEditor({ orgId, policyId, latest, proposed, onDone }: Target & { latest: PolicyText | null; /** A text to start from instead of the latest: not saved yet. */ proposed?: string; onDone: () => void }) {
  const t = useTranslations("routines.policy");
  const save = useSavePolicyText(orgId, policyId);
  const saveOnce = useSingleMutate(save);
  const ids = { body: useId(), help: useId(), note: useId() };
  const [start] = useState(latest); // the text this edit began from, whatever arrives meanwhile
  const [body, setBody] = useState(proposed ?? latest?.body ?? "");
  const [note, setNote] = useState("");
  const [preview, setPreview] = useState(false);
  const area = useRef<HTMLTextAreaElement>(null);
  useEffect(() => { area.current?.focus(); }, []);
  const dirty = body !== (start?.body ?? "");
  useKeepWriting(dirty && !save.isPending, t("leave"));
  const send = (basedOn: number) => saveOnce({ body, based_on: basedOn, note }, { onSuccess: onDone });
  const stale = isStale(save.error);
  const newer = stale && latest && latest.number !== (start?.number ?? 0) ? latest : null;
  return <form className="routine-form policy-editor" onSubmit={(e) => { e.preventDefault(); send(start?.number ?? 0); }}>
    {preview ? <div className="routine-form-wide"><PolicyDocument body={body} /></div>
      : <span className="routine-form-wide"><label htmlFor={ids.body}>{t("body")}</label>
        <textarea id={ids.body} ref={area} rows={22} required maxLength={60000} value={body} onChange={(e) => setBody(e.target.value)} aria-describedby={ids.help} />
        <span id={ids.help} className="text-sm text-muted">{t("bodyHelp")}</span></span>}
    <span className="routine-form-wide"><label htmlFor={ids.note}>{t("note")}</label><input id={ids.note} value={note} maxLength={500} onChange={(e) => setNote(e.target.value)} /></span>
    <div className="form-actions">
      <button type="submit" className={stale ? "dashboard-button" : "button-primary"} disabled={save.isPending || stale || !dirty || !body.trim()}>{t("save")}</button>
      <button type="button" className="dashboard-button" onClick={() => setPreview(!preview)}>{t(preview ? "previewHide" : "previewShow")}</button>
      <button type="button" className="dashboard-button" onClick={() => { if (!dirty || window.confirm(t("leave"))) onDone(); }}>{t("cancel")}</button>
    </div>
    {save.isError ? <ErrorMessage error={save.error} /> : null}
    {newer ? <div className="routine-form-wide policy-stale">
      <p>{t("staleHelp")}</p>
      <PolicyChanges title={t("mineTitle")} before={newer.body} after={body} />
      <button type="button" className="button-primary" disabled={save.isPending} onClick={() => send(newer.number)}>{t("saveMine")}</button>
    </div> : null}
  </form>;
}
