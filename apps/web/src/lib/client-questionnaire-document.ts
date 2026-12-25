import { createTranslator } from "next-intl";
import type { ClientQuestionnaire } from "@/lib/api/client-questionnaires";
import type { DocumentFile } from "@/lib/document";
import { isoToday } from "@/lib/today";
import en from "../../messages/en.json";
import es from "../../messages/es.json";

/** The questions with their answers, for a client to read (client-questionnaires spec). It is written in the
 *  questionnaire's language, whatever the page's, and carries nothing that is only for the organization: no
 *  proposal, record, author or doubt. */
export function answersDocument(q: ClientQuestionnaire, organization: string): DocumentFile {
  const t = createTranslator({ locale: q.lang, messages: q.lang === "en" ? en as unknown as typeof es : es, namespace: "clientQuestionnaires.doc" });
  const numbered = q.asked.some((a) => a.reference !== "");
  const sections = q.asked.some((a) => a.section !== "");
  const columns = [...(numbered ? [t("reference")] : []), ...(sections ? [t("section")] : []), t("question"), t("answer"), t("comment")];
  const rows = q.asked.map((a) => [...(numbered ? [a.reference] : []), ...(sections ? [a.section] : []), a.text,
    a.answer?.value ? t(`values.${a.answer.value}`) : "", a.answer?.text ?? ""]);
  const table = { name: t("sheet"), columns, rows };
  const title = t("title", { title: q.title });
  return {
    name: `${q.client} ${q.title}`, stamp: q.sent_on ?? isoToday(), title, subtitle: t("subtitle", { organization, client: q.client }),
    notice: t("notice", { organization }), notes: [], lang: q.lang ?? "es",
    blocks: [{ kind: "table", table }], sheets: [table], flat: table,
  };
}
