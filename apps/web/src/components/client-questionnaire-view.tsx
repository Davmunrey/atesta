"use client";

import { useTranslations } from "next-intl";
import { type FormEvent, useId, useMemo, useState } from "react";
import { useAiOn } from "@/lib/api/ai";
import { type ClientQuestion as Question, type ClientQuestionnaire, useClientQuestionnaire, useFillClientFile, useQuestionnaireStatus, useRenameClientQuestionnaire, useReuseAnswers } from "@/lib/api/client-questionnaires";
import { useMembers } from "@/lib/api/hooks";
import { useHandover } from "@/lib/api/plan";
import { answersDocument } from "@/lib/client-questionnaire-document";
import { saveFile } from "@/lib/download";
import { refusedSheet } from "@/lib/import-file";
import { type Membership, orgClientQuestionnaires, orgHome } from "@/lib/org";
import { canReviewControls } from "@/lib/permissions";
import { isoToday } from "@/lib/today";
import { announce } from "@atesta/ui/announcer";
import type { ApiError } from "@atesta/ui/api-error";
import { ErrorMessage } from "@atesta/ui/error-message";
import { LoadError, Loading, PageHeader, Panel } from "@atesta/ui/page-frame";
import { ClientQuestion, type Draft } from "./client-question";
import { NamesFields, namesOf } from "./client-questionnaire-form";
import { QuestionnaireState } from "./client-questionnaires-view";
import { OwnerField } from "./corrective-actions";
import { CreateButton, CreatePanel, type CreateState, useCreatePanel } from "./create-panel";
import { DownloadDocument } from "./download-document";
import { useDay } from "./record-facts";

/** One questionnaire of a client (client-questionnaires spec): what it asks, what Atesta proposes and what a person answers. */
export function ClientQuestionnaireView({ org, questionnaireId }: { org: Membership; questionnaireId: string }) {
  const t = useTranslations("clientQuestionnaires");
  const orgId = org.organization_id;
  const query = useClientQuestionnaire(orgId, questionnaireId);
  const ai = useAiOn(org);
  const crumbs = [{ label: org.organization_name, href: orgHome(orgId) }, { label: t("title"), href: orgClientQuestionnaires(orgId) }];
  if (query.isPending) return <><PageHeader crumbs={crumbs} title={t("title")} /><Loading label={t("loading")} /></>;
  if (query.isError && !query.data) return <><PageHeader crumbs={crumbs} title={t("title")} /><LoadError error={query.error} onRetry={() => void query.refetch()} /></>;
  const q = query.data;
  return <div className="panel-grid">
    <Heading org={org} questionnaire={q} crumbs={crumbs} />
    {q.status === "open" && q.reusable.previous + q.reusable.file > 0 ? <Reuse orgId={orgId} questionnaire={q} /> : null}
    <Questions org={org} questionnaire={q} ai={ai} />
  </div>;
}

function Heading({ org, questionnaire: q, crumbs }: { org: Membership; questionnaire: ClientQuestionnaire; crumbs: { label: string; href: string }[] }) {
  const t = useTranslations("clientQuestionnaires");
  const day = useDay();
  const orgId = org.organization_id;
  const members = useMembers(orgId).data;
  const editing = useCreatePanel();
  const giving = useCreatePanel();
  const status = useQuestionnaireStatus(orgId, q.id);
  const owner = members?.find((m) => m.user_id === q.owner_user_id);
  const date = q.sent_on ? t("sentOn", { date: day(q.sent_on) }) : q.due_on ? t("dueOn", { date: day(q.due_on) }) : t("noDue");
  return <>
    <PageHeader crumbs={[...crumbs, { label: q.title }]} title={q.title} help={t("intro")}
      description={<span className="client-facts"><QuestionnaireState questionnaire={q} /><span>{[q.client, date, `${t("answered")}: ${t("of", { answered: q.answered, total: q.questions })}`, owner ? `${t("owner")}: ${owner.display_name ?? owner.email}` : null].filter(Boolean).join(" · ")}</span></span>}
      actions={<><CreateButton panel={editing} secondary>{t("edit")}</CreateButton>
        {q.status === "dropped" ? <button type="button" className="button-primary" disabled={status.isPending} onClick={() => status.mutate({ status: "open" })}>{t("restore")}</button>
          : <CreateButton panel={giving}>{t("giveBack")}</CreateButton>}</>} />
    {status.isError ? <ErrorMessage error={status.error} /> : null}
    {editing.open ? <Edit org={org} questionnaire={q} panel={editing} /> : null}
    <CreatePanel panel={giving} title={t("giveBack")} description={t("giveBackHelp")}><GiveBack org={org} questionnaire={q} panel={giving} /></CreatePanel>
  </>;
}

function Edit({ org, questionnaire: q, panel }: { org: Membership; questionnaire: ClientQuestionnaire; panel: CreateState }) {
  const t = useTranslations("clientQuestionnaires");
  const orgId = org.organization_id;
  const id = useId();
  const rename = useRenameClientQuestionnaire(orgId, q.id);
  const handover = useHandover(orgId, ["client-questionnaires"]);
  const status = useQuestionnaireStatus(orgId, q.id);
  const puts = canReviewControls(org.role); // whoever puts somebody in charge; a member hands it on from the plan
  const submit = async (e: FormEvent<HTMLFormElement>) => {
    e.preventDefault();
    const form = e.currentTarget;
    const names = namesOf(form);
    const owner_user_id = String(new FormData(form).get("owner") ?? "") || null;
    try {
      await rename.mutateAsync(names);
      if (puts && owner_user_id !== q.owner_user_id) await handover.mutateAsync({ body: { kind: "client_questionnaire", record_id: q.id, owner_user_id } });
      panel.close();
    } catch { /* the form shows it */ }
  };
  return <CreatePanel panel={panel} title={t("edit")}>
    <form onSubmit={(e) => void submit(e)} className="register-form client-form">
      <NamesFields id={id} names={q} />
      {puts ? <OwnerField orgId={orgId} id={id} owner={q.owner_user_id ?? ""} /> : null}
      {rename.isError ? <ErrorMessage error={rename.error} /> : handover.isError ? <ErrorMessage error={handover.error} /> : null}
      <div className="form-actions"><button type="submit" className="button-primary" disabled={rename.isPending || handover.isPending}>{t("save")}</button>
        <button type="button" className="dashboard-button" onClick={panel.close}>{t("cancel")}</button></div>
    </form>
    {q.status === "open" ? <section className="client-step"><h3>{t("drop")}</h3><p className="text-sm text-muted">{t("dropHelp")}</p>
      {status.isError ? <ErrorMessage error={status.error} /> : null}
      <button type="button" className="button-danger" disabled={status.isPending} onClick={() => status.mutate({ status: "dropped" }, { onSuccess: panel.close })}>{t("drop")}</button></section> : null}
  </CreatePanel>;
}

/** The answers in the client's own file or as a table, and the record that a person sent them. */
function GiveBack({ org, questionnaire: q, panel }: { org: Membership; questionnaire: ClientQuestionnaire; panel: CreateState }) {
  const t = useTranslations("clientQuestionnaires");
  const orgId = org.organization_id;
  const id = useId();
  const status = useQuestionnaireStatus(orgId, q.id);
  const send = (e: FormEvent<HTMLFormElement>) => {
    e.preventDefault();
    status.mutate({ status: "sent", sent_on: String(new FormData(e.currentTarget).get("sent") ?? "") || null }, { onSuccess: panel.close });
  };
  return <div className="client-steps">
    {q.answered < q.questions || q.contradicted > 0 ? <ul className="client-warnings">
      {q.answered < q.questions ? <li>{t("left", { count: q.questions - q.answered })}</li> : null}
      {q.contradicted > 0 ? <li>{t("beyond", { count: q.contradicted })}</li> : null}</ul> : null}
    <section className="client-step"><h3>{t("fill")}</h3>
      {q.can_fill ? <Fill orgId={orgId} questionnaire={q} /> : <p className="text-sm text-muted">{t("noFill")}</p>}</section>
    <section className="client-step"><h3>{t("table")}</h3><p className="text-sm text-muted">{t("tableHelp")}</p>
      <DownloadDocument orgId={orgId} describe={() => answersDocument(q, org.organization_name)} /></section>
    {q.status === "open" ? <form onSubmit={send} className="client-step register-form"><h3>{t("markSent")}</h3><p className="text-sm text-muted">{t(q.answered > 0 ? "markSentHelp" : "needsAnswer")}</p>
      {q.answered > 0 ? <><label htmlFor={`${id}-sent`}>{t("sentDay")}</label>
        <input id={`${id}-sent`} name="sent" type="date" required max={isoToday()} defaultValue={isoToday()} />
        {status.isError ? <ErrorMessage error={status.error} /> : null}
        <div className="form-actions"><button type="submit" className="button-primary" disabled={status.isPending}>{t("markSent")}</button></div></> : null}</form>
      : <section className="client-step"><h3>{t("reopen")}</h3><p className="text-sm text-muted">{t("reopenHelp")}</p>
        {status.isError ? <ErrorMessage error={status.error} /> : null}
        <button type="button" className="dashboard-button" disabled={status.isPending} onClick={() => status.mutate({ status: "open" }, { onSuccess: panel.close })}>{t("reopen")}</button></section>}
  </div>;
}

function Fill({ orgId, questionnaire: q }: { orgId: string; questionnaire: ClientQuestionnaire }) {
  const t = useTranslations("clientQuestionnaires");
  const id = useId();
  const fill = useFillClientFile(orgId, q.id);
  const [refused, setRefused] = useState<ApiError | null>(null);
  const [saved, setSaved] = useState<{ name: string; shortened: number } | null>(null);
  const submit = (e: FormEvent<HTMLFormElement>) => {
    e.preventDefault();
    const file = new FormData(e.currentTarget).get("file");
    if (!(file instanceof File)) return;
    const problem = refusedSheet(file);
    setRefused(problem);
    setSaved(null);
    if (!problem) fill.mutate(file, { onSuccess: ({ content, shortened }) => {
      const name = `${t("filledName", { name: file.name.replace(/\.xlsx$/i, "") })}.xlsx`;
      saveFile(content, name);
      setSaved({ name, shortened });
    } });
  };
  return <form onSubmit={submit} className="register-form">
    <label htmlFor={id}>{t("file")}</label>
    <input id={id} name="file" type="file" accept=".xlsx" required aria-describedby={`${id}-help`} onChange={() => { setSaved(null); setRefused(null); fill.reset(); }} />
    <p id={`${id}-help`} className="text-sm text-muted wrap-anywhere">{t("fillHelp", { name: q.file_name ?? "" })}</p>
    {refused ? <ErrorMessage error={refused} /> : fill.isError ? <ErrorMessage error={fill.error} /> : null}
    <div role="status" className="text-sm wrap-anywhere">{saved ? <p>{t("filled", { name: saved.name })}</p> : null}{saved && saved.shortened > 0 ? <p>{t("shortened", { count: saved.shortened })}</p> : null}</div>
    <div className="form-actions"><button type="submit" className="dashboard-button" disabled={fill.isPending}>{fill.isPending ? t("filling") : t("fillAction")}</button></div>
  </form>;
}

function Reuse({ orgId, questionnaire: q }: { orgId: string; questionnaire: ClientQuestionnaire }) {
  const t = useTranslations("clientQuestionnaires.reuse");
  const reuse = useReuseAnswers(orgId, q.id);
  return <Panel title={t("title")} help={t("help")}>
    <ul className="policy-list">{(["previous", "file"] as const).filter((source) => q.reusable[source] > 0).map((source) => <li key={source} className="policy-row">
      <span id={`reuse-${source}`}>{t(source, { count: q.reusable[source] })}</span>
      <button type="button" className="dashboard-button" aria-describedby={`reuse-${source}`} disabled={reuse.isPending}
        onClick={() => reuse.mutate(source, { onSuccess: ({ answered }) => announce(t("done", { count: answered })) })}>{t("accept", { count: q.reusable[source] })}</button></li>)}</ul>
    {reuse.isError ? <ErrorMessage error={reuse.error} /> : null}
  </Panel>;
}

type Only = "unanswered" | "blank" | "contradicted";
const ONLY: Record<Only, (q: Question) => boolean> = {
  unanswered: (q) => !q.answer,
  blank: (q) => !q.answer && !q.proposal,
  contradicted: (q) => (q.answer ?? q.proposal)?.contradicted === true,
};

function Questions({ org, questionnaire: q, ai }: { org: Membership; questionnaire: ClientQuestionnaire; ai: boolean }) {
  const t = useTranslations("clientQuestionnaires");
  // What a filter found when it was pressed: a question answered since stays where it was.
  const [only, setOnly] = useState<{ key: Only; ids: Set<string> } | null>(null);
  const [open, setOpen] = useState<string | null>(null);
  const [drafts] = useState((): Map<string, Draft> => new Map()); // typed and not saved, while the page is open
  const records = useMemo(() => new Map(q.records.map((r) => [r.key, r])), [q.records]);
  const editable = q.status === "open";
  const counts = (Object.keys(ONLY) as Only[]).filter((k) => editable || k === "contradicted").map((key) => ({ key, count: q.asked.filter(ONLY[key]).length }));
  const shown = only ? q.asked.filter((a) => only.ids.has(a.id)) : q.asked;
  const next = (id: string) => {
    const from = shown.findIndex((a) => a.id === id);
    setOpen([...shown.slice(from + 1), ...shown.slice(0, from)].find((a) => !a.answer)?.id ?? null);
  };
  const sections: { name: string; asked: Question[] }[] = [];
  for (const a of shown) {
    if (sections.at(-1)?.name !== a.section) sections.push({ name: a.section, asked: [] });
    sections.at(-1)!.asked.push(a);
  }
  const place = new Map(q.asked.map((a, i) => [a.id, i + 1]));
  return <Panel title={t("questions")}>
    <div role="group" aria-label={t("filters")} className="requirement-filters rehearsal-left">
      {counts.filter(({ key, count }) => count > 0 || only?.key === key).map(({ key, count }) =>
        <button key={key} type="button" className="dashboard-button" aria-pressed={only?.key === key}
          onClick={() => setOnly(only?.key === key ? null : { key, ids: new Set(q.asked.filter(ONLY[key]).map((a) => a.id)) })}>{t(`only.${key}`, { count })}</button>)}
    </div>
    <p className="sr-only" role="status">{t("shown", { count: shown.length })}</p>
    {sections.map((s, i) => <section key={`${i}:${s.name}`} className="client-section">
      {s.name ? <h3>{s.name}</h3> : null}
      {s.asked.map((a) => <ClientQuestion key={a.id} org={org} questionnaire={q} question={a} number={place.get(a.id)!} records={records} editable={editable} ai={ai}
        open={open === a.id} drafts={drafts} onToggle={(on) => setOpen((now) => on ? a.id : now === a.id ? null : now)} onAnswered={() => next(a.id)} />)}
    </section>)}
  </Panel>;
}
