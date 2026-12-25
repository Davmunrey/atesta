"use client";

import Link from "next/link";
import { useTranslations } from "next-intl";
import { type FormEvent, useEffect, useId, useRef, useState } from "react";
import { type Followup, type Question, useChangeFollowup, useCreateFollowup, useSupplierFollowups } from "@/lib/api/supplier-assessments";
import { type Membership, orgSupplierAssessment } from "@/lib/org";
import { canReviewControls } from "@/lib/permissions";
import { ErrorMessage } from "@atesta/ui/error-message";
import { LoadError, Loading, Panel } from "@atesta/ui/page-frame";
import { usePageShown } from "@/lib/late-answers";
import { useMe } from "./auth-gate";
import { PlanFields, TrackedItem, planOf } from "./corrective-actions";

/** What is pending from a supplier, whichever questionnaire it comes from (supplier-assessment spec). */
export function SupplierFollowups({ supplierId, org, open }: { supplierId: string; org: Membership; open: boolean }) {
  const t = useTranslations("assessments.followups");
  const query = useSupplierFollowups(org.organization_id, supplierId);
  const [adding, setAdding] = useState(false);
  const anchor = useRef<HTMLDivElement>(null);
  const shown = usePageShown();
  const loaded = !query.isPending && shown;
  useEffect(() => { // a link from "Ahora" lands here once the list has its height
    if (loaded && window.location.hash === "#followups") anchor.current?.scrollIntoView({ block: "start" });
  }, [loaded]);
  return <div ref={anchor} id="followups" className="followups-anchor"><Panel title={t("title")} help={t("help")}>
    {query.isPending ? <Loading label={t("loading")} /> : query.isError ? <LoadError error={query.error} onRetry={() => void query.refetch()} />
      : query.data.length === 0 ? <p className="text-muted">{t("empty")}</p>
      : <FollowupList items={query.data} supplierId={supplierId} org={org} linked />}
    {!open || !canReviewControls(org.role) ? null : adding ? <AddFollowup supplierId={supplierId} orgId={org.organization_id} close={() => setAdding(false)} />
      : <div className="form-actions"><button type="button" className="dashboard-button" onClick={() => setAdding(true)}>{t("add")}</button></div>}
  </Panel></div>;
}

export function FollowupList({ items, supplierId, org, linked = false }: { items: Followup[]; supplierId: string; org: Membership; linked?: boolean }) {
  return <ul className="action-list">{items.map((f) => <FollowupItem key={f.id} followup={f} supplierId={supplierId} org={org} linked={linked} />)}</ul>;
}

function FollowupItem({ followup: f, supplierId, org, linked }: { followup: Followup; supplierId: string; org: Membership; linked: boolean }) {
  const t = useTranslations("assessments.followups");
  const me = useMe();
  const change = useChangeFollowup(org.organization_id, supplierId, f.id);
  const from = f.question ? t("fromQuestion", { number: f.question }) : f.assessment_id ? t("fromAssessment") : null;
  return <TrackedItem item={f} change={change} orgId={org.organization_id} canEdit={canReviewControls(org.role)} role={org.role} userId={me.id}
    origin={from && linked && f.assessment_id ? <Link className="text-link underline" href={orgSupplierAssessment(org.organization_id, f.assessment_id)}>{from}</Link> : from} />;
}

/** Adds what is missing; from an answer, it keeps which question asked for it. */
export function AddFollowup({ supplierId, orgId, assessmentId = null, question = null, close }: {
  supplierId: string; orgId: string; assessmentId?: string | null; question?: { number: number; text: Question["text"] } | null; close: () => void;
}) {
  const t = useTranslations("assessments.followups");
  const id = useId();
  const create = useCreateFollowup(orgId, supplierId);
  function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const form = e.currentTarget;
    const data = new FormData(form);
    create.mutate({ title: String(data.get("title") ?? ""), detail: String(data.get("detail") ?? ""), assessment_id: assessmentId, question: question?.number ?? null, ...planOf(form) }, { onSuccess: close });
  }
  return <form onSubmit={submit} className="register-form" aria-label={question ? t("addFor", { number: question.number }) : t("add")}>
    <label htmlFor={`${id}-title`}>{t("what")}</label><input id={`${id}-title`} name="title" required maxLength={200} autoFocus />
    <label htmlFor={`${id}-detail`}>{t("detail")}</label><textarea id={`${id}-detail`} name="detail" maxLength={2000} rows={3} />
    <PlanFields orgId={orgId} id={id} owner="" due="" />
    {create.isError ? <ErrorMessage error={create.error} /> : null}
    <div className="form-actions"><button type="submit" className="button-primary" disabled={create.isPending}>{t("save")}</button>
      <button type="button" className="dashboard-button" onClick={close}>{t("cancel")}</button></div>
  </form>;
}
