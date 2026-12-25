import { type RefObject, useEffect } from "react";

/** Paper cannot be pressed: the disclosure opens while printing and goes back to how it was (ui-polish spec). */
export function useOpenToPrint(details: RefObject<HTMLDetailsElement | null>, enabled = true) {
  useEffect(() => {
    const node = details.current;
    if (!enabled || !node) return;
    let wasOpen = node.open;
    const before = () => { wasOpen = node.open; node.open = true; };
    const after = () => { node.open = wasOpen; };
    window.addEventListener("beforeprint", before);
    window.addEventListener("afterprint", after);
    return () => { window.removeEventListener("beforeprint", before); window.removeEventListener("afterprint", after); };
  }, [details, enabled]);
}
