"use client";

import { usePathname } from "next/navigation";
import { useFormatter, useTranslations } from "next-intl";
import { type FormEvent, useEffect, useId, useRef, useState } from "react";
import { shownErrorCode } from "@atesta/ui/api-error";
import { Badge } from "@atesta/ui/badge";
import { ErrorMessage } from "@atesta/ui/error-message";
import { Fact, Facts } from "@atesta/ui/facts";
import { legalEntity } from "@/content/legal-entity";
import { useMyId } from "@/lib/api/hooks";
import { type SupportThread, useOpenSupport, useSupport, useSupportTurn, useUnread } from "@/lib/api/support";

const BADGE = { waiting: "questionAnswered", answered: "questionResolved", solved: "questionResolved" } as const;
export type TeamView = "home" | "write" | { thread: string };

/** Where else to write when the app cannot carry the message. */
export function ByEmail() {
  const t = useTranslations("assistant");
  return <p>{t.rich("contact", { email: legalEntity.email, link: (chunks) => <a href={`mailto:${legalEntity.email}`} className="text-link underline">{chunks}</a> })}</p>;
}

/** The team's part of the help panel (customer-experience spec, issue 718): the way to write, and what was said. */
export function TeamHelp({ orgId, view, setView }: { orgId: string; view: TeamView; setView: (view: TeamView) => void }) {
  const t = useTranslations("assistant.team");
  const id = useId();
  const query = useSupport(orgId);
  const { read } = useUnread(orgId, useMyId());
  const thread = typeof view === "object" ? query.data?.threads.find((x) => x.id === view.thread) : undefined;
  useEffect(() => { if (thread) read(thread); }, [thread, read]);
  const service = useTranslations("status");
  if (view === "write") return <Write orgId={orgId} promised={query.data?.answer_by} done={(made) => setView({ thread: made.id })} back={() => setView("home")} />;
  if (thread) return <Conversation key={thread.id} orgId={orgId} thread={thread} back={() => setView("home")} />;
  return <section aria-labelledby={id} className="assistant-team">
    <h3 id={id} className="assistant-subtitle">{t("title")}</h3>
    {query.isError ? <ByEmail /> : <>
      <p className="text-muted">{t("promise")}</p>
      <button type="button" className="assistant-button" onClick={() => setView("write")}>{t("write")}</button>
      {query.data?.threads.length ? <ul className="support-list" aria-label={t("yours")}>{query.data.threads.map((x) => <li key={x.id}>
        <button type="button" className="assistant-flow" onClick={() => setView({ thread: x.id })}>
          <span className="support-first">{x.messages[0]!.body}</span> <Badge state={BADGE[x.status]}>{t(`status.${x.status}`)}</Badge></button></li>)}</ul> : null}
    </>}
    <p className="assistant-links"><a href="/ayuda" className="text-link underline">{service("guide")}</a> <a href="/estado" className="text-link underline">{service("title")}</a></p>
  </section>;
}

function useDayName() {
  const format = useFormatter();
  return (day: string) => format.dateTime(new Date(`${day}T00:00:00Z`), { weekday: "long", day: "numeric", month: "long", timeZone: "UTC" });
}

/** The view that opened takes the focus: its way back is the first thing in it. */
function Back({ onClick }: { onClick: () => void }) {
  const t = useTranslations("assistant");
  const ref = useRef<HTMLButtonElement>(null);
  useEffect(() => ref.current?.focus(), []);
  return <button ref={ref} type="button" className="assistant-button" onClick={onClick}>{t("back")}</button>;
}

function Write({ orgId, promised, done, back }: { orgId: string; promised?: string; done: (thread: SupportThread) => void; back: () => void }) {
  const t = useTranslations("assistant.team");
  const id = useId();
  const day = useDayName();
  const send = useOpenSupport(orgId);
  const page = usePathname().replace(/(.)\/$/, "$1");
  const [code] = useState(shownErrorCode); // as it was when the person came to write
  const submit = (e: FormEvent<HTMLFormElement>) => {
    e.preventDefault();
    send.mutate({ body: String(new FormData(e.currentTarget).get("body") ?? ""), page, error_code: code }, { onSuccess: done });
  };
  return <section aria-labelledby={`${id}-title`} className="assistant-flow-view">
    <Back onClick={back} />
    <h3 id={`${id}-title`} className="assistant-subtitle">{t("write")}</h3>
    <form onSubmit={submit} className="register-form">
      <label htmlFor={id}>{t("message")}</label>
      <textarea id={id} name="body" required maxLength={4000} rows={5} aria-describedby={`${id}-secrets`} />
      <p id={`${id}-secrets`} className="text-sm text-muted">{t("noSecrets")}</p>
      <div className="assistant-result">
        <h4 className="text-sm font-medium">{t("receives")}</h4>
        <Facts>
          <Fact label={t("message")}>{t("asWritten")}</Fact>
          <Fact label={t("page")}><code>{page}</code></Fact>
          {code ? <Fact label={t("error")}><code>{code}</code></Fact> : null}
        </Facts>
        <p className="text-sm text-muted">{t("neverSees")}</p>
      </div>
      {promised ? <p>{t("answerBy", { day: day(promised) })}</p> : null}
      {send.isError ? <ErrorMessage error={send.error} /> : null}
      <div className="form-actions"><button type="submit" className="button-primary" disabled={send.isPending}>{t("send")}</button></div>
    </form>
  </section>;
}

function Conversation({ orgId, thread, back }: { orgId: string; thread: SupportThread; back: () => void }) {
  const t = useTranslations("assistant.team");
  const format = useFormatter();
  const id = useId();
  const day = useDayName();
  const me = useMyId();
  const turn = useSupportTurn(orgId, thread.id);
  const submit = (e: FormEvent<HTMLFormElement>) => {
    e.preventDefault();
    const form = e.currentTarget;
    turn.mutate(String(new FormData(form).get("body") ?? ""), { onSuccess: () => form.reset() });
  };
  return <section aria-labelledby={`${id}-title`} className="assistant-flow-view">
    <Back onClick={back} />
    <h3 id={`${id}-title`} className="assistant-subtitle">{t("conversation")}</h3>
    <p role="status"><Badge state={BADGE[thread.status]}>{t(`status.${thread.status}`)}</Badge>{thread.answer_by ? <> {t("answerBy", { day: day(thread.answer_by) })}</> : null}</p>
    <ol className="question-thread">{thread.messages.map((m) => <li key={m.id} data-turn={m.turn}>
      <p className="text-sm text-muted">{t(m.turn === "solved" ? "wasSolved" : m.turn === "answer" ? "byTeam" : m.written_by === me ? "byYou" : "byColleague")} · <time dateTime={m.written_at}>{format.dateTime(new Date(m.written_at), { dateStyle: "medium", timeStyle: "short" })}</time></p>
      {m.body ? <p className="action-text">{m.body}</p> : null}
    </li>)}</ol>
    <form onSubmit={submit} className="register-form">
      <label htmlFor={id}>{t(thread.status === "solved" ? "reopen" : "add")}</label>
      <textarea id={id} name="body" required maxLength={4000} rows={3} />
      {turn.isError ? <ErrorMessage error={turn.error} /> : null}
      <div className="form-actions"><button type="submit" className="button-primary" disabled={turn.isPending}>{t("send")}</button>
        {thread.status !== "solved" ? <button type="button" className="dashboard-button" disabled={turn.isPending} onClick={() => turn.mutate(null)}>{t("solve")}</button> : null}</div>
    </form>
  </section>;
}
