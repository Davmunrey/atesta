import { useEffect, useState } from "react";

const LONGEST_WAIT = 5000;

/**
 * Whether the longest wait for something secondary is over. What would move the page is waited for
 * (issue 700), but not for ever: better a page that moves than none. The wait starts again when `key` changes.
 */
export function useWaitOver(key: string): boolean {
  const [over, setOver] = useState<string | null>(null);
  useEffect(() => {
    const timer = setTimeout(() => setOver(key), LONGEST_WAIT);
    return () => clearTimeout(timer);
  }, [key]);
  return over === key;
}
