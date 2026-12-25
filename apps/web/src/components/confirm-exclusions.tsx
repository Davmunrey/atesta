"use client";

import { useLocale, useTranslations } from "next-intl";
import { type FormEvent, useId, useState } from "react";
import { type Register, toConfirm, useConfirmExclusions } from "@/lib/api/register-hooks";
import { useGuideReference } from "./expected-evidence";
import { usePageShown } from "@/lib/late-answers";
import { EXCLUSIONS_HASH } from "@/lib/org";
import { ErrorMessage } from "@atesta/ui/error-message";
import { SidePanel } from "@atesta/ui/overlay";

/** One function for every render: an inline one would take the focus back each time. */
const focused = (node: HTMLElement | null) => node?.focus();

/** A list this short is read at once; a longer one waits folded, so the button stays near. */
const LISTED = 8;

/**
 * The measures the recorded scope's rules exclude, confirmed by a person in one step
 * (requirement-register spec, issue 621): one line on the page, the review in the side panel. The list and its rule are shown before confirming, and
 * the justification is the person's: Atesta only proposes one (ADR-005).
 */
export function ConfirmExclusions({ register, orgId, frameworkKey, canEdit }: { register: Register; orgId: string; frameworkKey: string; canEdit: boolean }) {
  const t = useTranslations("register.exclusions");
  const english = useLocale() === "en";
  const save = useConfirmExclusions(orgId, frameworkKey);
  const [reason, setReason] = useState<string | null>(null);
  const id = useId();
  // The home links here: the review opens by itself.
  const [open, setOpen] = useState(() => window.location.hash === EXCLUSIONS_HASH);
  const shown = usePageShown();
  const cite = useGuideReference();
  const items = register.items.filter(toConfirm);
  if (items.length === 0) return save.isSuccess ? <p role="status" tabIndex={-1} ref={focused} className="confirm-exclusions">{t("done", { count: save.data.confirmed })}</p> : null;
  const count = items.length;
  // Under a profile every measure reads the same source, named once; its key says nothing to a person.
  const profile = items[0]!.proposal.source;
  const submit = (e: FormEvent) => {
    e.preventDefault();
    save.mutate({ requirement_codes: items.map((i) => i.code), justification: reason ?? t("reason") });
  };
  return <div id={EXCLUSIONS_HASH.slice(1)} className="confirm-exclusions">
    <p>{t("title", { count })}</p>
    <button type="button" className="dashboard-button" aria-haspopup="dialog" onClick={() => setOpen(true)}>{t(canEdit ? "open" : "view")}</button>
    {open && shown ? <SidePanel title={t("title", { count })} onClose={() => setOpen(false)}>
      <p className="text-sm text-muted">{t("help")}{profile ? <> {t("profile", { reference: cite(profile) })}</> : null}</p>
      <details className="exclusion-list" open={count <= LISTED}><summary>{t("list", { count })}</summary>
        <ul>{items.map((i) => {
          const translated = english && i.title_en;
          return <li key={i.code}><span className="requirement-code">{i.code}</span> <span lang={english && !translated ? "es" : undefined}>{translated || i.title_es}</span>
            <span className="text-sm text-muted"> · <span lang="es">{[profile ? null : i.proposal.level, i.proposal.rule].filter(Boolean).join(": ")}</span></span></li>;
        })}</ul></details>
      {canEdit ? <form onSubmit={submit} className="register-form" aria-label={t("title", { count })}>
        <label htmlFor={`${id}-reason`}>{t("justification")}</label>
        <textarea id={`${id}-reason`} required maxLength={2000} rows={3} value={reason ?? t("reason")} onChange={(e) => setReason(e.target.value)} />
        {save.isError ? <ErrorMessage error={save.error} /> : null}
        <div className="form-actions"><button type="submit" className="button-primary" disabled={save.isPending}>{t("confirm", { count })}</button></div>
      </form> : <p className="text-sm text-muted">{t("adminOnly")}</p>}
    </SidePanel> : null}
  </div>;
}
