"use client";

import { useTranslations } from "next-intl";
import type { AuditQuestion } from "@/lib/api/audit-questions";
import { conclusionOf } from "@/lib/samples";
import { Badge } from "@atesta/ui/badge";

const STATE = { waiting_organization: "questionWaits", waiting_auditor: "questionAnswered", resolved: "questionResolved" } as const;
const CONCLUDED = { sufficient: "conclusionSufficient", insufficient: "conclusionInsufficient" } as const;

/** Who an auditor's question waits for or, for a closed measure of a sample, what the auditor concluded. */
export function QuestionBadge({ question: q }: { question: AuditQuestion }) {
  const t = useTranslations("auditQuestions");
  const conclusion = conclusionOf(q)?.conclusion;
  return conclusion ? <Badge state={CONCLUDED[conclusion]}>{t(`conclusion.${conclusion}`)}</Badge> : <Badge state={STATE[q.status]}>{t(`status.${q.status}`)}</Badge>;
}
