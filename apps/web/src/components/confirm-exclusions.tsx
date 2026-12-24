"use client";

import { useLocale, useTranslations } from "next-intl";
import { type FormEvent, useEffect, useId, useRef, useState } from "react";
import { type Register, toConfirm, useConfirmExclusions } from "@/lib/api/register-hooks";
import { useGuideReference } from "./expected-evidence";
import { EXCLUSIONS_HASH } from "@/lib/org";
import { ErrorMessage } from "@atesta/ui/error-message";

/**
 * The measures the recorded scope's rules exclude, confirmed by a person in one step
 * (requirement-register spec, issue 621). The list and its rule are shown before confirming, and
 * the justification is the person's: Atesta only proposes one (ADR-005).
 */
export function ConfirmExclusions({ register, orgId, frameworkKey, canEdit }: { register: Register; orgId: string; frameworkKey: string; canEdit: boolean }) {
  const t = useTranslations("register.exclusions");
  const english = useLocale() === "en";
  const save = useConfirmExclusions(orgId, frameworkKey);
  const [reason, setReason] = useState<string | null>(null);
  const id = useId();
  const form = useRef<HTMLFormElement>(null);
  // The home links here, and the browser looks for the anchor before the register has loaded.
  useEffect(() => {
    if (window.location.hash === EXCLUSIONS_HASH) form.current?.scrollIntoView({ block: "start" });
  }, []);
  const cite = useGuideReference();
  const items = register.items.filter(toConfirm);
  if (items.length === 0) return save.isSuccess ? <p role="status">{t("done", { count: save.data.confirmed })}</p> : null;
  const count = items.length;
  // Under a profile every measure reads the same source, named once; its key says nothing to a person.
  const profile = items[0]!.proposal.source;
  const submit = (e: FormEvent) => {
    e.preventDefault();
    save.mutate({ requirement_codes: items.map((i) => i.code), justification: reason ?? t("reason") });
  };
  return <form ref={form} id="exclusions" onSubmit={submit} className="register-form confirm-exclusions" aria-labelledby={`${id}-title`}>
    <h3 id={`${id}-title`}>{t("title", { count })}</h3>
    <p className="text-sm text-muted">{t("help")}{profile ? <> {t("profile", { reference: cite(profile) })}</> : null}</p>
    <details><summary>{t("list", { count })}</summary>
      <ul>{items.map((i) => {
        const translated = english && i.title_en;
        return <li key={i.code}><span className="requirement-code">{i.code}</span> <span lang={english && !translated ? "es" : undefined}>{translated || i.title_es}</span>
          <span className="text-sm text-muted"> · <span lang="es">{[profile ? null : i.proposal.level, i.proposal.rule].filter(Boolean).join(": ")}</span></span></li>;
      })}</ul></details>
    {canEdit ? <>
      <label htmlFor={`${id}-reason`}>{t("justification")}</label>
      <textarea id={`${id}-reason`} required maxLength={2000} rows={2} value={reason ?? t("reason")} onChange={(e) => setReason(e.target.value)} />
      {save.isError ? <ErrorMessage error={save.error} /> : null}
      <div className="form-actions"><button type="submit" className="dashboard-button" disabled={save.isPending}>{t("confirm", { count })}</button></div>
    </> : <p className="text-sm text-muted">{t("adminOnly")}</p>}
  </form>;
}
