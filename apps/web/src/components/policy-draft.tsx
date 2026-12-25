"use client";

import { useTranslations } from "next-intl";
import { type FormEvent, useId } from "react";
import { useDraftPolicySection } from "@/lib/api/ai";
import type { PolicyText } from "@/lib/api/routines";
import { AiDraftResult } from "./ai-draft";
import { CreatePanel, type CreateState } from "./create-panel";

/** One section of a policy, proposed from what is recorded (ai-drafts spec). Using it opens the editor: nothing is saved here. */
export function PolicyDraftPanel({ orgId, policyId, text, panel, onUse }: { orgId: string; policyId: string; text: PolicyText; panel: CreateState; onUse: (body: string) => void }) {
  const t = useTranslations("routines.policy");
  const ask = useDraftPolicySection(orgId, policyId);
  const id = useId();
  const submit = (e: FormEvent<HTMLFormElement>) => {
    e.preventDefault();
    const data = new FormData(e.currentTarget);
    ask.mutate({ text_number: text.number, section: Number(data.get("section")), wish: String(data.get("wish") ?? "") });
  };
  // Closed, what was written is gone: the next one starts from the policy as it stands then.
  const close = () => { ask.reset(); panel.close(); };
  return <CreatePanel panel={{ ...panel, close }} title={t("aiDraft")} description={t("aiDraftHelp")}>
    <form onSubmit={submit} className="routine-form">
      <span className="routine-form-wide"><label htmlFor={`${id}-section`}>{t("aiSection")}</label>
        <select id={`${id}-section`} name="section" required defaultValue=""><option value="" disabled>{t("aiChoose")}</option>
          {text.sections.map((heading, i) => <option key={i} value={i}>{heading || t("aiBeginning")}</option>)}</select></span>
      <span className="routine-form-wide"><label htmlFor={`${id}-wish`}>{t("aiWish")}</label>
        <textarea id={`${id}-wish`} name="wish" rows={3} maxLength={2000} aria-describedby={`${id}-help`} />
        <span id={`${id}-help`} className="text-sm text-muted">{t("aiWishHelp")}</span></span>
      <div className="form-actions"><button type="submit" className={ask.data?.enough ? "dashboard-button" : "button-primary"} disabled={ask.isPending}>{t("aiAsk")}</button></div>
    </form>
    <AiDraftResult asked={ask} lost={ask.data?.left_out}>{(draft) => <button type="button" className="button-primary" onClick={() => { close(); onUse(draft.body); }}>{t("aiUse")}</button>}</AiDraftResult>
  </CreatePanel>;
}
