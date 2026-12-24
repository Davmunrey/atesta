"use client";

import { useFormatter, useTranslations } from "next-intl";
import type { ReactNode } from "react";
import { useOverview } from "@/lib/api/hooks";

/** A calendar day as recorded, whatever the reader's time zone. */
export function useDay() {
  const format = useFormatter();
  return (iso: string) => format.dateTime(new Date(`${iso}T00:00:00Z`), { dateStyle: "medium", timeZone: "UTC" });
}

/** A key's name as the organization's overview gives it; the key itself when the plan no longer grants it. */
export function useFrameworkName(orgId: string) {
  const overview = useOverview(orgId);
  return (key: string) => overview.data?.frameworks.find((f) => f.key === key)?.name ?? key;
}

/** What a record says, label by label; an empty one reads "not recorded". */
export function RecordFacts({ facts }: { facts: readonly (readonly [string, ReactNode])[] }) {
  const t = useTranslations("routines.audits");
  return <dl className="dossier-facts record-facts">{facts.map(([label, value]) => <div key={label}><dt>{label}</dt><dd className={value ? undefined : "text-muted"}>{value || t("notRecorded")}</dd></div>)}</dl>;
}
