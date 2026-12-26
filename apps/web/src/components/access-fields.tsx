"use client";

import { useTranslations } from "next-intl";
import { useId, useState } from "react";
import { RATE_LIMITS, type Scope, SCOPES } from "@/lib/api/tokens";
import { Icon } from "@atesta/ui/icons";

const EXPIRIES = [30, 90, 180, 365] as const;

/** What a key or an agent may do and for how long: permissions, none ticked by default, expiry
 *  and limit. `read` gives the chosen values, or null (and the message) with no permission. */
export function useAccess() {
  const [scopes, setScopes] = useState<ReadonlySet<Scope>>(new Set());
  const [missing, setMissing] = useState(false);
  const set = (next: ReadonlySet<Scope>) => { setScopes(next); setMissing(false); };
  return {
    scopes, missing, set,
    clear: () => set(new Set()),
    toggle: (scope: Scope) => { const next = new Set(scopes); if (next.has(scope)) next.delete(scope); else next.add(scope); set(next); },
    read: (form: HTMLFormElement) => {
      if (scopes.size === 0) { setMissing(true); return null; }
      const data = new FormData(form);
      return { expires_in_days: Number(data.get("expires_in_days") ?? 90), scopes: [...SCOPES.read, ...SCOPES.write].filter((s) => scopes.has(s)), rate_limit_per_minute: Number(data.get("rate_limit_per_minute") ?? 60) };
    },
  };
}

export function AccessFields({ access }: { access: ReturnType<typeof useAccess> }) {
  const t = useTranslations("integrations");
  const ids = { expiry: useId(), limit: useId(), scopesHelp: useId() };
  return <>
    <span><label htmlFor={ids.expiry}>{t("expiry")}</label>
      <select id={ids.expiry} name="expires_in_days" defaultValue={90}>{EXPIRIES.map((d) => <option key={d} value={d}>{t("days", { count: d })}</option>)}</select></span>
    <span><label htmlFor={ids.limit}>{t("rateLimit")}</label>
      <select id={ids.limit} name="rate_limit_per_minute" defaultValue={60}>{RATE_LIMITS.map((n) => <option key={n} value={n}>{t("perMinute", { count: n })}</option>)}</select></span>
    <fieldset className="routine-form-wide" aria-describedby={ids.scopesHelp}><legend>{t("scopes")}</legend>
      <p id={ids.scopesHelp} className="text-sm text-muted">{t("scopesHelp")}</p>
      {(["read", "write"] as const).map((group) => <fieldset key={group}><legend>{t(`scopeGroup.${group}`)}</legend>
        {SCOPES[group].map((scope) => <span key={scope} className="checkbox-row"><input id={`${ids.scopesHelp}-${scope}`} type="checkbox" checked={access.scopes.has(scope)} onChange={() => access.toggle(scope)} />
          <label htmlFor={`${ids.scopesHelp}-${scope}`}>{t(`scope.${scope}`)}</label></span>)}</fieldset>)}
      <button type="button" className="dashboard-button" onClick={() => { access.set(new Set(SCOPES.read)); }}>{t("readOnlyPreset")}</button>
    </fieldset>
    {access.missing ? <p role="alert" className="routine-form-wide rounded-md border border-danger px-3 py-2 text-danger"><Icon name="overdue" />{t("scopesRequired")}</p> : null}
  </>;
}
