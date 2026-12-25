/** This tab's storage; without it (disabled, full) the page still works, it only forgets on reload. */
export const tab = {
  read(key: string): string | null {
    try { return window.sessionStorage.getItem(key); } catch { return null; }
  },
  write(key: string, value: string | null) {
    try {
      if (value === null) window.sessionStorage.removeItem(key); else window.sessionStorage.setItem(key, value);
    } catch { /* see above */ }
  },
};

/** The token of a link for somebody without an account. It arrives in the fragment (never sent to a
 *  server), leaves the address bar at once and stays only in this tab, under `key`. */
export function captureLinkToken(key: string): string | null {
  const token = new URLSearchParams(window.location.hash.slice(1)).get("token");
  if (!token) return tab.read(key);
  window.history.replaceState(null, "", window.location.pathname + window.location.search);
  tab.write(key, token);
  return token;
}
