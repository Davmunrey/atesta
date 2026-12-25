"use client";

import { useFormatter, useTranslations } from "next-intl";
import { type ReactNode, useId, useRef } from "react";
import article from "@/content/ens-article-2.json";
import type { LandingCatalog } from "@/lib/catalog/landing";
import { OfficialText } from "../measure-sheet";
import type { Scene } from "./story-layout";
import { CATEGORIES, type CategoryIndex, DossierCard, MeasureCard, MeasureMap, sampleStatus } from "./story-parts";
import { useStory } from "./use-story";

/**
 * The landing's story (landing-legal amendment A6, issue 588): the 73 measures of the ENS go from
 * loose sheets to a dossier as the reader scrolls. One stage stays in place behind the scenes; it
 * is decorative for assistive technology, because each scene's copy carries its meaning. With
 * reduced motion, on a very short screen or without scripting there is no stage: every scene shows
 * its own still figure (landing.css).
 */
export function Story({ catalog, category, onCategory, mail }: {
  catalog: LandingCatalog; category: CategoryIndex; onCategory: (category: CategoryIndex) => void; mail: string;
}) {
  const t = useTranslations("landing");
  const s = useTranslations("landing.story");
  const format = useFormatter();
  const root = useRef<HTMLDivElement>(null);
  const field = useId();
  const { story, measure } = catalog;
  useStory(root, story, measure.code, category);

  const total = story.measures.length;
  const size = (prefix: string) => story.measures.filter((m) => m.group === prefix).length;
  const applying = (index: number) => story.measures.filter((m) => m.applies[index]).length;
  const states = story.measures.map(sampleStatus);
  const having = (state: string) => states.filter((x) => x === state).length;
  const pending = having("pending");

  const scene = (key: Scene, id: string, copy: ReactNode, figure: ReactNode) => <section className="story-scene" data-scene={key} id={id} aria-labelledby={`${id}-title`}>
    <div className="story-copy"><div className="story-copy-inner">
      <h2 id={`${id}-title`} className="landing-h2">{s(`${key as "order"}.title`, { total })}</h2>
      {copy}
    </div></div>
    {figure}
  </section>;

  return <div ref={root} className="story">
    <div className="story-rail" aria-hidden="true"><div className="story-stage" data-moving="true">
      {story.groups.map((g) => <p key={g.prefix} className="story-group" lang="es">{g.title}</p>)}
      {story.measures.map((m) => <span key={m.code} className="story-tile"><span>{m.code}</span></span>)}
      <MeasureCard measure={measure} />
      <DossierCard />
    </div></div>

    <div className="story-ink">
      <section className="landing-hero story-hero" data-scene="hero" aria-labelledby="landing-title">
        <div className="story-hero-copy">
          <h1 id="landing-title" className="landing-title">{t.rich("headline", { total, hl: (chunks) => <mark className="hl">{chunks}</mark> })}</h1>
          <p className="landing-sub">{t("sub")}</p>
          <div className="landing-actions"><a href={mail} className="landing-cta">{t("requestAccess")}</a><a href="/diagnostico" className="landing-signin">{t("more")}</a></div>
        </div>
        <MeasureMap story={story} />
      </section>
      <section className="story-tender" data-scene="tender" aria-labelledby="tender-title">
        <div className="story-tender-copy">
          <div>
            <h2 id="tender-title" className="landing-h2">{s("tender.title")}</h2>
            <p className="story-body">{s("tender.body")}</p>
          </div>
          <div>
            <div className="story-law"><OfficialText text={article.excerpt_es} lang="es" highlightLast /></div>
            <p className="story-source"><a href={article.source}>{s("tender.source")}</a></p>
          </div>
        </div>
      </section>
    </div>

    <div className="story-light">
      <div className="story-ground" aria-hidden="true" />
      {scene("order", "como-funciona",
        <p className="story-body">{s("order.body", { total, org: size("org"), op: size("op"), mp: size("mp") })}</p>,
        <MeasureMap story={story} />)}

      {scene("category", "categoria", <>
        <fieldset className="story-choice">
          <legend>{s("category.legend")}</legend>
          <div>{CATEGORIES.map((name, i) => <label key={name}>
            <input type="radio" name={field} value={name} checked={category === i} onChange={() => onCategory(i as CategoryIndex)} />
            <span lang="es">{name}</span>
          </label>)}</div>
        </fieldset>
        <p className="story-figure" role="status"><strong>{format.number(applying(category))}</strong> <span>{s("category.result")}</span></p>
        <p className="story-note">{s("category.note")} <a href="/diagnostico">{s("category.help")}</a></p>
      </>, <MeasureMap story={story} category={category} />)}

      {scene("measure", "una-medida", <>
        <p className="story-body">{s("measure.body")}</p>
        <p className="story-source"><a href={measure.source}>{s("measure.source", { code: measure.code })}</a></p>
      </>, <MeasureCard measure={measure} className="story-static" />)}

      {scene("progress", "que-falta", <>
        <p className="story-figure"><strong aria-hidden="true" data-count>{format.number(total - pending)}</strong><span className="sr-only">{format.number(total - pending)}</span> <span>{s("progress.result", { total })}</span></p>
        <ul className="story-legend">{(["implemented", "partial", "missing", "na", "pending"] as const).map((state) => <li key={state} data-status={state}>
          <span>{s(`progress.states.${state}`)}</span> <b>{format.number(having(state))}</b></li>)}</ul>
        <p className="story-body">{s("progress.body", { pending })} <span className="story-sample">{t("sample")}</span></p>
      </>, <MeasureMap story={story} status />)}

      {scene("dossier", "dossier", <>
        <p className="story-body">{s("dossier.body")}</p>
        <div className="landing-actions"><a href={mail} className="landing-cta">{t("requestAccess")}</a></div>
      </>, <DossierCard className="story-static" />)}
    </div>
  </div>;
}
