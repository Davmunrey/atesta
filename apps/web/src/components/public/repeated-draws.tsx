"use client";

import { useTranslations } from "next-intl";
import { useEffect, useId, useMemo, useState } from "react";
import type { Dossier } from "@/lib/api/dossier";
import { draw } from "@/lib/draw";
import { Badge } from "@atesta/ui/badge";

/** The auditor's drawn samples, drawn again here from their seed (verifiable-dossier spec, issue 825): whoever checks the
 *  copy need not believe that they were not picked. */
export function RepeatedDraws({ samples }: { samples: Dossier["samples"] }) {
  const t = useTranslations("verify.draws");
  const id = useId();
  const drawn = useMemo(() => samples.filter((s) => s.seed !== null), [samples]);
  const [same, setSame] = useState<Map<string, boolean>>(new Map());
  useEffect(() => {
    let current = true;
    void Promise.all(drawn.map(async (s) => {
      const again = await draw(s.population, s.measures.length, s.seed!);
      return [s.id, [...again].sort().join() === s.measures.map((m) => m.code).sort().join()] as const;
    })).then((all) => { if (current) setSame(new Map(all)); });
    return () => { current = false; };
  }, [drawn]);
  if (drawn.length === 0) return null;
  return <section className="verify-documents screen-only" aria-labelledby={id}>
    <h2 id={id}>{t("title")}</h2>
    <p>{t("help")}</p>
    <div role="status">{drawn.filter((s) => same.has(s.id)).map((s) => <div key={s.id}>
      <Badge severity={same.get(s.id) ? "done" : "overdue"}>{t(same.get(s.id) ? "same" : "other")}</Badge>
      <p className="wrap-anywhere">{t(same.get(s.id) ? "sameBody" : "otherBody", { title: s.title })} <span className="text-sm text-muted">{t("seed")}: <code>{s.seed}</code></span></p></div>)}</div>
  </section>;
}
