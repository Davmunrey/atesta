"use client";

import { useFormatter, useTranslations } from "next-intl";
import { useEffect, useRef, useState } from "react";
import { type ByHandDocument, type ByHandService, useByHand, useStopRenewing } from "@/lib/api/by-hand";
import type { components } from "@/lib/api/schema";
import { Badge } from "@atesta/ui/badge";
import { ErrorMessage } from "@atesta/ui/error-message";
import { LoadError, Loading, Panel } from "@atesta/ui/page-frame";
import { ConnectorLogo } from "./connector-logo";
import { EvidenceFileForm } from "./evidence-file";

/** Evidence uploaded by hand from services without a connector (manual-evidence-guides spec, issue 766). */
export const BY_HAND_ID = "by-hand"; // the reminders link here
type Limits = components["schemas"]["FileUploads"];

function useDay() {
  const format = useFormatter();
  return (day: string) => format.dateTime(new Date(`${day}T00:00:00Z`), { dateStyle: "medium", timeZone: "UTC" });
}

/** What to upload from one service, step by step. `open` is the document it starts on. */
export function ByHandGuide({ orgId, service: key, open }: { orgId: string; service: string; open?: string | undefined }) {
  const t = useTranslations("byHand");
  const day = useDay();
  const list = useByHand(orgId);
  // Data first: a refresh that fails must not take away a form half filled in.
  if (!list.data) return list.isError ? <LoadError error={list.error} onRetry={() => void list.refetch()} /> : <Loading label={t("loading")} />;
  const service = list.data.services.find((s) => s.key === key);
  if (!service) return null;
  return <><h3 className="service-name"><ConnectorLogo provider={service.key} />{service.name}</h3>
    <p className="mt-3 text-sm">{t("lead", { name: service.name })}</p>
    <p className="mt-2 text-sm text-muted">{t("care")}</p>
    <div className="by-hand-documents">
      {service.documents.map((d) => <Document key={d.id} orgId={orgId} service={service} document={d} limits={list.data.file_uploads} startOpen={open === d.id} />)}
    </div>
    <p className="text-sm text-muted">{t("readOn", { name: service.name, date: day(service.read_on) })}</p>
  </>;
}

function Document({ orgId, service, document: d, limits, startOpen }: { orgId: string; service: ByHandService; document: ByHandDocument; limits: Limits; startOpen: boolean }) {
  const t = useTranslations("byHand");
  const e = useTranslations("evidence");
  const day = useDay();
  const [uploading, setUploading] = useState(false);
  const [saved, setSaved] = useState(false);
  const button = useRef<HTMLButtonElement>(null);
  const was = useRef(false);
  useEffect(() => { // back to the button that opened the form
    if (!uploading && was.current) button.current?.focus();
    was.current = uploading;
  }, [uploading]);
  return <details className="row-section" open={startOpen}>
    <summary>{d.title}</summary>
    <div className="connector-steps">
      <p className="text-sm">{t("supports", { control: d.control_title, months: d.every_months })}</p>
      {d.needs ? <p className="text-sm">{t("needs", { needs: d.needs })}</p> : null}
      <ol className="setup-steps">{d.steps.map((step) => <li key={step}>{step}</li>)}</ol>
      <p className="text-sm"><a href={d.documentation} className="text-link underline" rel="noopener noreferrer" target="_blank">{t("vendorPage", { name: service.name, title: d.title })}</a></p>
      {d.last ? <p className="text-sm">{t("last", { date: day(d.last.uploaded_on), renew: day(d.last.renew_on) })}</p> : null}
      {saved ? <p role="status">{e("uploaded")}</p> : null}
      {!limits.enabled ? <p className="text-sm text-muted">{t("unavailable")}</p>
        : uploading ? <EvidenceFileForm orgId={orgId} controlKey={d.control_key} limits={limits} guide={{ id: `${service.key}.${d.id}`, title: `${service.name}: ${d.title}` }}
            onDone={(ok) => { setUploading(false); setSaved(ok); }} />
        : <div><button ref={button} type="button" className="dashboard-button" aria-label={t("uploadNamed", { title: d.title })} onClick={() => { setUploading(true); setSaved(false); }}>{e("upload")}</button></div>}
    </div>
  </details>;
}

/** What the organization uploads by hand and when to do it again; nothing until there is some. */
export function ByHandPanel({ orgId, onUpload }: { orgId: string; onUpload: (service: string, document: string) => void }) {
  const t = useTranslations("byHand");
  const list = useByHand(orgId);
  const [stopped, setStopped] = useState("");
  const place = useRef<HTMLDivElement>(null);
  const rows = (list.data?.services ?? []).flatMap((service) => service.documents.flatMap((d) => (d.last ? [{ service, document: d, last: d.last }] : [])));
  const shown = rows.length > 0;
  const failed = list.isError && !list.data;
  useEffect(() => { if (shown && window.location.hash === `#${BY_HAND_ID}`) place.current?.scrollIntoView({ block: "start" }); }, [shown]);
  return <div id={BY_HAND_ID} ref={place} className={shown || failed ? undefined : "sr-only"}>
    {failed ? <Panel title={t("title")}><LoadError error={list.error} onRetry={() => void list.refetch()} /></Panel>
      : shown ? <Panel title={t("title")} help={t("help")}>
        <div className="table-region" role="group" aria-label={t("title")} tabIndex={0}><table className="connections-table w-full text-left">
          <thead><tr><th scope="col">{t("service")}</th><th scope="col">{t("control")}</th><th scope="col">{t("uploaded")}</th><th scope="col">{t("renew")}</th>
            <th scope="col"><span className="sr-only">{t("actions")}</span></th></tr></thead>
          <tbody>{rows.map((r) => <Row key={`${r.service.key}.${r.document.id}`} orgId={orgId} {...r} onUpload={onUpload} onStopped={setStopped} />)}</tbody>
        </table></div>
      </Panel> : null}
    <p className="sr-only" role="status">{stopped}</p>
  </div>;
}

function Row({ orgId, service, document: d, last, onUpload, onStopped }: {
  orgId: string; service: ByHandService; document: ByHandDocument; last: components["schemas"]["LastUpload"];
  onUpload: (service: string, document: string) => void; onStopped: (message: string) => void;
}) {
  const t = useTranslations("byHand");
  const day = useDay();
  const stop = useStopRenewing(orgId);
  const [confirming, setConfirming] = useState(false);
  const title = `${service.name}: ${d.title}`;
  return <tr>
    <td data-label={t("service")}><span className="connection-name"><ConnectorLogo provider={service.key} /><span><span className="font-medium">{service.name}</span>
      <span className="block text-sm text-muted">{d.title}</span></span></span></td>
    <td data-label={t("control")}>{d.control_title}</td>
    <td data-label={t("uploaded")} className="tabular-nums whitespace-nowrap">{day(last.uploaded_on)}</td>
    <td data-label={t("renew")} className="tabular-nums whitespace-nowrap">{last.overdue ? <Badge state="evidenceRenewalLate">{day(last.renew_on)}</Badge> : day(last.renew_on)}</td>
    <td data-label={t("actions")}>
      {confirming ? <span className="confirm-row"><span>{t("confirmStop", { title })}</span>
        <button type="button" className="button-danger" disabled={stop.isPending}
          onClick={() => stop.mutateAsync({ service: service.key, document: d.id }) // the row is gone by then: a callback of mutate would not run
            .then(() => onStopped(t("stopped", { title })), () => setConfirming(false))}>{t("stop")}</button>
        <button type="button" className="dashboard-button" onClick={() => setConfirming(false)}>{t("cancel")}</button></span>
        : <span className="flex flex-wrap items-center gap-2">
          <button type="button" className="dashboard-button" aria-haspopup="dialog" aria-label={t("againNamed", { title })} onClick={() => onUpload(service.key, d.id)}>{t("again")}</button>
          <button type="button" className="dashboard-button" aria-label={t("stopNamed", { title })} onClick={() => setConfirming(true)}>{t("stop")}</button></span>}
      {stop.isError ? <ErrorMessage error={stop.error} /> : null}
    </td>
  </tr>;
}
