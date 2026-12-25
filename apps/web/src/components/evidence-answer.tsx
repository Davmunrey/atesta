"use client";

import { useFormatter, useMessages, useTranslations } from "next-intl";
import { type FormEvent, useEffect, useId, useState } from "react";
import { type PublicEvidenceRequest, useAnswerEvidence, useEvidenceLink } from "@/lib/api/evidence-requests";
import { EVIDENCE_DRAFT_KEY, EVIDENCE_LINK_KEY } from "@/lib/evidence-link";
import { captureLinkToken, tab } from "@/lib/tab-link";
import { ApiError, messageKey } from "@atesta/ui/api-error";
import { ErrorMessage } from "@atesta/ui/error-message";
import { Icon } from "@atesta/ui/icons";
import { LinkProblem } from "./public-header";

type Draft = { token: string; full_name: string; email: string; statement: string; reference_url: string };

/** What this tab had typed for this same link. */
function savedDraft(token: string): Draft {
  try {
    const draft = JSON.parse(tab.read(EVIDENCE_DRAFT_KEY) ?? "null") as Draft | null;
    if (draft?.token === token) return draft;
  } catch { /* not a draft */ }
  return { token, full_name: "", email: "", statement: "", reference_url: "" };
}

/** The page of who has the proof (evidence-requests spec): no account; one answer, never shown again. */
export function EvidenceAnswer() {
  const t = useTranslations("evidenceLink");
  const errors = useTranslations();
  const messages = useMessages();
  const [token, setToken] = useState<string | null | undefined>(undefined);
  const [sent, setSent] = useState(false);
  // Browser-only state (the fragment), read once after hydration.
  // eslint-disable-next-line react-hooks/set-state-in-effect
  useEffect(() => setToken(captureLinkToken(EVIDENCE_LINK_KEY)), []);
  const link = useEvidenceLink(token ?? null);
  if (token === null) return <LinkProblem title={t("unavailable")}>{t("missing")}</LinkProblem>;
  if (token === undefined || link.isPending) return <p role="status">{t("loading")}</p>;
  if (link.isError) {
    // A refused link (4xx) is the link's problem, not a form error: a malformed token reads as invalid.
    const error = link.error;
    if (!(error instanceof ApiError) || error.status >= 500 || error.status === 429) return <ErrorMessage error={error} />;
    return <LinkProblem title={t("unavailable")}>{errors(messageKey(error.status === 422 ? "evidence.request_link_invalid" : error.code, messages))}</LinkProblem>;
  }
  if (sent) return <section className="flex flex-col gap-4"><h1 className="page-title">{t("sentTitle")}</h1>
    <p role="status" className="notice"><Icon name="done" />{t("sent", { organization: link.data.organization_name })}</p></section>;
  return <AnswerForm token={token} request={link.data} onSent={() => { tab.write(EVIDENCE_DRAFT_KEY, null); setSent(true); }} />;
}

function AnswerForm({ token, request: r, onSent }: { token: string; request: PublicEvidenceRequest; onSent: () => void }) {
  const t = useTranslations("evidenceLink");
  const format = useFormatter();
  const id = useId();
  const send = useAnswerEvidence();
  const [draft, setDraft] = useState(() => savedDraft(token));
  const change = (patch: Partial<Draft>) => { const next = { ...draft, ...patch }; setDraft(next); tab.write(EVIDENCE_DRAFT_KEY, JSON.stringify(next)); };
  function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    send.mutate({ ...draft, reference_url: draft.reference_url.trim() || null }, { onSuccess: onSent });
  }
  return <section className="supplier-answers evidence-answer">
    <h1 className="page-title wrap-anywhere">{r.title}</h1>
    <p>{t("from", { organization: r.organization_name })} {t("until", { date: format.dateTime(new Date(`${r.expires_on}T00:00:00Z`), { dateStyle: "long", timeZone: "UTC" }) })}</p>
    {r.detail ? <p className="action-text">{r.detail}</p> : null}
    <form onSubmit={submit} aria-label={t("form")}>
      <label htmlFor={`${id}-statement`}>{t("answer")}</label>
      <textarea id={`${id}-statement`} rows={6} required maxLength={4000} aria-describedby={`${id}-statement-help`} value={draft.statement} onChange={(e) => change({ statement: e.target.value })} />
      <p id={`${id}-statement-help`} className="text-sm text-muted">{t("answerHelp")}</p>
      <label htmlFor={`${id}-url`}>{t("document")}</label>
      <input id={`${id}-url`} type="url" pattern="https://.+" maxLength={2000} aria-describedby={`${id}-url-help`} value={draft.reference_url} onChange={(e) => change({ reference_url: e.target.value })} />
      <p id={`${id}-url-help`} className="text-sm text-muted">{t("documentHelp")}</p>
      <h2>{t("who")}</h2>
      <label htmlFor={`${id}-name`}>{t("name")}</label><input id={`${id}-name`} required maxLength={200} autoComplete="name" value={draft.full_name} onChange={(e) => change({ full_name: e.target.value })} />
      <label htmlFor={`${id}-email`}>{t("email")}</label><input id={`${id}-email`} type="email" required maxLength={320} autoComplete="email" value={draft.email} onChange={(e) => change({ email: e.target.value })} />
      <p className="text-sm text-muted">{t("privacy", { organization: r.organization_name })}</p>
      <div className="form-actions"><button type="submit" className="button-primary" disabled={send.isPending}>{t("send")}</button></div>
      {send.isError ? <ErrorMessage error={send.error} /> : null}
    </form>
  </section>;
}
