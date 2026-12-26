"use client";

import type { UseMutationResult } from "@tanstack/react-query";
import { useTranslations } from "next-intl";
import { type ReactNode, useEffect, useRef } from "react";
import type { AiDraft, AiDraftPart } from "@/lib/api/ai";
import { ErrorMessage } from "@atesta/ui/error-message";
import { Icon } from "@atesta/ui/icons";

type Asked<T extends AiDraft> = Pick<UseMutationResult<T, Error, never>, "data" | "error" | "isPending">;

/**
 * A draft as a person reads it before using any of it (ai-drafts spec): the text, what to check and the passages it
 * rests on. Whatever is done with it is in `children`, or beside each part.
 */
export function AiDraftResult<T extends AiDraft>({ asked, lang, lost = [], part, children }: {
  asked: Asked<T>; lang?: string; /** What the text had and the draft does not. */ lost?: string[]; part?: (part: AiDraftPart) => ReactNode; children?: (draft: T) => ReactNode;
}) {
  const t = useTranslations("ai");
  const result = useRef<HTMLElement>(null);
  const draft = asked.isPending ? undefined : asked.data;
  // It took a while and it is below what was pressed: take the person there.
  useEffect(() => { if (draft?.enough) result.current?.focus(); }, [draft]);
  if (asked.isPending) return <p className="state-loading" role="status" aria-busy="true">{t("writing")}</p>;
  if (asked.error) return <ErrorMessage error={asked.error} />;
  if (!draft) return null;
  if (!draft.enough) return <p role="status">{t("notEnough")}</p>;
  return <section ref={result} tabIndex={-1} className="ai-draft" aria-label={t("draft")}>
    <p className="text-sm text-muted">{t("readFirst")}</p>
    <Check title={t("toCheck", { count: draft.to_check.length })} items={draft.to_check} />
    <Check title={t("leftOut")} items={lost} />
    <ol className="ai-parts">{draft.parts.map((p, i) => <li key={i}>
      {part ? <p className="font-medium">{t(`kinds.${p.kind as "check" | "weak"}`)}</p> : null}
      <p className="typed-lines wrap-anywhere" lang={lang}>{p.text}</p>
      <p className="text-sm text-muted">{t("restsOn", { sources: p.sources.join(", ") })}</p>
      {part?.(p)}
    </li>)}</ol>
    <details className="ai-sources"><summary>{t("sources", { count: draft.sources.length })}</summary>
      <dl>{draft.sources.map((s) => <div key={s.id}><dt>{s.id} · {s.about}</dt><dd className="typed-lines wrap-anywhere">{s.text}</dd></div>)}</dl></details>
    {children ? <div className="form-actions">{children(draft)}</div> : null}
  </section>;
}

function Check({ title, items }: { title: string; items: string[] }) {
  if (items.length === 0) return null;
  return <div className="ai-check"><p><Icon name="pending" size={18} />{title}</p><ul>{items.map((x) => <li key={x}>{x}</li>)}</ul></div>;
}
