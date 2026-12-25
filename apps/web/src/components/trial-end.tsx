"use client";

import Link from "next/link";
import { useFormatter, useTranslations } from "next-intl";
import type { Readiness } from "@/lib/api/register-hooks";
import { useExtendTrial, useMembers, useTrial } from "@/lib/api/hooks";
import { type Membership, orgHelp, orgSettings } from "@/lib/org";
import { ErrorMessage } from "@atesta/ui/error-message";
import { Fact, Facts } from "@atesta/ui/facts";
import { Panel } from "@atesta/ui/page-frame";
import { measures } from "./readiness";

/** The home of owners and administrators from 3 days before the trial ends (customer-experience spec): what they
 *  already have, how to go on, and seven more days that an owner takes without asking anybody. */
export function TrialEnd({ org, readiness, evidence }: { org: Membership; readiness: Readiness[]; evidence: number }) {
  const t = useTranslations("trialEnd");
  const format = useFormatter();
  const orgId = org.organization_id;
  const trial = useTrial(orgId).data;
  const members = useMembers(orgId).data;
  const extend = useExtendTrial(orgId);
  if (!trial?.near || !trial.ends_at || org.closure_erase_after) return null;
  const date = format.dateTime(new Date(trial.ends_at), { dateStyle: "long" });
  const sum = (of: (r: Readiness) => number) => readiness.filter((r) => r.assessed > 0).reduce((n, r) => n + of(r), 0);
  const owner = org.role === "owner";
  return <Panel title={t(trial.ended ? "ended" : "ending", { date })} className="panel-flow trial-end">
    <Facts>
      <Fact label={t("measures")}>{t("measuresOf", { count: sum((r) => r.assessed), total: sum(measures) })}</Fact>
      <Fact label={t("evidence")}>{format.number(evidence)}</Fact>
      <Fact label={t("people")}>{members ? format.number(members.length) : "…"}</Fact>
    </Facts>
    <p className="form-actions">
      <Link href={orgHelp(orgId)} className="button-primary action-link">{t("goOn")}</Link>
      {owner && trial.extendable ? <button type="button" className="dashboard-button" disabled={extend.isPending} onClick={() => extend.mutate()}>{t("extend")}</button> : null}
    </p>
    {extend.isError ? <ErrorMessage error={extend.error} /> : null}
    <p className="text-muted">{t(trial.extendable && !owner ? "nothingAdmin" : "nothing")} {owner ? <Link href={orgSettings(orgId)} className="text-link underline">{t("take")}</Link> : null}</p>
  </Panel>;
}
