"use client";

import { useFormatter, useTranslations } from "next-intl";
import { type ReactNode, useId, useMemo, useRef } from "react";
import article from "@/content/ens-article-2.json";
import type { EnsStoryCatalog, StoryCatalog } from "@/lib/catalog/ens-story";
import { OfficialText } from "../measure-sheet";
import { between, ramp } from "./stage-layout";
import { layoutStage, type Scene, SCENES } from "./story-layout";
import { CATEGORIES, type CategoryIndex, DossierCard, MeasureCard, MeasureMap, sampleStatus } from "./story-parts";
import { type StageScript, useStage } from "./use-stage";

const MEASURE = SCENES.indexOf("measure");
const RECORD = SCENES.indexOf("progress");

/** A card that comes up into its place as it shows. */
const rising = (shown: (p: number) => number, by: number) => (p: number) => ({ opacity: shown(p), y: (1 - shown(p)) * by });

/** What the stage shows at each point: the category's measures marked, one opened, the sample record filling in. */
function ensScript(story: StoryCatalog, focus: string, category: CategoryIndex): StageScript<Scene> {
  const kinds = story.measures.map((m) => ({ group: m.group, focus: m.code === focus }));
  const status = story.measures.map(sampleStatus);
  const recorded = (i: number, p: number, filled: number) => p > RECORD - 0.35 && filled >= (i + 1) / kinds.length;
  const assessed = status.flatMap((s, i) => s === "pending" ? [] : [i]);
  return {
    scenes: SCENES, count: kinds.length, layout: (view) => layoutStage(kinds, view), fills: "progress",
    dress: (i, p, filled) => {
      const picking = p > 2.45 && p < RECORD - 0.6;
      const applies = story.measures[i]!.applies[category];
      return {
        tone: p > 0.2 && p < 1.35 ? "ink" : p > MEASURE - 0.96 && p < MEASURE + 0.4 && kinds[i]!.focus ? "focus" : picking && applies ? "yours" : "paper",
        off: String(picking && !applies),
        status: recorded(i, p, filled) ? status[i]! : "pending",
      };
    },
    figure: { at: (p, filled) => assessed.filter((i) => recorded(i, p, filled)).length, rest: assessed.length },
    labels: (p) => Math.max(between(p, 1.6, 2, 3, 3.3), between(p, 4.6, 5, 5.05, 5.35)),
    cards: [
      { selector: ".story-card", box: () => ({}), fit: "centre", pose: rising((p) => between(p, 3.55, 3.97, 4.05, 4.4), 28) },
      { selector: ".story-dossier", box: () => ({}), pose: rising((p) => ramp(p, 5.45, 6), 40) },
    ],
  };
}

/**
 * The ENS story (landing-legal amendment A6, issue 588; on /ens since A8): the 73 measures of the ENS go from
 * loose sheets to a dossier as the reader scrolls. One stage stays in place behind the scenes; it
 * is decorative for assistive technology, because each scene's copy carries its meaning. With
 * reduced motion, on a very short screen or without scripting there is no stage: every scene shows
 * its own still figure (landing.css).
 */
export function Story({ catalog, category, onCategory, mail }: {
  catalog: EnsStoryCatalog; category: CategoryIndex; onCategory: (category: CategoryIndex) => void; mail: string;
}) {
  const t = useTranslations("landing");
  const e = useTranslations("ens");
  const s = useTranslations("ens.story");
  const format = useFormatter();
  const root = useRef<HTMLDivElement>(null);
  const field = useId();
  const { story, measure } = catalog;
  useStage(root, useMemo(() => ensScript(story, measure.code, category), [story, measure.code, category]));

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
      <section className="landing-hero story-hero" data-scene="hero" aria-labelledby="ens-title">
        <div className="story-hero-copy">
          <h1 id="ens-title" className="landing-title">{e.rich("title", { total, hl: (chunks) => <mark className="hl">{chunks}</mark> })}</h1>
          <p className="landing-sub">{e("sub")}</p>
          <div className="landing-actions"><a href={mail} className="landing-cta">{t("requestAccess")}</a><a href="/ens-check" className="landing-signin">{e("more")}</a></div>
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
      {scene("order", "the-measures",
        <p className="story-body">{s("order.body", { total, org: size("org"), op: size("op"), mp: size("mp") })}</p>,
        <MeasureMap story={story} />)}

      {scene("category", "your-category", <>
        <fieldset className="story-choice">
          <legend>{s("category.legend")}</legend>
          <div>{CATEGORIES.map((name, i) => <label key={name}>
            <input type="radio" name={field} value={name} checked={category === i} onChange={() => onCategory(i as CategoryIndex)} />
            <span lang="es">{name}</span>
          </label>)}</div>
        </fieldset>
        <p className="story-figure" role="status"><strong>{format.number(applying(category))}</strong> <span>{s("category.result")}</span></p>
        <p className="story-note">{s("category.note")} <a href="/ens-check">{s("category.help")}</a></p>
      </>, <MeasureMap story={story} category={category} />)}

      {scene("measure", "one-measure", <>
        <p className="story-body">{s("measure.body")}</p>
        <p className="story-source"><a href={measure.source}>{s("measure.source", { code: measure.code })}</a></p>
      </>, <MeasureCard measure={measure} className="story-static" />)}

      {scene("progress", "what-is-missing", <>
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
