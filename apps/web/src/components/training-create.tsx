"use client";

import Link from "next/link";
import { useTranslations } from "next-intl";
import { type FormEvent, useId, useState } from "react";
import { type TrainingGuide, useTrainingGuides, useTrainingPeople } from "@/lib/api/employees";
import { useCreateTraining, usePolicies } from "@/lib/api/routines";
import { orgTrainingPeople } from "@/lib/org";
import { addDays, isoToday } from "@/lib/today";
import { ErrorMessage } from "@atesta/ui/error-message";
import { LoadError, Loading } from "@atesta/ui/page-frame";
import { CreatePanel, type CreateState, shownOnce } from "./create-panel";
import { LinkOnce } from "./link-once";

type Audience = "everyone" | "teams" | "link";
const REMINDS = ["never", "weekly", "monthly"] as const;

/** A new training: what people read, who has to complete it and until when (employee-training spec). */
export function CreateTraining({ orgId, panel: opened }: { orgId: string; panel: CreateState }) {
  const t = useTranslations("routines.training");
  const create = useCreateTraining(orgId);
  const { panel, hold } = shownOnce(opened, create);
  const made = create.data;
  return <CreatePanel panel={panel} hold={hold} title={t("create")} description={made ? undefined : t("createHelp")}>
    {made ? <div className="grid gap-4">
      <p role="status"><strong>{t("createdTitle")}</strong></p>
      <Sent orgId={orgId} expected={made.addressed ? made.expected ?? 0 : null} />
      <LinkOnce link={made.link} title={t("linkTitle")} help={t(made.addressed ? "linkAlso" : "linkHelp")} label={t("linkLabel")} copy={t("copy")} copied={t("copied")} />
    </div> : <Form orgId={orgId} create={create} />}
  </CreatePanel>;
}

/** Whether Grulla writes to them or the link has to be shared. */
function Sent({ orgId, expected }: { orgId: string; expected: number | null }) {
  const t = useTranslations("routines.training");
  const byEmail = useTrainingPeople(orgId).data?.by_email;
  if (expected === null) return null;
  return <p>{byEmail ? t("createdMail", { count: expected }) : t("createdNoMail")}</p>;
}

function Form({ orgId, create }: { orgId: string; create: ReturnType<typeof useCreateTraining> }) {
  const t = useTranslations("routines.training");
  const guides = useTrainingGuides(orgId);
  const people = useTrainingPeople(orgId);
  const policies = usePolicies(orgId);
  const id = useId();
  const [chosen, setChosen] = useState<string[]>([]);
  const [accepted, setAccepted] = useState<string[]>([]);
  const [url, setUrl] = useState("");
  const [picked, setPicked] = useState<Audience | null>(null);
  const [teams, setTeams] = useState<string[]>([]);
  if (guides.isPending || people.isPending || policies.isPending) return <Loading label={t("loading")} />;
  for (const q of [guides, people, policies]) if (q.isError) return <LoadError error={q.error} onRetry={() => void q.refetch()} />;
  const list = people.data?.people ?? [];
  const named = [...new Set(list.map((p) => p.team).filter(Boolean))].sort((a, b) => a.localeCompare(b));
  const readable = (policies.data ?? []).filter((p) => p.latest?.text_number);
  const audience: Audience = picked ?? (list.length > 0 ? "everyone" : "link");
  const something = chosen.length + accepted.length > 0 || url.trim() !== "";
  const toggle = (set: (f: (now: string[]) => string[]) => void, key: string) => set((now) => now.includes(key) ? now.filter((k) => k !== key) : [...now, key]);
  function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const data = new FormData(e.currentTarget);
    create.mutate({
      title: String(data.get("title") ?? ""), closes_on: String(data.get("closes_on") ?? ""),
      guides: chosen, policy_ids: accepted, material_url: url.trim() || null,
      audience, teams: audience === "teams" ? teams : [], remind: audience === "link" ? "never" : (String(data.get("remind") ?? "never") as (typeof REMINDS)[number]),
    });
  }
  const questions = guides.data?.[0]?.questions.length ?? 0;
  return <form onSubmit={submit} className="routine-form">
    <span><label htmlFor={`${id}-title`}>{t("campaignTitle")}</label><input id={`${id}-title`} name="title" required maxLength={200} /></span>
    <span><label htmlFor={`${id}-closes`}>{t("closes")}</label><input id={`${id}-closes`} name="closes_on" type="date" required min={isoToday()} max={audience === "link" ? undefined : addDays(isoToday(), 365)} /></span>
    <fieldset className="training-choice" aria-describedby={`${id}-note`}><legend>{t("guides")}</legend>
      <p id={`${id}-note`} className="text-sm text-muted">{t("guideNote", { count: questions })}</p>
      <ul>{(guides.data ?? []).map((g) => <GuideChoice key={g.key} guide={g} checked={chosen.includes(g.key)} onChange={() => toggle(setChosen, g.key)} />)}</ul>
    </fieldset>
    {readable.length > 0 ? <fieldset className="training-choice"><legend>{t("policies")}</legend>
      <ul>{readable.map((p) => <li key={p.id}><label><input type="checkbox" checked={accepted.includes(p.id)} onChange={() => toggle(setAccepted, p.id)} />
        <span>{t("policyVersion", { title: p.title, version: p.latest!.version })}</span></label></li>)}</ul>
    </fieldset> : null}
    <span className="routine-form-wide"><label htmlFor={`${id}-url`}>{t("ownMaterial")}</label>
      <input id={`${id}-url`} type="url" pattern="https://.+" maxLength={2000} value={url} onChange={(e) => setUrl(e.target.value)} /></span>
    <fieldset className="training-choice"><legend>{t("audience")}</legend>
      <ul>
        <li><label><input type="radio" name="audience" checked={audience === "everyone"} disabled={list.length === 0} onChange={() => setPicked("everyone")} /><span>{t("everyone", { count: list.length })}</span></label></li>
        {named.length > 0 ? <li><label><input type="radio" name="audience" checked={audience === "teams"} onChange={() => setPicked("teams")} /><span>{t("teams")}</span></label></li> : null}
        <li><label><input type="radio" name="audience" checked={audience === "link"} onChange={() => setPicked("link")} /><span>{t("anyone")}<small className="block text-muted">{t("anyoneHelp")}</small></span></label></li>
      </ul>
      {list.length === 0 ? <p className="text-sm">{t.rich("listEmpty", { link: (text) => <Link href={orgTrainingPeople(orgId)} className="text-link underline">{text}</Link> })}</p> : null}
    </fieldset>
    {audience === "teams" ? <fieldset className="training-choice"><legend>{t("teamList")}</legend>
      <ul className="choice-grid">{named.map((team) => <li key={team}><label><input type="checkbox" checked={teams.includes(team)} onChange={() => toggle(setTeams, team)} /><span>{team}</span></label></li>)}</ul></fieldset> : null}
    {audience === "link" ? null : people.data?.by_email
      ? <span><label htmlFor={`${id}-remind`}>{t("remind")}</label><select id={`${id}-remind`} name="remind" defaultValue="weekly">{REMINDS.map((r) => <option key={r} value={r}>{t(`reminds.${r}`)}</option>)}</select></span>
      : <p className="routine-form-wide text-sm text-muted">{t("noMail")}</p>}
    <div className="form-actions"><button type="submit" className="button-primary" disabled={create.isPending || !something || (audience === "teams" && teams.length === 0)}>{t("add")}</button>
      {something ? null : <p className="text-sm text-muted">{t("chooseSomething")}</p>}</div>
    {create.isError ? <ErrorMessage error={create.error} /> : null}
  </form>;
}

function GuideChoice({ guide: g, checked, onChange }: { guide: TrainingGuide; checked: boolean; onChange: () => void }) {
  const t = useTranslations("routines.training");
  return <li><label><input type="checkbox" checked={checked} onChange={onChange} />
    <span>{g.title} <small className="text-muted tabular-nums">{t("guideMinutes", { count: g.minutes })}</small></span></label>
    <GuidePreview guide={g} /></li>;
}

/** What people will read, folded. */
export function GuidePreview({ guide: g }: { guide: TrainingGuide }) {
  const t = useTranslations("routines.training");
  return <details className="guide-preview"><summary>{t("guidePreview", { title: g.title })}</summary>
    <p>{g.summary}</p><ul className="training-points">{g.points.map((p) => <li key={p}>{p}</li>)}</ul>
    <p><strong>{t("guideExample")}: {g.example.title}</strong></p><p>{g.example.story}</p><p>{g.example.lesson}</p>
    <p><strong>{t("guideQuestions")}</strong></p><ol className="training-points">{g.questions.map((q) => <li key={q}>{q}</li>)}</ol>
  </details>;
}
