"use client";

import { useTranslations } from "next-intl";
import { Badge } from "@atesta/ui/badge";
import type { Health, OrgState } from "@/lib/api/organizations";

const STATE = { active: "orgActive", suspended: "orgSuspended", closing: "orgClosing" } as const;
const HEALTH = { ok: "healthOk", attention: "healthAttention", pending: "healthPending", none: "healthNone" } as const;

/** An organization's state and its connections' health, from the shared severity mapping. */
export function StateBadge({ state }: { state: OrgState }) {
  return <Badge state={STATE[state]}>{useTranslations("organizations.states")(state)}</Badge>;
}

export function HealthBadge({ health }: { health: Health }) {
  return <Badge state={HEALTH[health]}>{useTranslations("organizations.health")(health)}</Badge>;
}

/** "20 to 49 people", or "No plan set": the default the API names says nothing about its size. */
export function PlanName({ plan, isDefault }: { plan: string; isDefault: boolean }) {
  const t = useTranslations("organizations");
  return <>{t(`plans.${isDefault ? "default" : plan}`)}</>;
}

/** A feature add-on by its name; a framework add-on (a pack id) as the identifier it is. */
export function AddonName({ addon }: { addon: string }) {
  const t = useTranslations("plan.features");
  return t.has(addon) ? <>{t(addon)}</> : <span className="font-mono">{addon}</span>;
}
