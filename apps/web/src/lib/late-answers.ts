import { type Query, notifyManager, useQueryClient } from "@tanstack/react-query";
import { createContext, useCallback, useContext, useEffect, useState, useSyncExternalStore } from "react";

const LONGEST_WAIT = 5000;

/** A value that goes back to `first` as soon as `key` changes, also to a key it had before. */
function useSince<T>(key: string, first: T): [T, (now: T) => void] {
  const [held, setHeld] = useState({ key, value: first });
  if (held.key !== key) setHeld({ key, value: first });
  const set = useCallback((value: T) => setHeld((h) => (h.key === key ? { key, value } : h)), [key]);
  return [held.key === key ? held.value : first, set];
}

/**
 * Whether the longest wait for something secondary is over. What would move the page is waited for
 * (issue 700), but not for ever: better a page that moves than none. The wait starts again when `key` changes.
 */
export function useWaitOver(key: string): boolean {
  const [over, setOver] = useSince(key, false);
  useEffect(() => {
    const timer = setTimeout(() => setOver(true), LONGEST_WAIT);
    return () => clearTimeout(timer);
  }, [key, setOver]);
  return over;
}

/** For what the menu and the top bar ask for: the page does not wait for it, unless it asks for it too. */
export const FOR_FRAME = { meta: { frame: true } };

/** The same, for the queue: what it asks for again after anything is saved (queue spec). */
export const FOR_QUEUE = { meta: { frame: true, queue: true } };

/** Asked for by the page and never answered yet; one that waits for the connection counts too. */
const unanswered = (q: Query) => q.state.data === undefined && q.state.fetchStatus !== "idle" && q.observers.some((o) => !o.options.meta?.frame);

/**
 * Where a page is: `opening` until its own effects have said what it asks for, `waiting` while some
 * of it has not answered, `shown` after that or after the longest wait. A panel that answers late
 * pushes down the buttons below it, and a click under way misses (issue 723). Once shown it stays so
 * for the same `key`: a filter, a refresh or a panel opened later hides nothing.
 */
export function usePagePhase(key: string): "opening" | "waiting" | "shown" {
  const cache = useQueryClient().getQueryCache();
  const subscribe = useCallback((changed: () => void) => cache.subscribe(notifyManager.batchCalls(changed)), [cache]);
  const asking = useSyncExternalStore(subscribe, () => cache.getAll().some(unanswered), () => false);
  const waitOver = useWaitOver(key);
  const [phase, setPhase] = useSince<"opening" | "waiting" | "shown">(key, "opening");
  useEffect(() => {
    if (phase === "shown") return;
    // After the page's own effects: what an answer makes it ask for next is counted too.
    const timer = setTimeout(() => setPhase(cache.getAll().some(unanswered) ? "waiting" : "shown"));
    return () => clearTimeout(timer);
  }, [cache, asking, phase, setPhase]);
  return waitOver ? "shown" : phase;
}

const PageShown = createContext(true);
export const PageShownProvider = PageShown.Provider;

/** For what opens or takes the focus on arrival, from a link: it does so once the page is shown. */
export const usePageShown = () => useContext(PageShown);
