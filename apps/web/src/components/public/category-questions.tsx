"use client";

import { useTranslations } from "next-intl";
import { type ReactNode, useEffect, useRef, useState } from "react";
import { CategoryFlow } from "@/components/assistant/flows";
import { categoryFor, loadIndex } from "@/lib/assistant/flows";
import type { FlowData, Index } from "@/lib/assistant/types";
import { fromFragment } from "@/lib/diagnosis";

type Load = { kind: "loading" } | { kind: "ready"; index: Index; initial: Record<string, string> | null } | { kind: "error" };
export type Answers = { picked: Record<string, string>; category: string | null; flow: NonNullable<FlowData["valuation"]> };

/** The assistant's own category flow, inline (A3, issue 377): same static index, same citations.
 *  A failed load leaves the rest of the page usable. `onRestored` turns on
 *  reading complete answers from the address (A7), and is told when there were some. */
export function CategoryQuestions({ onAnswers, onRestored, after }: { onAnswers?: (answers: Answers) => void; onRestored?: (answers: Answers) => void; after?: ReactNode }) {
  const t = useTranslations("ens.chooser");
  const [state, setState] = useState<Load>({ kind: "loading" });
  const [status, setStatus] = useState("");
  const restored = useRef(onRestored);
  useEffect(() => {
    let live = true;
    loadIndex().then((index) => {
      if (!live) return;
      const flow = index.flows.valuation;
      const initial = restored.current && flow ? fromFragment(window.location.hash, flow.steps.map((s) => s.key), Object.keys(flow.categoryByLevel)) : null;
      setState({ kind: "ready", index, initial });
      // Read once: left in the address, a reload would bring back answers changed since.
      if (initial) window.history.replaceState(null, "", window.location.pathname + window.location.search);
      if (initial && flow) restored.current?.({ picked: initial, category: categoryFor(flow, initial), flow });
    }, () => live && setState({ kind: "error" }));
    return () => { live = false; };
  }, []);
  return <div className="assistant-body ens-flow">
    {state.kind === "ready" ? <CategoryFlow index={state.index} initial={state.initial} announce={setStatus} onAnswers={onAnswers} after={after} />
      : state.kind === "error" ? <p role="alert">{t("error")}</p>
        : <p className="text-muted">{t("loading")}</p>}
    <p className="sr-only" role="status">{status}</p>
  </div>;
}
