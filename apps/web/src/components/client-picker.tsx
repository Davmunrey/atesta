"use client";

import { useTranslations } from "next-intl";
import type { Dispatch, SetStateAction } from "react";
import { ErrorMessage } from "@atesta/ui/error-message";
import type { Membership } from "@/lib/org";

/** What happened with one client: each is its own request, in its own tenant context (ADR-012). */
export type Result = { org: Membership; error: Error | null };

/** Which clients something is done for at once: their brand, or a token for each. */
export function ClientPicker({ clients, picked, onPick, disabled }: { clients: Membership[]; picked: string[]; onPick: Dispatch<SetStateAction<string[]>>; disabled: boolean }) {
  const t = useTranslations("clientPicker");
  const all = picked.length === clients.length;
  const toggle = (id: string) => onPick((now) => now.includes(id) ? now.filter((x) => x !== id) : [...now, id]);
  return <fieldset className="routine-form-wide" disabled={disabled}><legend>{t("clients")}</legend>
    <p><button type="button" className="dashboard-button" onClick={() => onPick(all ? [] : clients.map((c) => c.organization_id))}>{all ? t("pickNone") : t("pickAll")}</button></p>
    <ul className="framework-choice">{clients.map((c) => <li key={c.organization_id}><label>
      <input type="checkbox" checked={picked.includes(c.organization_id)} onChange={() => toggle(c.organization_id)} />
      <span>{c.organization_name}</span></label></li>)}</ul></fieldset>;
}

/** The clients it could not be done for, each with its reason. */
export function NotDone({ label, failed }: { label: string; failed: Result[] }) {
  return <div role="alert"><p>{label}</p>
    <ul className="dossier-list">{failed.map((r) => <li key={r.org.organization_id}>{r.org.organization_name}: <ErrorMessage error={r.error!} /></li>)}</ul></div>;
}
