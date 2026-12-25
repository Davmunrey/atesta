"use client";

import { useTranslations } from "next-intl";
import { type FormEvent, useId, useState } from "react";
import { sha256Of, useApprovePolicy, useSingleMutate } from "@/lib/api/routines";
import { ErrorMessage } from "@atesta/ui/error-message";
import { isoToday } from "@/lib/today";

/** Records a person's approval: of one exact text (`textNumber`), or of a linked document, whose
 *  hash the browser computes when the file is chosen (written-policies spec). */
export function ApproveForm({ policyId, orgId, textNumber = null, version = "", approver = "", onDone }: {
  policyId: string; orgId: string; textNumber?: number | null; version?: string; approver?: string; onDone: () => void;
}) {
  const t = useTranslations("routines.policies");
  const approve = useApprovePolicy(orgId);
  const send = useSingleMutate(approve);
  const ids = { version: useId(), approver: useId(), date: useId(), file: useId(), help: useId(), read: useId() };
  const [hash, setHash] = useState<string | null>(null);
  const today = isoToday();
  function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const data = new FormData(e.currentTarget);
    send({ policyId, body: {
      version: String(data.get("version") ?? ""), approver_name: String(data.get("approver") ?? ""),
      approved_on: String(data.get("approved_on") ?? ""), sha256: hash, text_number: textNumber,
    } }, { onSuccess: onDone });
  }
  return <form onSubmit={submit} className="routine-form">
    <span><label htmlFor={ids.version}>{t("version")}</label><input id={ids.version} name="version" required maxLength={50} defaultValue={version} /></span>
    <span><label htmlFor={ids.approver}>{t("approver")}</label><input id={ids.approver} name="approver" required maxLength={200} defaultValue={approver} /></span>
    <span><label htmlFor={ids.date}>{t("approvedOn")}</label><input id={ids.date} name="approved_on" type="date" required defaultValue={today} /></span>
    {textNumber === null ? <span className="routine-form-wide"><label htmlFor={ids.file}>{t("file")}</label>
      <input id={ids.file} type="file" aria-describedby={ids.help} onChange={(e) => { const f = e.target.files?.[0]; if (f) void sha256Of(f).then(setHash); else setHash(null); }} />
      <span id={ids.help} className="text-sm text-muted">{hash ? t("hash", { hash: `${hash.slice(0, 16)}…` }) : t("fileHelp")}</span></span>
      : <span className="routine-form-wide"><span className="policy-read"><input id={ids.read} type="checkbox" required /><label htmlFor={ids.read}>{t("read")}</label></span></span>}
    <div className="form-actions"><button type="submit" className="button-primary" disabled={approve.isPending}>{t("record")}</button></div>
    {approve.isError ? <ErrorMessage error={approve.error} /> : null}
  </form>;
}
