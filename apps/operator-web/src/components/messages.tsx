"use client";

import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { useFormatter, useTranslations } from "next-intl";
import { type FormEvent, useId } from "react";
import { ErrorMessage } from "@atesta/ui/error-message";
import { Fact, Facts } from "@atesta/ui/facts";
import { FormField } from "@atesta/ui/form";
import { Empty, LoadError, Loading, PageHeader, Panel } from "@atesta/ui/page-frame";
import { useAnswer, useConversation, useInbox } from "@/lib/api/support";
import { canAnswer } from "@/lib/roles";
import { useStaff } from "./portal-shell";

/** What customers wrote to the team (operator-portal spec, "Messages"): the list, or one conversation by its id. */
export function Messages() {
  const t = useTranslations("messages");
  const org = useTranslations("organization");
  const id = useSearchParams().get("id");
  if (!canAnswer(useStaff().role)) return <><PageHeader title={t("title")} /><Empty>{org("notForRole")}</Empty></>;
  return id ? <Conversation id={id} /> : <Inbox />;
}

function useDays() {
  const format = useFormatter();
  return {
    day: (iso: string) => format.dateTime(new Date(`${iso}T00:00:00Z`), { weekday: "long", day: "numeric", month: "long", timeZone: "UTC" }),
    moment: (iso: string) => format.dateTime(new Date(iso), { dateStyle: "medium", timeStyle: "short" }),
  };
}

function Inbox() {
  const t = useTranslations("messages");
  const { day, moment } = useDays();
  const inbox = useInbox();
  return <>
    <PageHeader title={t("title")} description={t("description")} />
    <Panel className="panel-flow">{inbox.isPending ? <Loading />
      : inbox.isError ? <LoadError error={inbox.error} onRetry={() => void inbox.refetch()} />
      : inbox.data.length === 0 ? <Empty>{t("empty")}</Empty>
      : <div className="table-region" role="region" aria-label={t("list")} tabIndex={0}><table className="w-full text-left">
        <thead><tr><th scope="col">{t("organization")}</th><th scope="col">{t("state")}</th><th scope="col">{t("answerBy")}</th><th scope="col">{t("last")}</th></tr></thead>
        <tbody>{inbox.data.map((row) => <tr key={row.id}>
          <td><Link href={`/messages?id=${row.id}`} className="text-link underline">{row.organization_name}</Link></td>
          <td data-label={t("state")}>{t(`states.${row.status}`)}</td>
          <td data-label={t("answerBy")}>{row.answer_by ? day(row.answer_by) : "—"}</td>
          <td data-label={t("last")}>{moment(row.last_at)}</td>
        </tr>)}</tbody>
      </table></div>}
    </Panel>
  </>;
}

function Conversation({ id }: { id: string }) {
  const t = useTranslations("messages");
  const field = useId();
  const { day, moment } = useDays();
  const query = useConversation(id);
  const answer = useAnswer(id);
  const crumbs = [{ label: t("title"), href: "/messages" }];
  if (query.isPending) return <><PageHeader crumbs={crumbs} title={t("title")} /><Loading /></>;
  if (query.isError) return <><PageHeader crumbs={crumbs} title={t("title")} /><LoadError error={query.error} onRetry={() => void query.refetch()} /></>;
  const c = query.data;
  const submit = (e: FormEvent<HTMLFormElement>) => {
    e.preventDefault();
    const form = e.currentTarget;
    answer.mutate(String(new FormData(form).get("body") ?? ""), { onSuccess: () => form.reset() });
  };
  return <>
    <PageHeader crumbs={[...crumbs, { label: c.organization_name }]} title={c.organization_name} />
    <div className="panel-grid panel-grid-main">
      <Panel title={t("conversation")}>
        <ol className="grid gap-6">{c.messages.map((m) => <li key={`${m.written_at}:${m.turn}`} className="grid gap-1">
          <p className="text-sm text-muted">{t(`turns.${m.turn}`)} · <time dateTime={m.written_at}>{moment(m.written_at)}</time></p>
          {m.body ? <p className="whitespace-pre-line wrap-anywhere">{m.body}</p> : null}
        </li>)}</ol>
        <form className="form-grid mt-6" onSubmit={submit}>
          <FormField id={field} label={t("answer")} hint={t("answerHint")} wide>
            <textarea id={field} name="body" className="field" required maxLength={4000} rows={6} aria-describedby={`${field}-hint`} /></FormField>
          {answer.isError ? <ErrorMessage error={answer.error} /> : null}
          <div className="form-actions"><button type="submit" className="button-primary" disabled={answer.isPending}>{t("send")}</button></div>
        </form>
      </Panel>
      <Panel title={t("context")}><Facts>
        <Fact label={t("state")}>{t(`states.${c.status}`)}</Fact>
        {c.answer_by ? <Fact label={t("answerBy")}>{day(c.answer_by)}</Fact> : null}
        <Fact label={t("page")}>{c.page ? <code>{c.page}</code> : "—"}</Fact>
        <Fact label={t("error")}>{c.error_code ? <code>{c.error_code}</code> : "—"}</Fact>
        <Fact label={t("organization")}><Link href={`/organization?id=${c.organization_id}`} className="text-link underline">{t("openOrganization")}</Link></Fact>
      </Facts></Panel>
    </div>
  </>;
}
