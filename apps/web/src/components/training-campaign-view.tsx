"use client";

import { useFormatter, useTranslations } from "next-intl";
import { useTrainingGuides } from "@/lib/api/employees";
import { type TrainingDetail, useCloseTraining, useTrainingCampaign } from "@/lib/api/routines";
import { type Membership, orgHome, orgTraining } from "@/lib/org";
import { canReviewControls } from "@/lib/permissions";
import { Badge } from "@atesta/ui/badge";
import { ErrorMessage } from "@atesta/ui/error-message";
import { Icon } from "@atesta/ui/icons";
import { LoadError, Loading, PageHeader, Panel } from "@atesta/ui/page-frame";
import { CampaignState } from "./training-view";

/** One training: who confirmed, and closing it into evidence (recorded-routines spec). */
export function TrainingCampaignView({ org, campaignId }: { org: Membership; campaignId: string }) {
  const t = useTranslations("routines.training");
  const query = useTrainingCampaign(org.organization_id, campaignId);
  const close = useCloseTraining(org.organization_id, campaignId);
  const crumbs = [{ label: org.organization_name, href: orgHome(org.organization_id) }, { label: t("title"), href: orgTraining(org.organization_id) }];
  if (query.isPending) return <><PageHeader crumbs={crumbs} title={t("title")} /><Loading label={t("loading")} /></>;
  if (query.isError) return <><PageHeader crumbs={crumbs} title={t("title")} /><LoadError error={query.error} onRetry={() => void query.refetch()} /></>;
  const campaign = query.data;
  const open = campaign.closed_at === null;
  return <div className="panel-grid">
    <PageHeader crumbs={[...crumbs, { label: campaign.title }]} title={campaign.title}
      description={campaign.addressed ? [t("missing", { count: campaign.missing ?? 0 }), campaign.typed ? t("typed", { count: campaign.typed }) : ""].join(" ").trim() : t("count", { count: campaign.acknowledged })}
      actions={open && canReviewControls(org.role)
        ? <button type="button" className="button-primary" disabled={close.isPending} onClick={() => close.mutate()}>{t("close")}</button>
        : <CampaignState campaign={campaign} />} />
    {close.isError ? <ErrorMessage error={close.error} /> : null}
    {close.isSuccess ? <p role="status" className="notice"><Icon name="done" />{t("closedEvidence")}</p> : null}
    <Contents orgId={org.organization_id} campaign={campaign} />
    {campaign.addressed ? <Recipients people={campaign.people} /> : null}
    <Confirmations campaign={campaign} />
  </div>;
}

/** What the training holds, and who it is for. */
function Contents({ orgId, campaign: c }: { orgId: string; campaign: TrainingDetail }) {
  const t = useTranslations("routines.training");
  const guides = useTrainingGuides(orgId);
  return <Panel title={t("includes")}><dl className="record-facts">
    {c.guides.length > 0 ? <div className="fact-wide"><dt>{t("guides")}</dt><dd>{c.guides.map((key) => guides.data?.find((g) => g.key === key)?.title ?? "…").join("\n")}</dd></div> : null}
    {c.policies.length > 0 ? <div className="fact-wide"><dt>{t("policies")}</dt><dd>{c.policies.map((p) => t("policyVersion", { title: p.title, version: p.version })).join("\n")}</dd></div> : null}
    {c.material_url ? <div><dt>{t("ownMaterialShort")}</dt><dd><a href={c.material_url} className="text-link underline" rel="noopener noreferrer" target="_blank">{t("openMaterial")}</a></dd></div> : null}
    <div><dt>{t("whoFor")}</dt><dd>{!c.addressed ? t("anyone") : c.teams.length > 0 ? t("forTeams", { teams: c.teams.join(", ") }) : t("forEveryone")}</dd></div>
    {c.addressed ? <div><dt>{t("reminders")}</dt><dd>{t(`reminds.${c.remind}`)}</dd></div> : null}
  </dl></Panel>;
}

/** Everyone it is for, those who are missing first. */
function Recipients({ people }: { people: TrainingDetail["people"] }) {
  const t = useTranslations("routines.training");
  const format = useFormatter();
  const day = (value: string) => format.dateTime(new Date(value), { dateStyle: "medium" });
  const rank = (p: TrainingDetail["people"][number]) => p.missing ? 0 : p.completed_at ? 2 : p.left ? 3 : 1;
  return <Panel title={t("whoFor")}><div className="table-region" role="group" aria-label={t("whoFor")} tabIndex={0}><table className="w-full text-left">
    <thead><tr><th scope="col">{t("name")}</th><th scope="col">{t("team")}</th><th scope="col">{t("state")}</th><th scope="col">{t("result")}</th><th scope="col">{t("lastMail")}</th></tr></thead>
    <tbody>{[...people].sort((a, b) => rank(a) - rank(b)).map((p) => <tr key={p.email}>
      <td data-label={t("name")}>{p.full_name}<span className="block text-sm break-all text-muted">{p.email}</span></td>
      <td data-label={t("team")}>{p.team || "–"}</td>
      <td data-label={t("state")}>{p.completed_at ? <Badge state="trainingClosed">{t("completedOn", { date: day(p.completed_at) })}</Badge>
        : p.typed_at ? <><Badge state="trainingOpen">{t("typedOn", { date: day(p.typed_at) })}</Badge><span className="block text-sm text-muted">{t("typedNote")}</span></>
        : p.left ? <span className="text-muted">{t("left")}</span> : <Badge state="trainingOpen">{t("notYet")}</Badge>}</td>
      <td data-label={t("result")} className="tabular-nums">{p.attempts === 0 ? "–" : <>{typeof p.correct === "number" && typeof p.total === "number" ? <>{t("score", { correct: p.correct, questions: p.total })} </> : null}
        <span className="text-sm text-muted">{t("attempts", { count: p.attempts })}</span></>}</td>
      <td data-label={t("lastMail")} className="tabular-nums">{p.mailed_at ? day(p.mailed_at) : t("noEmail")}</td>
    </tr>)}</tbody>
  </table></div></Panel>;
}

/** Whoever confirmed; in a training addressed to people, only those it was not addressed to. */
function Confirmations({ campaign: c }: { campaign: TrainingDetail }) {
  const t = useTranslations("routines.training");
  const format = useFormatter();
  const listed = new Set(c.people.map((p) => p.email));
  const rows = c.acknowledgements.filter((a) => !listed.has(a.email));
  if (c.addressed && rows.length === 0) return null;
  const title = t(c.addressed ? "others" : "people");
  return <Panel title={title}>
    {rows.length > 0 ? <p className="text-sm text-muted">{t("typedByAll")}</p> : null}
    {rows.length === 0 ? <p className="text-muted">{t("nobody")}</p>
      : <div className="table-region" role="group" aria-label={title} tabIndex={0}><table className="w-full text-left">
        <thead><tr><th scope="col">{t("name")}</th><th scope="col">{t("email")}</th><th scope="col">{t("when")}</th></tr></thead>
        <tbody>{rows.map((a) => <tr key={a.email}>
          <td data-label={t("name")}>{a.full_name}</td><td data-label={t("email")} className="break-all">{a.email}</td>
          <td data-label={t("when")} className="tabular-nums">{format.dateTime(new Date(a.acknowledged_at), { dateStyle: "medium", timeStyle: "short" })}</td>
        </tr>)}</tbody>
      </table></div>}
  </Panel>;
}
