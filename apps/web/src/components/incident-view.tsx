"use client";

import Link from "next/link";
import { useFormatter, useTranslations } from "next-intl";
import { type FormEvent, useId, useState } from "react";
import { type IncidentClock, type IncidentSituation, useIncident, useIncidentSituations, useIncidentUpdate } from "@/lib/api/routines";
import { BreachPanel } from "./breach-panel";
import { AuthorityReportsPanel } from "./authority-reports-panel";
import { IncidentRatings } from "./incident-exchange";
import { RecordLinkPanels } from "./record-links";
import { SituationText } from "./incident-form";
import { localInput } from "@/lib/today";
import { type Membership, orgFrameworks, orgHome, orgIncidents } from "@/lib/org";
import { canReviewControls, isContributor } from "@/lib/permissions";
import { articleOf } from "@/lib/legal-reference";
import { Badge, ClockBadge } from "@atesta/ui/badge";
import { ErrorMessage } from "@atesta/ui/error-message";
import { Icon } from "@atesta/ui/icons";
import { SidePanel } from "@atesta/ui/overlay";
import { LoadError, Loading, PageHeader, Panel } from "@atesta/ui/page-frame";

/** One incident: its reporting deadlines from pack content, its entries, and closing it. */
export function IncidentView({ org, incidentId }: { org: Membership; incidentId: string }) {
  const t = useTranslations("routines.incidents");
  const format = useFormatter();
  const query = useIncident(org.organization_id, incidentId);
  const update = useIncidentUpdate(org.organization_id, incidentId);
  const situations = useIncidentSituations(org.organization_id).data ?? [];
  const noteId = useId();
  const classifyId = useId();
  const [confirming, setConfirming] = useState(false);
  const [classifying, setClassifying] = useState(false);
  const [addingCase, setAddingCase] = useState(false);
  const crumbs = [{ label: org.organization_name, href: orgHome(org.organization_id) }, { label: t("title"), href: orgIncidents(org.organization_id) }];
  if (query.isPending) return <><PageHeader crumbs={crumbs} title={t("title")} /><Loading label={t("loading")} /></>;
  if (query.isError) return <><PageHeader crumbs={crumbs} title={t("title")} /><LoadError error={query.error} onRetry={() => void query.refetch()} /></>;
  const incident = query.data;
  const open = incident.closed_at === null;
  const canAct = open && isContributor(org.role);
  const time = (value: string) => format.dateTime(new Date(value), { dateStyle: "medium", timeStyle: "short" });
  const title = (c: IncidentClock) => c.title_en;
  const byRef = new Map(incident.clocks.map((c) => [c.ref, c]));
  const unsent = incident.clocks.filter((c) => c.state !== "met").length;
  const others = { count: incident.unfollowed.length, frameworks: format.list(incident.unfollowed.map((f) => f.name)) };
  const close = () => update.mutate({ kind: "closed", note: "" }, { onSettled: () => setConfirming(false) });
  const situationTitle = (ref: string) => situations.find((s) => s.ref === ref)?.title_en ?? ref;
  const order = situations.map((s) => s.ref);
  const recorded = incident.updates.flatMap((u) => u.situation ? [u.situation] : []).sort((a, b) => order.indexOf(a) - order.indexOf(b));
  const offered = situations.filter((s) => s.followed && !recorded.includes(s.ref) && (s.after === null || recorded.includes(s.after)));
  const flags = [incident.significant ? t("significant") : null, incident.personal_data ? t("personalData") : null, ...recorded.map(situationTitle)].filter(Boolean).join(" · ");
  function addNote(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const form = e.currentTarget;
    update.mutate({ kind: "note", note: String(new FormData(form).get("note") ?? "") }, { onSuccess: () => form.reset() });
  }
  function classify(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const at = String(new FormData(e.currentTarget).get("classified_at") ?? "");
    update.mutate({ kind: "classified", classified_at: new Date(at).toISOString(), note: "" });
  }
  const classification = <><p id={`${classifyId}-help`} className="text-sm text-muted">{t("classifiedHelp")}</p><form onSubmit={classify} className="routine-form">
    <span><label htmlFor={classifyId}>{t("classifiedAt")}</label><input id={classifyId} name="classified_at" type="datetime-local" required
      min={localInput(new Date(incident.aware_at))} max={localInput(new Date())} aria-describedby={`${classifyId}-help`} /></span>
    <div className="form-actions"><button type="submit" className="dashboard-button" disabled={update.isPending}>{t("classify")}</button></div>
  </form></>;
  return <div className="panel-grid">
    <PageHeader crumbs={[...crumbs, { label: incident.title }]} title={incident.title}
      description={<>{t("aware")}: {time(incident.aware_at)} · {flags || t("noFlags")}
        {incident.classified_at ? <> · {t("classified", { time: time(incident.classified_at) })}</> : incident.significant ? <> · {t("classificationMissing")}</> : null}</>}
      actions={canAct
        // Sending a notice is the primary action; closing is secondary and asks first while
        // a notice is still unsent (console-unification spec).
        ? confirming ? <span className="confirm-row" role="group" aria-label={t("close")}>
            <span>{unsent > 0 ? t("closeConfirm", { count: unsent }) : t("closeUnfollowed", others)}</span>
            <button type="button" className="button-danger" disabled={update.isPending} onClick={close}>{t("closeAnyway")}</button>
            <button type="button" className="dashboard-button" onClick={() => setConfirming(false)}>{t("cancel")}</button>
          </span>
          : <button type="button" className="dashboard-button" disabled={update.isPending} onClick={() => (unsent + others.count > 0 ? setConfirming(true) : close())}>{t("close")}</button>
        : incident.closed_at ? <Badge state="incidentClosed">{t("closed")}</Badge> : null} />
    {update.isError && !classifying && !addingCase ? <ErrorMessage error={update.error} /> : null}
    {update.isSuccess && !open ? <p role="status" className="notice"><Icon name="done" />{t("closedEvidence")}</p> : null}
    <Panel title={t("clocks")} help={t("clocksHelp")}>
      {/* The time left comes first: what is missing never pushes a deadline down the page. */}
      {incident.clocks.length === 0 ? <p className="text-muted">{t("noClocks")}</p>
        : <div className="table-region" role="group" aria-label={t("clocks")} tabIndex={0}><table className="w-full text-left">
          <thead><tr><th scope="col">{t("clock")}</th><th scope="col">{t("due")}</th><th scope="col">{t("status")}</th></tr></thead>
          <tbody>{incident.clocks.map((c) => <tr key={c.ref}>
            <td data-label={t("clock")}>{title(c)}<span className="block text-sm text-muted">{c.framework_name} · {articleOf(c.requirement) ? t("article", { number: articleOf(c.requirement)! }) : c.requirement}</span></td>
            <td data-label={t("due")} className="tabular-nums">{c.due_at ? time(c.due_at) : "—"}</td>
            <td data-label={t("status")}><ClockStatus clock={c} time={time} waitsFor={c.waits_for ? situationTitle(c.waits_for) : null} />
              {canAct && (c.state === "running" || c.state === "overdue")
                ? <button type="button" className="button-primary clock-action" disabled={update.isPending}
                  onClick={() => update.mutate({ kind: "clock", clock: c.ref, note: "" })}>{t("sent")}<span className="sr-only">{t("sentWhich", { clock: title(c) })}</span></button> : null}</td>
          </tr>)}</tbody>
        </table></div>}
      {others.count > 0 ? <p className="text-sm text-muted mt-4">{t("unfollowed", others)} {canReviewControls(org.role)
        ? t.rich("unfollowedChoose", { ...others, link: (text) => <Link href={orgFrameworks(org.organization_id)} className="text-link underline">{text}</Link> })
        : t("unfollowedAsk", others)}</p> : null}
      {open && incident.classified_at === null && (incident.significant || canAct) ? <div className="grid gap-5 mt-5">
        {incident.significant ? <p className="notice" data-severity="overdue" role="note"><Icon name="overdue" />{t("classificationMissingNotice")}</p> : null}
        {canAct && !incident.significant && !classifying
          ? <p><button type="button" className="dashboard-button" aria-haspopup="dialog" onClick={() => setClassifying(true)}>{t("openClassify")}</button></p> : null}
        {canAct && incident.significant ? <section className="classify-block grid gap-3" aria-labelledby={`${classifyId}-title`}>
          <h3 id={`${classifyId}-title`}>{t("classifyTitle")}</h3>
          {classification}
        </section> : null}
      </div> : null}
      {canAct && offered.length > 0 ? <p className="mt-5"><button type="button" className="dashboard-button" aria-haspopup="dialog" onClick={() => { update.reset(); setAddingCase(true); }}>{t("addSituation")}</button></p> : null}
      {addingCase ? <SidePanel title={t("addSituation")} onClose={() => setAddingCase(false)}>
        <AddSituation offered={offered} aware={incident.aware_at} pending={update.isPending}
          onAdd={(situation, knownAt) => update.mutate({ kind: "situation", situation, known_at: knownAt, note: "" }, { onSuccess: () => setAddingCase(false) })} />
        {update.isError ? <ErrorMessage error={update.error} /> : null}
      </SidePanel> : null}
      {classifying && incident.classified_at === null ? <SidePanel title={t("classifyTitle")} onClose={() => setClassifying(false)}>{classification}{update.isError ? <ErrorMessage error={update.error} /> : null}</SidePanel> : null}
    </Panel>
    <RecordLinkPanels org={org} kind="incident" id={incidentId} />
    <BreachPanel org={org} incident={incident} />
    <IncidentRatings org={org} incident={incident} />
    <AuthorityReportsPanel org={org} incidentId={incidentId} />
    <Panel title={t("updates")}>
      {incident.updates.length === 0 ? <p className="text-muted">{t("noUpdates")}</p>
        : <ol className="update-list">{incident.updates.map((u) => <li key={`${u.recorded_at}:${u.kind}:${u.clock ?? u.situation ?? ""}`}>
          <span className="text-sm text-muted tabular-nums">{time(u.recorded_at)}</span>
          <span>{u.kind === "clock" ? t("kind.clock", { clock: u.clock && byRef.has(u.clock) ? title(byRef.get(u.clock)!) : u.clock ?? "" })
            : u.kind === "situation" ? t("kind.situation", { situation: situationTitle(u.situation ?? ""), time: u.known_at ? time(u.known_at) : "" })
            : u.kind === "classified" ? t("kind.classified", { time: u.classified_at ? time(u.classified_at) : "" }) : u.kind === "rated" ? t("kind.rated", { incidentClass: u.rating?.incident_class ?? "", impact: u.rating?.impact ?? "" }) : t(`kind.${u.kind}`)}
            {u.note ? <span className="block">{u.note}</span> : null}</span>
        </li>)}</ol>}
      {canAct ? <form onSubmit={addNote} className="routine-form">
        <span className="routine-form-wide"><label htmlFor={noteId}>{t("note")}</label><textarea id={noteId} name="note" rows={3} required maxLength={2000} /></span>
        <div className="form-actions"><button type="submit" className="dashboard-button" disabled={update.isPending}>{t("addNote")}</button></div>
      </form> : null}
    </Panel>
  </div>;
}

/** One more case and since when: its deadlines start from that time. */
function AddSituation({ offered, aware, pending, onAdd }: { offered: IncidentSituation[]; aware: string; pending: boolean; onAdd: (ref: string, knownAt: string) => void }) {
  const t = useTranslations("routines.incidents");
  const id = useId();
  function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const data = new FormData(e.currentTarget);
    onAdd(String(data.get("situation")), new Date(String(data.get("known_at"))).toISOString());
  }
  return <form onSubmit={submit} className="routine-form">
    <div className="routine-form-wide situation-list" role="radiogroup" aria-labelledby={id}>
      <p id={id} className="font-medium">{t("situations")}</p>
      {offered.map((s) => <span key={s.ref} className="checkbox-row"><input id={`${id}-${s.ref}`} name="situation" type="radio" value={s.ref} required />
        <label htmlFor={`${id}-${s.ref}`}>{s.title_en}</label><SituationText item={s} /></span>)}
    </div>
    <span className="routine-form-wide"><label htmlFor={`${id}-at`}>{t("knownAt")}</label><input id={`${id}-at`} name="known_at" type="datetime-local" required
      min={localInput(new Date(aware))} max={localInput(new Date())} aria-describedby={`${id}-help`} />
      <span id={`${id}-help`} className="text-sm text-muted">{t("knownAtHelp")}</span></span>
    <div className="form-actions"><button type="submit" className="button-primary" disabled={pending}>{t("recordSituation")}</button></div>
  </form>;
}

function ClockStatus({ clock, time, waitsFor }: { clock: IncidentClock; time: (value: string) => string; waitsFor: string | null }) {
  const t = useTranslations("routines.incidents");
  if (clock.state === "met" && clock.met_at) {
    return clock.late
      ? <Badge state="clockMetLate">{t("metLate", { time: time(clock.met_at) })}</Badge>
      : <Badge state="clockMet">{t("met", { time: time(clock.met_at) })}</Badge>;
  }
  if ((clock.state === "overdue" || clock.state === "running") && clock.due_at) return <ClockBadge dueAt={clock.due_at} />;
  if (clock.state === "overdue") return <Badge state="clockOverdue">{t("late")}</Badge>;
  if (clock.state === "running") return <Badge state="clockRunning">{t("running")}</Badge>;
  return <span className="text-sm text-muted">{waitsFor ? t("waitingFor", { situation: waitsFor }) : t("waiting")}</span>;
}
