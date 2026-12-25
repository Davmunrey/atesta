"use client";

import Link from "next/link";
import { useTranslations } from "next-intl";
import type { components } from "@/lib/api/schema";
import { type Readiness, useSetGoal } from "@/lib/api/register-hooks";
import { orgHome, START_HASH } from "@/lib/org";
import { ErrorMessage } from "@atesta/ui/error-message";
import { CreateButton, CreatePanel, useCreatePanel } from "./create-panel";

type Framework = components["schemas"]["FrameworkSummary"];

/** Which frameworks the organization follows (home-goals spec). Unticking one hides it from the
 *  home, the tasks and Mi trabajo; what is recorded stays. A button of the page, which opens the
 *  list in the side panel: it is chosen once and seldom changed (less-text spec). */
export function FrameworkChoice({ frameworks, readiness, orgId }: { frameworks: Framework[]; readiness: Readiness[]; orgId: string }) {
  const t = useTranslations("cockpit.choice");
  const start = useTranslations("guidedStart");
  const dashboard = useTranslations("dashboard");
  const panel = useCreatePanel();
  const save = useSetGoal(orgId);
  const goals = new Map(readiness.map((r) => [r.key, r]));
  const usable = frameworks.filter((f) => goals.has(f.key));
  const followed = usable.filter((f) => goals.get(f.key)!.followed !== false);
  if (usable.length < 2) return null;
  // Said once when it is true of all of them, as in the list of frameworks.
  const allDraft = usable.every((f) => f.status === "draft");
  return <><CreateButton panel={panel} secondary>{t("open")}</CreateButton><CreatePanel panel={panel} title={t("title")} description={t("help")}>
    {allDraft ? <p className="text-sm text-muted">{dashboard("allDraft")}</p> : null}
    <ul className="framework-choice">{usable.map((f) => {
      const goal = goals.get(f.key)!;
      const on = goal.followed !== false;
      const saving = save.isPending && save.variables?.frameworkKey === f.key;
      return <li key={f.key}><label>
        <input type="checkbox" checked={saving ? !on : on} disabled={save.isPending || (on && followed.length === 1)}
          onChange={() => save.mutate({ frameworkKey: f.key, body: { followed: !on, audit_on: goal.audit_on ?? null } })} />
        <span>{f.name}{f.status === "draft" && !allDraft ? <span className="text-sm text-muted"> · {dashboard("draft")}</span> : null}</span></label></li>;
    })}</ul>
    <p className="text-sm text-muted" role="status">{t("count", { count: followed.length, total: usable.length })}</p>
    {save.isError ? <ErrorMessage error={save.error} /> : null}
    <p><Link href={orgHome(orgId) + START_HASH} className="text-link text-sm action-link">{start("again")}</Link></p>
  </CreatePanel></>;
}
