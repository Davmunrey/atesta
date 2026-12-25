"use client";

import { useTranslations } from "next-intl";
import { type FormEvent, useId, useState } from "react";
import { decodeText, parsePeople, type TrainingPerson, useAddPeople, useRemovePerson, useTrainingPeople } from "@/lib/api/employees";
import { type Membership, orgHome, orgTraining } from "@/lib/org";
import { canReviewControls, isContributor } from "@/lib/permissions";
import { ApiError } from "@atesta/ui/api-error";
import { ErrorMessage } from "@atesta/ui/error-message";
import { Icon } from "@atesta/ui/icons";
import { Empty, LoadError, Loading, PageHeader, Panel } from "@atesta/ui/page-frame";
import { CreateButton, CreatePanel, type CreateState, useCreatePanel } from "./create-panel";

/** Whoever has to complete the training courses, without an account (employee-training spec). */
export function TrainingPeopleView({ org }: { org: Membership }) {
  return isContributor(org.role) ? <People org={org} /> : <ErrorMessage error={new ApiError(403, "identity.forbidden")} />;
}

function People({ org }: { org: Membership }) {
  const t = useTranslations("routines.trainingPeople");
  const training = useTranslations("routines.training");
  const list = useTrainingPeople(org.organization_id);
  const admin = canReviewControls(org.role);
  const form = useCreatePanel();
  const [saved, setSaved] = useState<{ added: number; updated: number } | null>(null);
  return <div className="panel-grid">
    <PageHeader crumbs={[{ label: org.organization_name, href: orgHome(org.organization_id) }, { label: training("title"), href: orgTraining(org.organization_id) }, { label: t("title") }]} title={t("title")} help={t("intro")}
      actions={admin ? <CreateButton panel={form}>{t("add")}</CreateButton> : null} />
    {admin ? <AddPeople orgId={org.organization_id} panel={form} onSaved={setSaved} /> : null}
    {saved ? <p role="status" className="notice"><Icon name="done" />{t("saved", saved)}</p> : null}
    <Panel>
      {list.isPending ? <Loading label={t("loading")} /> : list.isError ? <LoadError error={list.error} onRetry={() => void list.refetch()} />
        : list.data.people.length === 0 ? <Empty><strong className="empty-title">{t("empty")}</strong> {t("emptyHelp")}</Empty>
        : <><p className="mb-4 text-muted tabular-nums">{t("count", { count: list.data.people.length, limit: list.data.limit })}</p>
          <div className="table-region" role="region" aria-label={t("list")} tabIndex={0}><table className="w-full text-left">
            <thead><tr><th scope="col">{t("name")}</th><th scope="col">{t("email")}</th><th scope="col">{t("team")}</th><th scope="col">{t("pending")}</th>{admin ? <th scope="col"><span className="sr-only">{t("remove")}</span></th> : null}</tr></thead>
            <tbody>{list.data.people.map((p) => <PersonRow key={p.id} orgId={org.organization_id} person={p} admin={admin} />)}</tbody>
          </table></div></>}
    </Panel>
  </div>;
}

function PersonRow({ orgId, person: p, admin }: { orgId: string; person: TrainingPerson; admin: boolean }) {
  const t = useTranslations("routines.trainingPeople");
  const remove = useRemovePerson(orgId);
  const [asking, setAsking] = useState(false);
  return <tr>
    <td data-label={t("name")}>{p.full_name}</td><td data-label={t("email")} className="break-all">{p.email}</td>
    <td data-label={t("team")}>{p.team || <span className="text-muted">{t("none")}</span>}</td>
    <td data-label={t("pending")} className="tabular-nums">{p.pending}</td>
    {admin ? <td data-label={t("actions")}>{asking ? <div className="confirm-row" role="group" aria-label={t("removeName", { name: p.full_name })}>
      <p>{t("removeAsk", { name: p.full_name })}</p>
      <button type="button" className="button-danger" disabled={remove.isPending} onClick={() => remove.mutate(p.id)}>{t("removeConfirm")}</button>
      <button type="button" className="dashboard-button" onClick={() => setAsking(false)}>{t("cancel")}</button>
    </div> : <button type="button" className="dashboard-button" aria-label={t("removeName", { name: p.full_name })} onClick={() => setAsking(true)}>{t("remove")}</button>}
      {remove.isError ? <ErrorMessage error={remove.error} /> : null}</td> : null}
  </tr>;
}

function AddPeople({ orgId, panel, onSaved }: { orgId: string; panel: CreateState; onSaved: (saved: { added: number; updated: number }) => void }) {
  const t = useTranslations("routines.trainingPeople");
  const add = useAddPeople(orgId);
  const ids = { lines: useId(), help: useId(), file: useId() };
  const [text, setText] = useState("");
  const { people, bad } = parsePeople(text);
  async function readFile(file: File | undefined) { if (file) setText(decodeText(await file.arrayBuffer())); }
  function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    add.mutate(people, { onSuccess: (saved) => { setText(""); onSaved(saved); panel.close(); } });
  }
  return <CreatePanel panel={panel} title={t("add")} description={t("addHelp")}>
    <form onSubmit={submit} className="routine-form">
      <span className="routine-form-wide"><label htmlFor={ids.lines}>{t("lines")}</label>
        <textarea id={ids.lines} rows={8} value={text} onChange={(e) => setText(e.target.value)} aria-describedby={ids.help} />
        <span id={ids.help} className="text-sm text-muted">{t("linesHelp", { count: people.length })}</span>
        {bad.length > 0 ? <span role="status" className="text-sm">{t("badLines", { count: bad.length, lines: bad.slice(0, 10).join(", ") + (bad.length > 10 ? "…" : "") })}</span> : null}
      </span>
      <span className="routine-form-wide"><label htmlFor={ids.file}>{t("file")}</label>
        <input id={ids.file} type="file" accept=".csv,.txt,text/csv,text/plain" onChange={(e) => void readFile(e.target.files?.[0])} /></span>
      <div className="form-actions"><button type="submit" className="button-primary" disabled={add.isPending || people.length === 0}>{t("save")}</button></div>
      {add.isError ? <ErrorMessage error={add.error} /> : null}
    </form>
  </CreatePanel>;
}
