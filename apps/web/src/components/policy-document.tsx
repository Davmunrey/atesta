"use client";

import { useTranslations } from "next-intl";
import { useMemo } from "react";
import { type Inline, changedLines, parsePolicy } from "@/lib/policy-text";

function Content({ content }: { content: Inline[] }) {
  const t = useTranslations("routines.policy");
  return content.map((c, i) => c.kind === "bold" ? <strong key={i}>{c.text}</strong>
    : c.kind === "gap" ? <mark key={i} className="policy-gap">{c.text || t("gapUnnamed")}</mark> : <span key={i}>{c.text}</span>);
}

/** A policy's text on screen and on paper: text only, whatever it contains (rule 5). */
export function PolicyDocument({ body }: { body: string }) {
  const blocks = useMemo(() => parsePolicy(body), [body]);
  return <div className="policy-document">{blocks.map((b, i) => {
    if (b.kind === "heading") {
      const Tag = b.level === 3 ? "h4" : "h3"; // the page title is h1 and its panel h2
      return <Tag key={i}><Content content={b.content} /></Tag>;
    }
    if (b.kind === "paragraph") return <p key={i}><Content content={b.content} /></p>;
    const items = b.items.map((item, k) => <li key={k}><Content content={item} /></li>);
    return b.kind === "steps" ? <ol key={i} start={b.start}>{items}</ol> : <ul key={i}>{items}</ul>;
  })}</div>;
}

/** The lines removed and added between two texts; each says which in words, not by colour alone. */
export function PolicyChanges({ title, before, after }: { title: string; before: string; after: string }) {
  const t = useTranslations("routines.policy");
  const changes = useMemo(() => changedLines(before, after), [before, after]);
  return <section className="policy-changes" aria-label={title}>
    <h3>{title}</h3>
    {changes === null ? <p className="text-muted">{t("tooLong")}</p>
      : changes.every((c) => c.kind === "same") ? <p className="text-muted">{t("noChanges")}</p>
      : <ul>{changes.map((c, i) => c.kind === "same" ? <li key={i} className="text-sm text-muted">{t("same", { count: c.count })}</li>
        : <li key={i} data-change={c.kind}><span className="policy-change-kind">{t(c.kind)}</span>{c.kind === "added" ? <ins>{c.text}</ins> : <del>{c.text}</del>}</li>)}</ul>}
  </section>;
}
