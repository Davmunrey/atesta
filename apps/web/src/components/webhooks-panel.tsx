"use client";

import Link from "next/link";
import { useFormatter, useTranslations } from "next-intl";
import { type FormEvent, useId, useRef, useState } from "react";
import {
  EVENT_GROUPS, eventKey, useCreateWebhook, useDeliveries, useRemoveWebhook, useResendDelivery, useResumeWebhook, useRotateSecret,
  useTestWebhook, useWebhooks, type Webhook, WEBHOOK_EVENTS, type WebhookDelivery, type WebhookEvent,
} from "@/lib/api/webhooks";
import { Badge } from "@atesta/ui/badge";
import { ErrorMessage } from "@atesta/ui/error-message";
import { Icon } from "@atesta/ui/icons";
import { Empty, LoadError, Loading, Panel } from "@atesta/ui/page-frame";
import { CreateButton, CreatePanel, type CreateState, shownOnce, useCreatePanel } from "./create-panel";
import { SecretOnce } from "./secret-once";

const DELIVERY = { pending: "deliveryPending", delivered: "deliveryDelivered", failed: "deliveryFailed", cancelled: "deliveryCancelled" } as const;
const EVERY: WebhookEvent[] = EVENT_GROUPS.flatMap((group) => [...WEBHOOK_EVENTS[group]]);

/** Addresses Atesta tells about changes, and the form for a new one (api-integrators spec, part
 *  B). Nothing appears while webhooks are off and none was added. */
export function WebhooksPanel({ orgId }: { orgId: string }) {
  const t = useTranslations("integrations.webhooks");
  const hooks = useWebhooks(orgId);
  const adding = useCreatePanel();
  if (hooks.isError) return <Panel title={t("title")}><LoadError error={hooks.error} onRetry={() => void hooks.refetch()} /></Panel>;
  if (!hooks.data || (!hooks.data.enabled && hooks.data.endpoints.length === 0)) return null;
  const { enabled, endpoints, limit } = hooks.data;
  return <>
    <Panel title={t("title")} help={t("help")} actions={enabled && endpoints.length < limit ? <CreateButton panel={adding} secondary>{t("create")}</CreateButton> : null}>
      {enabled ? null : <p className="notice">{t("off")}</p>}
      {endpoints.length === 0 ? <Empty>{t("empty")}</Empty>
        : <div className="table-region" role="group" aria-label={t("title")} tabIndex={0}><table className="w-full text-left">
          <thead><tr><th scope="col">{t("address")}</th><th scope="col">{t("state")}</th><th scope="col"><span className="sr-only">{t("actions")}</span></th></tr></thead>
          <tbody>{endpoints.map((hook) => <WebhookRow key={hook.id} hook={hook} orgId={orgId} enabled={enabled} />)}</tbody>
        </table></div>}
      <p className="text-sm"><Link href="/docs/api#webhooks" className="underline">{t("docs")}</Link></p>
    </Panel>
    {enabled && endpoints.length >= limit ? <p className="text-sm text-muted">{t("full", { limit })}</p> : null}
    {/* Open until the person closes it, also when this one was the last allowed: its secret is shown once. */}
    {adding.open ? <AddWebhook orgId={orgId} panel={adding} /> : null}
  </>;
}

function WebhookRow({ hook, orgId, enabled }: { hook: Webhook; orgId: string; enabled: boolean }) {
  const t = useTranslations("integrations.webhooks");
  const format = useFormatter();
  const change = { test: useTestWebhook(orgId), resume: useResumeWebhook(orgId), rotate: useRotateSecret(orgId), remove: useRemoveWebhook(orgId) };
  const [removing, setRemoving] = useState(false);
  const [log, setLog] = useState(false);
  const when = (value: string) => format.dateTime(new Date(value), { dateStyle: "medium", timeStyle: "short" });
  const named = { name: hook.description };
  const failed = [change.test, change.resume, change.rotate, change.remove].find((m) => m.isError);
  const busy = Object.values(change).some((m) => m.isPending);
  const rotating = hook.previous_secret_until !== null && new Date(hook.previous_secret_until).getTime() > new Date().getTime();
  return <tr>
    <td data-label={t("address")}>{hook.description}
      <span className="block text-sm text-muted font-mono wrap-anywhere">{hook.url}</span>
      <span className="block text-sm text-muted">{hook.events.length === EVERY.length ? t("allEvents") : hook.events.map((e) => t(`event.${eventKey(e)}`)).join(" · ")}</span>
      {rotating ? <span className="block text-sm text-muted">{t("rotating", { date: when(hook.previous_secret_until!) })}</span> : null}
      {change.rotate.data && rotating ? <Secret value={change.rotate.data.secret} /> : null}
      <DeliveryLog hook={hook} orgId={orgId} open={log} setOpen={setLog} canSend={enabled && !hook.paused_at} /></td>
    <td data-label={t("state")}>{hook.paused_at
      ? <><Badge state="webhookPaused">{t("paused")}</Badge><span className="block text-sm text-muted">{t("since", { date: when(hook.paused_at) })} {t(`pausedWhy.${hook.paused_reason ?? "failing"}`)}</span></>
      : hook.failing_since ? <><Badge state="webhookFailing">{t("failing")}</Badge><span className="block text-sm text-muted">{t("since", { date: when(hook.failing_since) })}</span></>
      : <Badge state="webhookActive">{t("active")}</Badge>}</td>
    <td data-label={t("actions")}>
      {removing ? <div className="confirm-row" role="group" aria-label={t("removeNamed", named)}>
        <p>{t("removeAsk")}</p>
        <button type="button" className="button-danger" disabled={busy} onClick={() => change.remove.mutate(hook.id)}>{t("removeConfirm")}</button>
        <button type="button" className="dashboard-button" onClick={() => setRemoving(false)}>{t("cancel")}</button>
      </div> : <div className="form-actions">
        {!enabled ? null : hook.paused_at
          ? <button type="button" className="dashboard-button" disabled={busy} aria-label={t("resumeNamed", named)} onClick={() => change.resume.mutate(hook.id)}>{t("resume")}</button>
          : <button type="button" className="dashboard-button" disabled={busy} aria-label={t("testNamed", named)} onClick={() => change.test.mutate(hook.id, { onSuccess: () => setLog(true) })}>{t("test")}</button>}
        {!enabled || rotating ? null : <button type="button" className="dashboard-button" disabled={busy} aria-label={t("rotateNamed", named)} onClick={() => change.rotate.mutate(hook.id)}>{t("rotate")}</button>}
        <button type="button" className="dashboard-button" disabled={busy} aria-label={t("removeNamed", named)} onClick={() => setRemoving(true)}>{t("remove")}</button>
      </div>}
      {failed ? <ErrorMessage error={failed.error} /> : null}</td>
  </tr>;
}

function DeliveryLog({ hook, orgId, open, setOpen, canSend }: { hook: Webhook; orgId: string; open: boolean; setOpen: (open: boolean) => void; canSend: boolean }) {
  const t = useTranslations("integrations.webhooks");
  const format = useFormatter();
  const log = useDeliveries(orgId, hook.id, open);
  const resend = useResendDelivery(orgId, hook.id);
  const when = (value: string) => format.dateTime(new Date(value), { dateStyle: "medium", timeStyle: "short" });
  const why = (d: WebhookDelivery) => d.last_status_code !== null ? t("answered", { status: String(d.last_status_code) }) : d.last_error ? t(`error.${d.last_error}`) : null;
  return <details className="technical-details" open={open} onToggle={(e) => setOpen(e.currentTarget.open)}>
    <summary>{t("logOf", { name: hook.description })}</summary>
    {!open ? null : log.isPending ? <Loading label={t("loading")} /> : log.isError ? <LoadError error={log.error} onRetry={() => void log.refetch()} />
      : log.data.length === 0 ? <p>{t("logEmpty")}</p>
      : <ol className="webhook-log">{log.data.map((d) => {
        const event = t(`event.${eventKey(d.event_type)}`);
        return <li key={d.id}>
          <Badge state={DELIVERY[d.status]}>{t(`delivery.${d.status}`)}</Badge>
          <span className="webhook-log-what">{event} <span className="tabular-nums text-muted">{[when(d.occurred_at), t("attempts", { count: d.attempts }), why(d), d.next_attempt_at && d.attempts > 0 ? t("next", { date: when(d.next_attempt_at) }) : null].filter(Boolean).join(" · ")}</span></span>
          {canSend && d.status !== "pending" ? <button type="button" className="dashboard-button" disabled={resend.isPending} aria-label={t("resendNamed", { event, date: when(d.occurred_at) })} onClick={() => resend.mutate(d.id)}>{t("resend")}</button> : null}
        </li>;
      })}</ol>}
    {resend.isError ? <ErrorMessage error={resend.error} /> : null}
  </details>;
}

function Secret({ value }: { value: string }) {
  const t = useTranslations("integrations.webhooks");
  return <SecretOnce key={value} value={value} title={t("secretTitle")} help={t("secretHelp")} label={t("secretLabel")} copy={t("copy")} copied={t("copied")} />;
}

function AddWebhook({ orgId, panel }: { orgId: string; panel: CreateState }) {
  const t = useTranslations("integrations.webhooks");
  const create = useCreateWebhook(orgId);
  const ids = { description: useId(), url: useId(), urlHelp: useId(), events: useId() };
  const [events, setEvents] = useState<ReadonlySet<WebhookEvent>>(new Set());
  const [missing, setMissing] = useState(false);
  const sending = useRef(false); // a double click arrives before the button is drawn disabled
  const choose = (next: ReadonlySet<WebhookEvent>) => { setEvents(next); setMissing(false); };
  const toggle = (event: WebhookEvent) => { const next = new Set(events); if (next.has(event)) next.delete(event); else next.add(event); choose(next); };
  function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    if (events.size === 0) { setMissing(true); return; }
    if (sending.current) return;
    sending.current = true;
    const form = e.currentTarget;
    const data = new FormData(form);
    create.mutate({ description: String(data.get("description") ?? ""), url: String(data.get("url") ?? ""), events: EVERY.filter((event) => events.has(event)) },
      { onSuccess: () => { form.reset(); choose(new Set()); }, onSettled: () => { sending.current = false; panel.show(); } });
  }
  return <CreatePanel {...shownOnce(panel, create)} title={t("create")} description={create.data ? undefined : t("createHelp")}>
    {create.data ? <Secret value={create.data.secret} /> : <form onSubmit={submit} className="routine-form">
      <span><label htmlFor={ids.description}>{t("name")}</label><input id={ids.description} name="description" required maxLength={100} placeholder={t("namePlaceholder")} /></span>
      <span className="webhook-url"><label htmlFor={ids.url}>{t("url")}</label>
        <input id={ids.url} name="url" type="url" required maxLength={2000} pattern="https://.+" title={t("urlHelp")} autoComplete="off" spellCheck={false} aria-describedby={ids.urlHelp} />
        <span id={ids.urlHelp} className="text-sm text-muted">{t("urlHelp")}</span></span>
      <fieldset className="routine-form-wide"><legend>{t("events")}</legend>
        <div className="webhook-events">{EVENT_GROUPS.map((group) => <fieldset key={group}><legend>{t(`group.${group}`)}</legend>
          {WEBHOOK_EVENTS[group].map((event) => <span key={event} className="checkbox-row"><input id={`${ids.events}-${event}`} type="checkbox" checked={events.has(event)} onChange={() => toggle(event)} />
            <label htmlFor={`${ids.events}-${event}`}>{t(`event.${eventKey(event)}`)}</label></span>)}</fieldset>)}</div>
        <button type="button" className="dashboard-button" onClick={() => choose(new Set(EVERY))}>{t("every")}</button>
      </fieldset>
      {missing ? <p role="alert" className="routine-form-wide rounded-md border border-danger px-3 py-2 text-danger"><Icon name="overdue" />{t("eventsRequired")}</p> : null}
      <div className="form-actions"><button type="submit" className="button-primary" disabled={create.isPending}>{t("add")}</button></div>
      {create.isError ? <ErrorMessage error={create.error} /> : null}
    </form>}
  </CreatePanel>;
}
