import { useEffect, useState } from "react";
import { useWaitOver } from "./late-answers";

/**
 * Whether the console's typeface has arrived, or will not. Line lengths are set in characters of the
 * typeface, so its substitute wraps text at other places and everything below moves when it is
 * replaced (issue 700).
 */
export function useTypefaceReady(): boolean {
  const [ready, setReady] = useState<boolean>(() => typeof document !== "undefined" && !document.fonts);
  const waitOver = useWaitOver("typeface");
  useEffect(() => {
    if (!document.fonts) return;
    let current = true;
    const done = () => { if (current) setReady(true); };
    const family = getComputedStyle(document.documentElement).getPropertyValue("--font-plex-sans") || "sans-serif";
    document.fonts.load(`1rem ${family}`).then(done, done);
    return () => { current = false; };
  }, []);
  return ready || waitOver;
}
