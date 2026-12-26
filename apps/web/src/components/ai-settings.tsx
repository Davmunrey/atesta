"use client";

import { useFormatter, useLocale, useTranslations } from "next-intl";
import { useAiStatus, useSetAi } from "@/lib/api/ai";
import type { Membership } from "@/lib/org";
import { ErrorMessage } from "@atesta/ui/error-message";
import { percent } from "@atesta/ui/format";
import { LoadError, Panel } from "@atesta/ui/page-frame";

/** In Settings: the owner decides, after reading who processes the text and what is sent (ai-drafts spec). */
export function AiPanel({ org }: { org: Membership }) {
  const t = useTranslations("ai");
  const format = useFormatter();
  const locale = useLocale();
  const query = useAiStatus(org.organization_id);
  const set = useSetAi(org.organization_id);
  if (query.isError) return <Panel title={t("title")}><LoadError error={query.error} onRetry={() => void query.refetch()} /></Panel>;
  const ai = query.data;
  if (!ai?.available || !ai.provider) return null; // nothing to decide in this installation
  const provider = ai.provider;
  if (ai.needs_plan) return <Panel title={t("title")}><p>{t("terms.what")} {t("needsPlan")}</p></Panel>;
  return <Panel title={t("title")} description={ai.enabled && ai.enabled_at ? t("on", { date: format.dateTime(new Date(ai.enabled_at), { dateStyle: "medium" }) }) : t("off")} className="panel-flow">
    <ul className="ai-terms">
      <li>{t("terms.what")}</li>
      <li>{t("terms.where", { provider })}</li>
      <li>{t("terms.sent")}</li>
      <li>{t("terms.names")}</li>
      <li>{t("terms.person")}</li>
    </ul>
    {ai.enabled ? <p>{t("used", { percent: percent(locale, ai.used_percent) })}</p> : null}
    <p><button type="button" className={ai.enabled ? "dashboard-button" : "button-primary"} disabled={set.isPending}
      onClick={() => set.mutate({ enabled: !ai.enabled, provider })}>{t(ai.enabled ? "turnOff" : "turnOn")}</button></p>
    {set.isError ? <ErrorMessage error={set.error} /> : null}
  </Panel>;
}
