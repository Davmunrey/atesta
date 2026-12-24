/**
 * What a person brings back from Slack or Teams to /app/chat (chat-notices spec).
 *
 * - A link of a message carries a sealed value in the fragment, so no server logs it. It moves to
 *   sessionStorage for the sign-in round trip and leaves the address bar at once, as an
 *   invitation's token does (`invite.ts`).
 * - Slack comes back with a code. The organization it was asked for waits in sessionStorage.
 */
export const CHAT_LINK_KEY = "atesta_chat_link:v1";
export const CHAT_ORG_KEY = "atesta_chat_org:v1";

export type ChatReturn =
  | { from: "link"; link: string }
  | { from: "slack"; orgId: string; code: string; state: string }
  | { from: "slack-declined"; orgId: string | null }
  | { from: "nowhere" };

function read(key: string): string | null {
  try {
    return window.sessionStorage.getItem(key);
  } catch {
    return null;
  }
}

function write(key: string, value: string): void {
  try {
    window.sessionStorage.setItem(key, value);
  } catch {
    // Storage disabled: a link still works for this page view.
  }
}

/** Takes the link out of the address bar. Called before the sign-in redirect, which drops it. */
export function keepChatLink(): string | null {
  const link = new URLSearchParams(window.location.hash.slice(1)).get("link");
  if (window.location.pathname.replace(/\/$/, "") !== "/app/chat" || !link) return null;
  window.history.replaceState(null, "", window.location.pathname);
  write(CHAT_LINK_KEY, link);
  return link;
}

export const rememberSlackOrg = (orgId: string): void => write(CHAT_ORG_KEY, orgId);

export function readChatReturn(): ChatReturn {
  const query = new URLSearchParams(window.location.search);
  const code = query.get("code");
  const state = query.get("state");
  if (state) {
    const orgId = read(CHAT_ORG_KEY);
    if (query.get("error")) return { from: "slack-declined", orgId };
    return code && orgId ? { from: "slack", orgId, code, state } : { from: "nowhere" };
  }
  const link = keepChatLink() ?? read(CHAT_LINK_KEY);
  return link ? { from: "link", link } : { from: "nowhere" };
}

export function forgetChatReturn(): void {
  window.history.replaceState(null, "", window.location.pathname);
  try {
    window.sessionStorage.removeItem(CHAT_LINK_KEY);
    window.sessionStorage.removeItem(CHAT_ORG_KEY);
  } catch {
    // Nothing stored.
  }
}
