"use client";

import Link from "next/link";
import { useTranslations } from "next-intl";
import { type AiSystem, useAiRules, useAiSystems, useCreateAiSystem } from "@/lib/api/ai-systems";
import { goTo } from "@/lib/navigation";
import { type Membership, orgAiSystem, orgHome } from "@/lib/org";
import { isContributor } from "@/lib/permissions";
import { Badge } from "@atesta/ui/badge";
import { Empty, LoadError, Loading, PageHeader, Panel } from "@atesta/ui/page-frame";
import type { State } from "@atesta/ui/severity";
import { AiSystemForm } from "./ai-system-form";
import { CreateButton, CreatePanel, useCreatePanel } from "./create-panel";
import { LegalNotice, OfficialText } from "./privacy-rules";
import { useDay } from "./record-facts";
import { RecordSummary, useRecordStates } from "./record-summary";

const STATES = { unassessed: "aiUnassessed", changed: "aiChanged", proceed: "aiAssessed", stop: "aiStopped" } as const satisfies Record<AiSystem["state"], State>;

/** What the last assessment says of the system as it is now. A person decided it (ADR-005). */
export function AiStateBadge({ system: s }: { system: Pick<AiSystem, "state" | "ended_on"> }) {
  const t = useTranslations("aiSystems");
  const day = useDay();
  if (s.ended_on) return <Badge state="aiEnded">{t("ended", { date: day(s.ended_on) })}</Badge>;
  return <Badge state={STATES[s.state]}>{t(`states.${s.state}`)}</Badge>;
}

/** The register of AI systems (ai-systems spec): what each one is for, who answers for it and what was decided. */
export function AiSystemsView({ org }: { org: Membership }) {
  const t = useTranslations("aiSystems");
  const orgId = org.organization_id;
  const query = useAiSystems(orgId);
  const rules = useAiRules(orgId);
  const create = useCreateAiSystem(orgId);
  const states = useRecordStates();
  const form = useCreatePanel();
  const systems = query.data;
  const edits = isContributor(org.role);
  return <div className="panel-grid">
    <PageHeader crumbs={[{ label: org.organization_name, href: orgHome(orgId) }, { label: t("title") }]} title={t("title")} help={t("intro")}
      actions={edits ? <CreateButton panel={form}>{t("create")}</CreateButton> : null} />
    {edits ? <CreatePanel panel={form} title={t("create")} description={t("createHelp")}>
      {rules.data ? <AiSystemForm orgId={orgId} rules={rules.data} pending={create.isPending} error={create.error} submitLabel={t("add")}
        onSubmit={(body) => create.mutate(body, { onSuccess: (s) => goTo(orgAiSystem(orgId, s.id)) })} />
        : rules.isError ? <LoadError error={rules.error} onRetry={() => void rules.refetch()} /> : <Loading label={t("loading")} />}
    </CreatePanel> : null}
    {systems?.some((s) => !s.ended_on) ? <RecordSummary state={states.aiSystems(systems)} /> : null}
    <Panel>
      {!systems ? query.isError ? <LoadError error={query.error} onRetry={() => void query.refetch()} /> : <Loading label={t("loading")} />
        : systems.length === 0 ? <Empty><strong className="empty-title">{t("empty")}</strong> {t("emptyHelp")}</Empty>
        : <SystemTable orgId={orgId} systems={systems} />}
    </Panel>
    {rules.data ? <Panel title={t("official")} help={t("officialHelp")}>
      <OfficialText rule={rules.data.definition} summary={t("whatIsOne")} />
      <OfficialText rule={rules.data.application} summary={t("whenItApplies")} />
      <LegalNotice rules={rules.data} />
    </Panel> : null}
  </div>;
}

function SystemTable({ orgId, systems }: { orgId: string; systems: AiSystem[] }) {
  const t = useTranslations("aiSystems");
  const rows = [...systems.filter((s) => !s.ended_on), ...systems.filter((s) => s.ended_on)]; // those no longer used, last
  return <div className="table-region" role="region" aria-label={t("list")} tabIndex={0}><table className="w-full text-left">
    <thead><tr><th scope="col">{t("system")}</th><th scope="col">{t("fields.supplier")}</th><th scope="col">{t("fields.owner")}</th><th scope="col">{t("use")}</th><th scope="col">{t("assessment")}</th></tr></thead>
    <tbody>{rows.map((s) => <tr key={s.id}>
      <td data-label={t("system")}><Link href={orgAiSystem(orgId, s.id)} className="text-link underline">{s.name}</Link></td>
      <td data-label={t("fields.supplier")}>{s.supplier_name ?? "—"}</td>
      <td data-label={t("fields.owner")}>{s.owner || (s.ended_on ? "—" : <Badge state="aiUnowned">{t("unowned")}</Badge>)}</td>
      <td data-label={t("use")}>{t(`uses.${s.use}`)}</td>
      <td data-label={t("assessment")}><AiStateBadge system={s} /></td>
    </tr>)}</tbody>
  </table></div>;
}
