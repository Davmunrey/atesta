import { useTranslations } from "next-intl";
import type { UseQueryResult } from "@tanstack/react-query";
import { useAiSystems } from "@/lib/api/ai-systems";
import { useAssets } from "@/lib/api/assets";
import { useAudits } from "@/lib/api/audits";
import { useContinuity } from "@/lib/api/continuity";
import { useMeetings, useObjectives } from "@/lib/api/governance";
import { usePrivacyRequests, useProcessingRegister } from "@/lib/api/privacy";
import type { RecordKey } from "@/lib/api/register-hooks";
import { useRiskRegister } from "@/lib/api/risk-register";
import { systemsChanged, useAccessReviews, useIncidents, usePolicies, useRoutinesDue, useTrainingCampaigns } from "@/lib/api/routines";
import { useSuppliers } from "@/lib/api/suppliers";
import { FOR_QUEUE } from "@/lib/late-answers";
import { orgAccessReviews, orgAiSystems, orgAssets, orgAudits, orgContinuity, orgGovernance, orgIncidents, orgPolicies, orgPrivacy, orgRisks, orgSuppliers, orgTraining } from "@/lib/org";
import { type RecordState, useRecordStates } from "./record-summary";

/** One register: where it is and how it stands, with the reading its own page leads with (console-unification spec).
 *  `null` until it has answered, or if it fails. */
export type RecordRow = { key: RecordKey; name: string; href: string; pending: boolean; failed: boolean; state: RecordState | "empty" | null };

type Asked = Pick<UseQueryResult, "isPending" | "isError">;

/** Every register of the organization, for the home's table and the page of records. `every`: the home leaves the inventories out, and does not ask. */
export function useRecordRows(id: string, { every = true } = {}): RecordRow[] {
  const r = useTranslations("routines");
  const names = useTranslations("console");
  const privacyText = useTranslations("privacy");
  const riskText = useTranslations("risks");
  const governanceText = useTranslations("governance");
  const states = useRecordStates();
  const policies = usePolicies(id);
  const reviews = useAccessReviews(id);
  const changed = systemsChanged(useRoutinesDue(id, FOR_QUEUE).data);
  const training = useTrainingCampaigns(id);
  const incidents = useIncidents(id);
  const suppliers = useSuppliers(id);
  const audits = useAudits(id);
  const continuity = useContinuity(id);
  const risks = useRiskRegister(id);
  const assets = useAssets(id, every);
  const aiSystems = useAiSystems(id, every);
  const register = useProcessingRegister(id);
  const requests = usePrivacyRequests(id);
  const objectives = useObjectives(id);
  const meetings = useMeetings(id);
  const both = (a: Asked, b: Asked): Asked => ({ isPending: a.isPending || b.isPending, isError: a.isError || b.isError }) as Asked;
  const row = (key: RecordKey, name: string, href: string, query: Asked, none: boolean, read: () => RecordState): RecordRow =>
    ({ key, name, href, pending: query.isPending && !query.isError, failed: query.isError, state: query.isPending || query.isError ? null : none ? "empty" : read() });
  return [
    row("policies", r("policies.title"), orgPolicies(id), policies, !policies.data?.length, () => states.policies(policies.data!)),
    row("access_reviews", r("access.title"), orgAccessReviews(id), reviews, !reviews.data?.length && changed === 0, () => states.access(reviews.data!, changed)),
    row("training", r("training.title"), orgTraining(id), training, !training.data?.length, () => states.training(training.data!)),
    row("incidents", r("incidents.title"), orgIncidents(id), incidents, !incidents.data?.length, () => states.incidents(incidents.data!)),
    row("suppliers", r("suppliers.title"), orgSuppliers(id), suppliers, !suppliers.data?.length, () => states.suppliers(suppliers.data!)),
    row("audits", r("audits.title"), orgAudits(id), audits, !audits.data?.length, () => states.audits(audits.data!)),
    row("continuity", r("continuity.title"), orgContinuity(id), continuity, !continuity.data?.length, () => states.continuity(continuity.data!)),
    row("risks", riskText("title"), orgRisks(id), risks, !risks.data || risks.data.risks.length + risks.data.analyses.length === 0, () => states.register(risks.data!)),
    row("privacy", privacyText("title"), orgPrivacy(id), both(register, requests), !register.data?.activities.length && !requests.data?.length, () => states.privacy(register.data!, requests.data!)),
    row("governance", governanceText("title"), orgGovernance(id), both(objectives, meetings), !objectives.data?.length && !meetings.data?.length, () => states.governance(objectives.data!, meetings.data!)),
    ...(every ? [row("assets", names("assets"), orgAssets(id), assets, !assets.data?.assets.length, () => states.assets(assets.data!)),
      row("ai_systems", names("aiSystems"), orgAiSystems(id), aiSystems, !aiSystems.data?.length, () => states.aiSystems(aiSystems.data!))] : []),
  ];
}
