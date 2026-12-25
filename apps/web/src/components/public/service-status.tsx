"use client";

import { useFormatter, useLocale, useTranslations } from "next-intl";
import { Badge } from "@atesta/ui/badge";
import { legalEntity } from "@/content/legal-entity";
import { type ServiceIncident, useServiceStatus } from "@/lib/api/service-status";

/** /estado (customer-experience spec): each part of the service and the incidents the team publishes. It is the page for
 *  whoever cannot get in, so it also says what to do when it cannot be read itself. */
export function ServiceStatus() {
  const t = useTranslations("status");
  const query = useServiceStatus();
  const heading = (summary: string) => <div className="policy-heading"><h1 className="page-title">{t("title")}</h1><p role="status">{summary}</p></div>;
  if (query.isPending) return heading(t("loading"));
  const write = <p>{t.rich("write", { email: legalEntity.email, link: (chunks) => <a href={`mailto:${legalEntity.email}`} className="text-link underline">{chunks}</a> })}</p>;
  if (query.isError) return <>{heading(t("unknown"))}<div className="service-status">{write}
    <p><button type="button" className="button-primary" onClick={() => void query.refetch()}>{t("retry")}</button></p></div></>;
  const { parts, open, solved } = query.data;
  return <>
    {heading(open.length > 0 ? t("open", { count: open.length }) : t("calm"))}
    <div className="service-status">
      {open.map((i) => <Incident key={i.id} incident={i} />)}
      <section aria-labelledby="partes">
        <h2 id="partes">{t("parts")}</h2>
        <ul className="service-parts">{parts.map((part) => {
          const now = open.find((i) => i.part === part);
          return <li key={part}><span>{t(`part.${part}`)}</span><Badge severity={now ? SEVERITY[now.severity] : "done"}>{t(now ? now.severity : "fine")}</Badge></li>;
        })}</ul>
      </section>
      <section aria-labelledby="resueltas">
        <h2 id="resueltas">{t("solvedTitle")}</h2>
        {solved.length > 0 ? solved.map((i) => <Incident key={i.id} incident={i} />) : <p className="text-muted">{t("noneSolved")}</p>}
      </section>
      <section aria-labelledby="origen"><h2 id="origen">{t("sourceTitle")}</h2><p>{t("source")}</p>{write}</section>
    </div>
  </>;
}

const SEVERITY = { degraded: "missing", down: "overdue" } as const;

function Incident({ incident }: { incident: ServiceIncident }) {
  const t = useTranslations("status");
  const format = useFormatter();
  const english = useLocale() === "en";
  return <article className="service-incident" aria-labelledby={incident.id}>
    <div className="service-incident-head"><h3 id={incident.id}>{t(`part.${incident.part}`)}</h3>
      <Badge severity={incident.solved_at ? "done" : SEVERITY[incident.severity]}>{t(incident.solved_at ? "state.solved" : incident.severity)}</Badge></div>
    <ol>{incident.updates.map((u) => <li key={u.written_at}>
      <p className="text-sm text-muted">{t(`state.${u.state}`)} · <time dateTime={u.written_at}>{format.dateTime(new Date(u.written_at), { dateStyle: "medium", timeStyle: "short", timeZone: "Europe/Madrid" })}</time></p>
      <p className="whitespace-pre-line wrap-anywhere">{english ? u.body_en : u.body_es}</p>
    </li>)}</ol>
  </article>;
}
