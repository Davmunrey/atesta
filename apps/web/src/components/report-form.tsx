"use client";

import { useMessages, useTranslations } from "next-intl";
import { type FormEvent, useEffect, useId, useState } from "react";
import { ApiError, messageKey } from "@atesta/ui/api-error";
import { ErrorMessage } from "@atesta/ui/error-message";
import { Icon } from "@atesta/ui/icons";
import { useReportLink, useSendReport } from "@/lib/api/employees";
import { REPORT_DRAFT_KEY, REPORT_KEY } from "@/lib/employee-link";
import { captureLinkToken, tab } from "@/lib/tab-link";
import { localInput } from "@/lib/today";
import { InLanguage } from "./outgoing";
import { LinkProblem } from "./public-header";

type Draft = { token: string; what: string; noticed_at: string; name: string; contact: string };

/** What this tab had typed for this same link. */
function savedDraft(token: string): Draft {
  try {
    const draft = JSON.parse(tab.read(REPORT_DRAFT_KEY) ?? "null") as Draft | null;
    if (draft?.token === token) return draft;
  } catch { /* not a draft */ }
  return { token, what: "", noticed_at: localInput(new Date()), name: "", contact: "" };
}

/** Something odd, reported by anyone who works there, without an account (employee-training spec). */
export function ReportForm() {
  const t = useTranslations("reportLink");
  const errors = useTranslations();
  const messages = useMessages();
  const [token, setToken] = useState<string | null | undefined>(undefined);
  // Browser-only state (the fragment), read once after hydration.
  // eslint-disable-next-line react-hooks/set-state-in-effect
  useEffect(() => setToken(captureLinkToken(REPORT_KEY)), []);
  const link = useReportLink(token ?? null);
  if (token === null) return <LinkProblem title={t("unavailable")}>{t("missing")}</LinkProblem>;
  if (token === undefined || link.isPending) return <p role="status">{t("loading")}</p>;
  if (link.isError) {
    const error = link.error;
    if (!(error instanceof ApiError) || error.status >= 500 || error.status === 429) return <ErrorMessage error={error} />;
    return <LinkProblem title={t("unavailable")}>{errors(messageKey(error.status === 422 ? "compliance.report_link_invalid" : error.code, messages))}</LinkProblem>;
  }
  const { lang, organization } = link.data;
  return <InLanguage language={lang}><div lang={lang}><Form token={token} organization={organization} /></div></InLanguage>;
}

/** One function for every render: an inline one would take the focus back each time. */
const focused = (node: HTMLElement | null) => node?.focus();

function Form({ token, organization }: { token: string; organization: string }) {
  const t = useTranslations("reportLink");
  const send = useSendReport();
  const id = useId();
  const [draft, setDraft] = useState(() => savedDraft(token));
  const change = (patch: Partial<Draft>) => { const next = { ...draft, ...patch }; setDraft(next); tab.write(REPORT_DRAFT_KEY, JSON.stringify(next)); };
  function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    send.mutate({ ...draft, noticed_at: new Date(draft.noticed_at).toISOString() }, { onSuccess: () => tab.write(REPORT_DRAFT_KEY, null) });
  }
  if (send.isSuccess) return <section className="training-page">
    <h1 className="page-title">{t("sentTitle")}</h1>
    <p role="status" className="notice" tabIndex={-1} ref={focused}><Icon name="done" />{t("sent", { organization })}</p>
    <div className="form-actions"><button type="button" className="dashboard-button" onClick={() => { setDraft(savedDraft(token)); send.reset(); }}>{t("another")}</button></div>
  </section>;
  return <section className="training-page">
    <h1 className="page-title">{t("title")}</h1>
    <p>{t("intro", { organization })}</p>
    <p><strong>{t("urgent")}</strong></p>
    <form onSubmit={submit} className="routine-form report-form" aria-label={t("title")}>
      <span className="routine-form-wide"><label htmlFor={`${id}-what`}>{t("what")}</label>
        <textarea id={`${id}-what`} name="what" rows={5} required maxLength={4000} aria-describedby={`${id}-help`} value={draft.what} onChange={(e) => change({ what: e.target.value })} />
        <span id={`${id}-help`} className="text-sm text-muted">{t("whatHelp")}</span></span>
      <span><label htmlFor={`${id}-when`}>{t("when")}</label><input id={`${id}-when`} name="noticed_at" type="datetime-local" required max={localInput(new Date())} value={draft.noticed_at} onChange={(e) => change({ noticed_at: e.target.value })} /></span>
      <span><label htmlFor={`${id}-name`}>{t("name")}</label><input id={`${id}-name`} name="name" maxLength={200} autoComplete="name" value={draft.name} onChange={(e) => change({ name: e.target.value })} /></span>
      <span><label htmlFor={`${id}-contact`}>{t("contact")}</label><input id={`${id}-contact`} name="contact" maxLength={320} value={draft.contact} onChange={(e) => change({ contact: e.target.value })} /></span>
      <p className="routine-form-wide text-sm text-muted">{t("privacy", { organization })}</p>
      <div className="form-actions"><button type="submit" className="button-primary" disabled={send.isPending}>{t("send")}</button></div>
      {send.isError ? <ErrorMessage error={send.error} /> : null}
    </form>
  </section>;
}
