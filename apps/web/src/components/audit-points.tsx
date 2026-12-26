"use client";

import { useTranslations } from "next-intl";
import { type FormEvent, useId, useState } from "react";
import { useDraftAuditPoints } from "@/lib/api/ai";
import type { Audit } from "@/lib/api/audits";
import { useRegister } from "@/lib/api/register-hooks";
import { AiDraftResult } from "./ai-draft";
import { CreatePanel, type CreateState } from "./create-panel";
import { useFrameworkName } from "./record-facts";

/** What to look at in one measure (ai-drafts spec). A point becomes a finding only when a person writes it and says of what kind. */
export function AuditPointsPanel({ audit, orgId, panel, onFinding }: { audit: Audit; orgId: string; panel: CreateState; onFinding: (detail: string) => void }) {
  const t = useTranslations("routines.audits");
  const ask = useDraftAuditPoints(orgId, audit.id);
  const nameOf = useFrameworkName(orgId);
  const id = useId();
  const [framework, setFramework] = useState(audit.frameworks[0]!);
  const [code, setCode] = useState("");
  const submit = (e: FormEvent<HTMLFormElement>) => {
    e.preventDefault();
    ask.mutate({ framework_key: framework, requirement_code: code });
  };
  // Closing keeps the points: a person writes a finding from one and comes back for the next.
  return <CreatePanel panel={panel} title={t("aiPoints")} description={t("aiPointsHelp")}>
    <form onSubmit={submit} className="routine-form">
      {audit.frameworks.length > 1 ? <span className="routine-form-wide"><label htmlFor={`${id}-framework`}>{t("aiFramework")}</label>
        <select id={`${id}-framework`} value={framework} onChange={(e) => { setFramework(e.target.value); setCode(""); ask.reset(); }}>
          {audit.frameworks.map((key) => <option key={key} value={key}>{nameOf(key)}</option>)}</select></span> : null}
      <Measures id={`${id}-code`} orgId={orgId} framework={framework} value={code} onChange={(next) => { setCode(next); ask.reset(); }} />
      <div className="form-actions"><button type="submit" className="button-primary" disabled={ask.isPending}>{t("aiAsk")}</button></div>
    </form>
    <AiDraftResult asked={ask} part={(p) => <button type="button" className="dashboard-button" onClick={() => { panel.close(); onFinding(p.text); }}>{t("aiFinding")}</button>} />
  </CreatePanel>;
}

function Measures({ id, orgId, framework, value, onChange }: { id: string; orgId: string; framework: string; value: string; onChange: (code: string) => void }) {
  const t = useTranslations("routines.audits");
  const register = useRegister(orgId, framework);
  const measures = (register.data?.items ?? []).filter((i) => (i.assessment?.applicability ?? i.proposal.decision) !== "not_applicable");
  return <span className="routine-form-wide"><label htmlFor={id}>{t("aiMeasure")}</label>
    <select id={id} required value={value} onChange={(e) => onChange(e.target.value)}><option value="" disabled>{register.isPending ? t("loading") : t("choose")}</option>
      {measures.map((i) => <option key={i.code} value={i.code}>{i.code} · {i.title_en ?? i.title_es}</option>)}</select></span>;
}
