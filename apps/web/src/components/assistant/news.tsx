"use client";

import { useFormatter, useTranslations } from "next-intl";
import releases from "@/content/news.json";

type Item = "policies" | "import" | "risks" | "audits" | "continuity" | "governance" | "documents" | "batch"
  | "queue" | "rehearsal" | "verifiable" | "questionnaires" | "connections" | "privacy" | "training" | "trust";

/** What each published version brought, in the reader's words (customer-experience spec). A test holds the newest one
 *  equal to CHANGELOG.md, so a release cannot leave this behind. */
export function News() {
  const t = useTranslations("news");
  const format = useFormatter();
  return releases.map((r) => <section key={r.version} aria-labelledby={r.version} className="assistant-news">
    <h4 id={r.version}>{t("version", { version: r.version.slice(1), date: format.dateTime(new Date(`${r.date}T00:00:00Z`), { dateStyle: "long", timeZone: "UTC" }) })}</h4>
    <ul>{(r.items as Item[]).map((item) => <li key={item}>{t(`items.${item}`)}</li>)}</ul>
  </section>);
}
