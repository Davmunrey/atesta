import { type MouseEvent, type ReactNode, createContext, useContext } from "react";

/** What a link of the queue tells the shell when it is followed: which task it is, and where it goes. */
export type Opened = { key: string; href: string };

/** `next`: the task to go on with, once the one that was opened has left the queue. */
type FromQueue = { /** `again`: the framework on the screen is read anew. */ open: (opened: Opened, again: boolean) => void; next: (Opened & { text: ReactNode }) | null; /** Goes up when a task opens the framework page that is already on the screen. */ visit: number };
const FromQueue = createContext<FromQueue>({ open: () => {}, next: null, visit: 0 });
export const FromQueueProvider = FromQueue.Provider;

/** For a panel over the page, which hides the bar at its foot. */
export const useNextTask = () => useContext(FromQueue).next;

/** A framework reads on arrival, from the end of its address, what the task is about: a new visit reads it again. */
export const useVisit = () => useContext(FromQueue).visit;

/** Whether a task is about the framework on the screen, seen another way. */
const staysOn = (to: URL) => to.pathname === "/app/framework" && to.pathname + to.search === window.location.pathname + window.location.search;

/** What a new page does by itself: it is read from its start. */
function toTop() {
  window.scrollTo(0, 0);
  document.getElementById("main-content")?.focus({ preventScroll: true });
}

/** For the `onClick` of a link to a task: its page then offers the next one (queue spec). A link opened in
 *  another tab leaves this one where it is, so it says nothing. */
export function useOpenFromQueue() {
  const { open } = useContext(FromQueue);
  return (opened: Opened) => (e: MouseEvent) => {
    if (e.metaKey || e.ctrlKey || e.shiftKey || e.altKey) return;
    const to = new URL(opened.href, window.location.href);
    // Another part of the framework on the screen: the address first, so that the new visit finds it. The very
    // same address is no new visit, which would take away what somebody is writing.
    const again = staysOn(to) && to.hash !== window.location.hash;
    if (again) window.history.pushState(null, "", opened.href);
    if (staysOn(to) && !to.hash) toTop();
    if (again || (staysOn(to) && !to.hash)) e.preventDefault();
    open(opened, again);
  };
}
