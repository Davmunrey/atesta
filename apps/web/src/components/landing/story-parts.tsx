"use client";

import { useFormatter, useTranslations } from "next-intl";
import type { Ref } from "react";
import { BrandMark } from "@atesta/ui/brand-mark";
import fixture from "@/content/landing-fixture.json";
import type { HeroMeasure, StoryCatalog, StoryMeasure } from "@/lib/catalog/ens-story";
import { AssessmentState, OfficialText } from "../measure-sheet";

/** The pieces the story shows (landing-legal amendment A6), shared by the moving stage and by the
 *  static page that reduced motion gets. */

export const CATEGORIES = ["BÁSICA", "MEDIA", "ALTA"] as const;
export type CategoryIndex = 0 | 1 | 2;
export type MeasureStatus = "implemented" | "partial" | "missing" | "na" | "pending";

/** The sample organization's record. Measures the table does not ask for in its category are "na". */
export function sampleStatus({ code, applies }: StoryMeasure): MeasureStatus {
  const { partial, missing, pending } = fixture.story;
  if (!applies[CATEGORIES.indexOf(fixture.category as (typeof CATEGORIES)[number])]) return "na";
  return partial.includes(code) ? "partial" : missing.includes(code) ? "missing" : pending.includes(code) ? "pending" : "implemented";
}

/** The static map: the measures in their official groups. Decorative, as the copy says the same. */
export function MeasureMap({ story, category, status = false }: { story: StoryCatalog; category?: CategoryIndex; status?: boolean }) {
  return <div className="story-static story-map" aria-hidden="true">{story.groups.map((group) => <div key={group.prefix}>
    <p className="story-group" lang="es">{group.title}</p>
    <div className="story-map-tiles">{story.measures.filter((m) => m.group === group.prefix).map((m) => <span key={m.code} className="story-tile"
      data-off={category === undefined ? undefined : !m.applies[category]} data-status={status ? sampleStatus(m) : undefined}><span>{m.code}</span></span>)}</div>
  </div>)}</div>;
}

/** One measure: the law's clause, then what the organization records about it (sample data). */
export function MeasureCard({ measure, className = "", ref }: { measure: HeroMeasure; className?: string; ref?: Ref<HTMLDivElement> }) {
  const t = useTranslations("landing");
  const register = useTranslations("register");
  return <div ref={ref} className={`story-card ${className}`} aria-hidden="true">
    <div className="story-card-head"><p><span className="lv-code">{measure.code}</span> <strong lang="es">{measure.title}</strong></p><AssessmentState state="partially_implemented" /></div>
    <p className="story-card-label">{t("view.hero.excerpt")}</p>
    <OfficialText text={measure.paragraphs.slice(-1)} lang="es" highlightLast />
    <div className="story-card-record">
      <p className="story-card-label">{register("yourAssessment")} <span className="story-sample">{t("sample")}</span></p>
      <p>{t("view.hero.note")}</p>
      <p className="story-card-owner"><span>{register("owner")}</span> {t("view.hero.ownerValue")}</p>
    </div>
  </div>;
}

/** The dossier's cover, with the signature still to come. */
export function DossierCard({ className = "", ref }: { className?: string; ref?: Ref<HTMLDivElement> }) {
  const t = useTranslations("landing");
  const format = useFormatter();
  return <div ref={ref} className={`story-dossier ${className}`} aria-hidden="true">
    <div className="story-dossier-page">
      <div className="story-dossier-top"><BrandMark className="story-dossier-seal" /><span className="story-sample">{t("sample")}</span></div>
      <p className="story-card-label">{t("view.dossier.kicker")}</p>
      <p className="story-dossier-title">{fixture.framework}</p>
      <p>{fixture.organization}<br />{format.dateTime(new Date(`${fixture.dossier.generated}T00:00:00Z`), { dateStyle: "long", timeZone: "UTC" })}</p>
      <p className="story-dossier-statement">{t("view.dossier.statement")}</p>
      <dl className="lm-sign">{(["name", "signature"] as const).map((k) => <div key={k}><dt>{t(`view.dossier.${k}`)}</dt><dd /></div>)}</dl>
    </div>
  </div>;
}
