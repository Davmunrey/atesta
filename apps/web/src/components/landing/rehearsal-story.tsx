"use client";

import { useFormatter, useTranslations } from "next-intl";
import { type ReactNode, useMemo, useRef } from "react";
import { Badge } from "@atesta/ui/badge";
import { Icon } from "@atesta/ui/icons";
import fixture from "@/content/landing-fixture.json";
import type { HomeCatalog, Sheet } from "@/lib/catalog/frameworks";
import { useGuideReference } from "../expected-evidence";
import { cardBox, layoutRehearsal, REHEARSAL_SCENES, type RehearsalScene } from "./rehearsal-layout";
import { filmOffset, ramp, WIDE } from "./stage-layout";
import { type StageScript, useStage } from "./use-stage";

const { asked, focus, sample, solved, access, training, due } = fixture.rehearsal;
type Asked = keyof typeof asked;
const ASKED = Object.keys(asked) as Asked[];
const raised = (code: string) => asked[code as Asked] as "shown" | "missing" | undefined;

/** How a sampled measure stands once its questions are answered, and after the work is done. */
function stateOf(code: string, repeated: boolean) {
  if (raised(code) !== "missing") return "implemented";
  return !repeated ? "missing" : solved.includes(code) ? "implemented" : "partial";
}

const ANSWER = REHEARSAL_SCENES.indexOf("answer");
const REPEAT = REHEARSAL_SCENES.indexOf("repeat");
const LAST = REHEARSAL_SCENES.indexOf("frameworks");

/** When each of the ten sheets turns over, by its place in the row. */
const turnAt = {
  drawn: (slot: number) => 0.6 + slot * 0.02,
  answered: (slot: number) => ANSWER - 0.6 + slot * 0.04,
  repeated: (slot: number) => REPEAT - 0.6 + slot * 0.04,
};

const opening = (t: number) => {
  const open = 1 - (1 - t) ** 3;
  return { scale: 0.18 + 0.82 * open, lean: (1 - open) * -38, y: (1 - open) * -30 };
};
/** A card on the film: it shares the offset of its scene's copy and leans into the turn. */
const onFilm = (scene: number, p: number, view: { width: number }) => {
  // Where a card fills the width, a deep lean would reach the next one.
  const offset = filmOffset(scene, p);
  return { opacity: Math.abs(offset) < 1 ? 1 : 0, x: offset * view.width, lean: Math.sin(Math.PI * offset) * (view.width >= WIDE ? 16 : 6) };
};

function rehearsalScript({ sheets, frameworks }: HomeCatalog): StageScript<RehearsalScene> {
  const tiles = sheets.map((s) => ({ group: s.framework, sampled: s.sampled }));
  const groups = frameworks.map((f) => f.pack);
  const slots = new Map(tiles.flatMap((t, i) => t.sampled ? [i] : []).map((i, slot) => [i, slot]));
  return {
    scenes: REHEARSAL_SCENES, count: tiles.length, layout: (view) => layoutRehearsal(tiles, groups, view),
    dress: (i, p) => {
      const sheet = sheets[i]!;
      const slot = slots.get(i) ?? 0;
      const drawn = sheet.sampled && p > turnAt.drawn(slot) && p < 1.6;
      const answered = sheet.sampled && p > turnAt.answered(slot) && p < LAST - 0.6;
      const repeated = p > turnAt.repeated(slot);
      return {
        tone: drawn || (sheet.code === focus && p >= 1.6 && !answered && p < LAST - 0.6) ? "focus" : p > 0.2 && p < 1.35 ? "ink" : p > LAST - 0.45 && sheet.shared ? "yours" : "paper",
        off: "false",
        status: answered ? stateOf(sheet.code, repeated) : "pending",
      };
    },
    // A sheet that is drawn, answered or asked again turns over, one after another.
    flip: (i, p) => {
      const slot = slots.get(i);
      if (slot === undefined) return 0;
      const changes = raised(sheets[i]!.code) === "missing";
      const at = p < 1.3 ? turnAt.drawn(slot) : p < ANSWER + 0.3 || !changes ? turnAt.answered(slot) : turnAt.repeated(slot);
      return ramp(p, at - 0.11, at + 0.11) % 1;
    },
    film: ["question", "repeat"],
    labels: (p) => ramp(p, LAST - 0.4, LAST),
    cards: [
      // The camera goes into the sheet that is asked about: its card opens from there. Then the film runs sideways.
      { selector: ".rehearsal-asks", box: cardBox, fit: "top", pose: (p, view) => p < 2 ? { opacity: ramp(p, 1.62, 1.8), ...opening(ramp(p, 1.6, 2)) } : onFilm(2, p, view) },
      { selector: ".rehearsal-answers", box: cardBox, fit: "top", pose: (p, view) => onFilm(ANSWER, p, view) },
      // The camera draws back, and the card goes with it.
      { selector: ".rehearsal-again", box: cardBox, fit: "top", pose: (p, view) => p <= REPEAT ? onFilm(REPEAT, p, view) : { opacity: 1 - ramp(p, REPEAT + 0.05, REPEAT + 0.22), scale: 1 - 0.35 * ramp(p, REPEAT, REPEAT + 0.3) } },
    ],
  };
}

/** What the records raise, by kind (audit-rehearsal spec), over the sample company's records. */
export type Raised = "accounts_to_remove" | "supplier_unreviewed" | "unanswered" | "training_reach";
const KIND: Record<Asked, Raised> = { "op.acc.4": "accounts_to_remove", "op.ext.2": "supplier_unreviewed", "mp.info.5": "unanswered", "mp.per.4": "training_reach" };

/** What each question and its task say, in the console's own words. */
export function useRaised() {
  const t = useTranslations("rehearsals.raised");
  const task = useTranslations("rehearsals.task");
  const v = useTranslations("landing.view.rehearsal");
  const format = useFormatter();
  const day = (iso: string) => format.dateTime(new Date(`${iso}T00:00:00Z`), { dateStyle: "medium", timeZone: "UTC" });
  const text = (kind: Raised) => ({
    accounts_to_remove: t("accounts_to_remove", { title: v("access"), date: day(access.on), count: access.count }),
    supplier_unreviewed: t("supplier_unreviewed", { title: v("supplier") }),
    unanswered: t("unanswered"),
    training_reach: t("training_reach", { title: v("training"), date: day(training.on), count: training.count }),
  })[kind];
  const title = { accounts_to_remove: v("access"), supplier_unreviewed: v("supplier"), training_reach: v("training") };
  return { day, text, task: (kind: Raised, code: string) => kind === "unanswered" ? task(kind, { code }) : task(kind, { title: title[kind] }) };
}

/** The four questions of the story's own sample. */
function useQuestions() {
  const { day, text, task } = useRaised();
  const each = (say: (kind: Raised, code: Asked) => string) => Object.fromEntries(ASKED.map((code) => [code, say(KIND[code], code)])) as Record<Asked, string>;
  return { day, text: each(text), tasks: each(task) };
}

function CardHead({ code, title }: { code: string; title: string }) {
  const t = useTranslations("landing");
  return <div className="story-card-head"><p><span className="lv-code">{code}</span> <strong lang="es">{title}</strong></p><span className="story-sample">{t("sample")}</span></div>;
}

/** One measure of the sample: what the records would not stand up to, then what the guide lists. */
export function AsksCard({ catalog, className = "" }: { catalog: HomeCatalog; className?: string }) {
  const t = useTranslations("rehearsals");
  const v = useTranslations("landing.view.rehearsal");
  const cite = useGuideReference();
  const { text } = useQuestions();
  return <div className={`story-card rehearsal-asks ${className}`} aria-hidden="true">
    <CardHead code={focus} title={catalog.sample.find((m) => m.code === focus)!.title} />
    <p className="story-card-label">{t("objections")}</p>
    <p className="rehearsal-objection">{text[focus as Asked]}</p>
    <div className="story-card-record">
      <p className="story-card-label">{v("asked")}</p>
      <ul className="rehearsal-wants">{catalog.guide.map((x) => <li key={x.es}>{x.en}</li>)}</ul>
      <p className="story-note">{cite(catalog.guide[0]!.ref)}</p>
    </div>
  </div>;
}

/** The answers, and the task the missing one became. */
export function AnswersCard({ className = "" }: { className?: string }) {
  const t = useTranslations("rehearsals");
  const c = useTranslations("correctiveActions");
  const v = useTranslations("landing.view.rehearsal");
  const { text, day, tasks } = useQuestions();
  return <div className={`story-card rehearsal-answers ${className}`} aria-hidden="true">
    <ul>{ASKED.map((code) => <li key={code} data-task={code === focus}>
      <p><span className="lv-code">{code}</span> {text[code]}</p>
      <span className="rehearsal-answer" data-answer={asked[code]}>{t(`answer.${asked[code] as "shown" | "missing"}`)}</span>
      {code === focus ? <p className="rehearsal-task"><strong>{tasks[focus as Asked]}</strong><span>{v("owner")} · {day(due)}</span><Badge state="actionOpen">{c("status.open")}</Badge></p> : null}
    </li>)}</ul>
  </div>;
}

/** The same sample, asked again: what is no longer raised. */
function AgainCard({ className = "" }: { className?: string }) {
  const t = useTranslations("rehearsals");
  const landing = useTranslations("landing");
  const v = useTranslations("landing.view.rehearsal");
  const { text } = useQuestions();
  return <div className={`story-card rehearsal-again ${className}`} aria-hidden="true">
    <div className="story-card-head"><p><strong>{t("gone")}</strong></p><span className="story-sample">{landing("sample")}</span></div>
    <ul className="rehearsal-gone">{ASKED.filter((code) => solved.includes(code)).map((code) => <li key={code}><Icon name="done" size={18} /><span><span className="lv-code">{code}</span> <s>{text[code]}</s></span></li>)}</ul>
    <p className="story-card-record">{v("left")}</p>
  </div>;
}

/** The still version of the sample: its ten codes, coloured by how they stand. */
function StillSample({ repeated }: { repeated?: boolean }) {
  return <div className="story-static rehearsal-strip" aria-hidden="true">{sample.map((code) =>
    <span key={code} className="story-tile" data-status={repeated === undefined ? undefined : stateOf(code, repeated)} data-tone={repeated === undefined ? "focus" : undefined}><span>{code}</span></span>)}</div>;
}

function StillFrameworks({ catalog }: { catalog: HomeCatalog }) {
  const names = useTranslations("landing.view.map.names");
  return <div className="story-static story-map" aria-hidden="true">{catalog.frameworks.map((f) => <div key={f.key}>
    <p className="story-group">{names(f.pack as "nis2")}</p>
    <div className="story-map-tiles">{catalog.sheets.filter((s) => s.framework === f.pack).map((s) => <Tile key={s.code} sheet={s} tone={s.shared ? "yours" : undefined} />)}</div>
  </div>)}</div>;
}

function Tile({ sheet, tone }: { sheet: Sheet; tone?: string }) {
  return <span className="story-tile" data-tone={tone}><span>{sheet.label}</span></span>;
}

/**
 * The home's story (landing-legal amendment A8, issue 706): an audit rehearsal, from the sheets of six
 * frameworks to one sample, one question, its task and the same sample again. One stage stays in
 * place behind the scenes; it is decorative for assistive technology, because each scene's copy
 * carries its meaning. With reduced motion, on a very short screen or without scripting there is no
 * stage: every scene shows its own still figure (landing.css).
 */
export function RehearsalStory({ catalog, mail }: { catalog: HomeCatalog; mail: string }) {
  const t = useTranslations("landing");
  const s = useTranslations("landing.rehearsal");
  const brand = useTranslations("brand");
  const names = useTranslations("landing.view.map.names");
  const r = useTranslations("rehearsals");
  const root = useRef<HTMLDivElement>(null);
  useStage(root, useMemo(() => rehearsalScript(catalog), [catalog]));

  const scene = (key: Exclude<RehearsalScene, "hero" | "sample">, copy: ReactNode, figure: ReactNode) => <section className="story-scene" data-scene={key} id={`${key}-scene`} aria-labelledby={`${key}-title`}>
    <div className="story-copy"><div className="story-copy-inner">
      <h2 id={`${key}-title`} className="landing-h2">{s(`${key}.title`)}</h2>
      {copy}
    </div></div>
    <div className="story-static story-stills">{figure}</div>
  </section>;

  return <div ref={root} className="story story-rehearsal">
    <div className="story-rail" aria-hidden="true"><div className="story-stage" data-moving="true">
      {catalog.frameworks.map((f) => <p key={f.key} className="story-group">{names(f.pack as "nis2")}</p>)}
      {catalog.sheets.map((sheet) => <Tile key={`${sheet.framework} ${sheet.code}`} sheet={sheet} />)}
      <AsksCard catalog={catalog} /><AnswersCard /><AgainCard />
    </div></div>

    <div className="story-ink">
      <section className="landing-hero story-hero" data-scene="hero" aria-labelledby="landing-title">
        <div className="story-hero-copy">
          <h1 id="landing-title" className="landing-title">{t.rich("headline", { hl: (chunks) => <mark className="hl">{chunks}</mark> })}</h1>
          <p className="landing-sub">{t("sub")} <span className="story-names">{t("frameworksLine")}</span></p>
          <div className="landing-actions"><a href={mail} className="landing-cta">{t("requestAccess")}</a><a href="#how-it-works" className="landing-signin">{t("more")}</a></div>
          <p className="story-say">{brand("say")}</p>
        </div>
      </section>
      <section className="story-tender" id="how-it-works" data-scene="sample" aria-labelledby="sample-title">
        <div className="story-tender-copy">
          <div>
            <h2 id="sample-title" className="landing-h2">{s("sample.title")}</h2>
            <p className="story-body">{s("sample.body")}</p>
          </div>
          <div>
            <p className="story-lead">{s("sample.draw")}</p>
            <p className="story-body story-cite">{s("sample.source")}</p>
          </div>
        </div>
        <StillSample />
      </section>
    </div>

    <div className="story-light">
      <div className="story-ground" aria-hidden="true" />
      <div className="story-film">
        {scene("question", <><p className="story-body">{s("question.body")}</p><p className="story-note">{s("question.guide")}</p></>, <AsksCard catalog={catalog} />)}
        {scene("answer", <>
          <p className="story-body">{s("answer.body")}</p>
          <p className="story-tally">{r("counts", { measures: sample.length, raised: ASKED.length, requests: catalog.requests })}. <span className="story-sample">{t("sample")}</span></p>
        </>, <><StillSample repeated={false} /><AnswersCard /></>)}
        {scene("repeat", <p className="story-body">{s("repeat.body")}</p>, <><StillSample repeated /><AgainCard /></>)}
      </div>
      {scene("frameworks", <><p className="story-body">{s("frameworks.body")}</p><p className="story-note">{s("frameworks.note")}</p></>, <StillFrameworks catalog={catalog} />)}
    </div>
  </div>;
}
