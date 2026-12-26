import { useEffect, useRef } from "react";

/** Asks before what the page holds and nothing has saved is lost: closing the tab, or following a link inside the app. */
export function useKeepWriting(dirty: boolean, question: string) {
  useEffect(() => {
    if (!dirty) return;
    const unload = (e: BeforeUnloadEvent) => e.preventDefault();
    const click = (e: MouseEvent) => {
      const link = e.target instanceof Element ? e.target.closest("a[href]") : null;
      if (!link || link.getAttribute("target") === "_blank" || e.ctrlKey || e.metaKey || e.shiftKey) return;
      if (!window.confirm(question)) { e.preventDefault(); e.stopPropagation(); }
    };
    window.addEventListener("beforeunload", unload);
    document.addEventListener("click", click, true);
    return () => { window.removeEventListener("beforeunload", unload); document.removeEventListener("click", click, true); };
  }, [dirty, question]);
}

/** The same question for the browser's Back button, which fires neither of the above inside the app. An entry of
 *  this page is put on top of the history, so Back lands on the page itself, and goes on from there when it may. */
export function useKeepOnBack(dirty: boolean, question: string) {
  const now = useRef({ dirty, question });
  const placed = useRef(false);
  useEffect(() => {
    now.current = { dirty, question };
    if (dirty && !placed.current) { window.history.pushState(window.history.state, ""); placed.current = true; }
  }, [dirty, question]);
  useEffect(() => {
    const back = () => {
      if (!placed.current) return;
      placed.current = now.current.dirty && !window.confirm(now.current.question);
      if (placed.current) window.history.pushState(window.history.state, "");
      else window.history.back();
    };
    window.addEventListener("popstate", back);
    return () => window.removeEventListener("popstate", back);
  }, []);
}
