import { useSyncExternalStore } from "react";
import type { AssessmentInput } from "@/lib/api/register-hooks";

/** Name in the tab's storage; the cookies page states it. */
export const DRAFTS_KEY = "atesta_measure_drafts:v1";

/** Which measure: `user` is who typed it, and nobody else reads it. */
export type DraftOf = { user: string; orgId: string; frameworkKey: string; code: string };
/** `base`: when the assessment it began from was recorded, null for a first one. */
export type MeasureDraft = { form: AssessmentInput; chosen: boolean; base: string | null };
type Stored = { user: string; drafts: Record<string, MeasureDraft> };

const idOf = (d: DraftOf) => JSON.stringify([d.orgId, d.frameworkKey, d.code]);
const listeners = new Set<() => void>();
let parsed: { raw: string | null; stored: Stored | null } = { raw: null, stored: null }; // every row asks, one parse

function stored(): Stored | null {
  let raw: string | null;
  try { raw = window.sessionStorage.getItem(DRAFTS_KEY); } catch { return null; }
  if (raw !== parsed.raw) {
    let value: Stored | null = null;
    try { value = JSON.parse(raw ?? "null") as Stored | null; } catch { /* not ours */ }
    parsed = { raw, stored: value?.drafts ? value : null };
  }
  return parsed.stored;
}

/** Without storage (disabled, full) the form still works; it only forgets on leaving. */
function store(next: Stored | null) {
  try {
    if (next && Object.keys(next.drafts).length > 0) window.sessionStorage.setItem(DRAFTS_KEY, JSON.stringify(next));
    else window.sessionStorage.removeItem(DRAFTS_KEY);
  } catch { /* see above */ }
  listeners.forEach((tell) => tell());
}

export function readDraft(of: DraftOf): MeasureDraft | null {
  const all = stored();
  return of.user && all?.user === of.user ? all.drafts[idOf(of)] ?? null : null;
}

/** Keeps what is typed in a measure (requirement-register spec, issue 671), or forgets it with null. */
export function keepDraft(of: DraftOf, draft: MeasureDraft | null) {
  if (!of.user) return;
  const all = stored();
  const drafts = all?.user === of.user ? { ...all.drafts } : {};
  if (draft) drafts[idOf(of)] = draft; else delete drafts[idOf(of)];
  store({ user: of.user, drafts });
}

export const forgetDrafts = () => store(null);

const SIGN_OUT = "atesta_sign_out";
/** Signing out leaves nothing behind, in this tab or in the others: each has its own storage. */
export function signOutDrafts() {
  forgetDrafts();
  const channel = new BroadcastChannel(SIGN_OUT);
  channel.postMessage(null);
  channel.close();
}
export function forgetOnSignOut(): () => void {
  const channel = new BroadcastChannel(SIGN_OUT);
  channel.onmessage = forgetDrafts;
  return () => channel.close();
}

/** Another person on the same tab starts with none of the last one's. */
export function keepDraftsOf(user: string) {
  const all = stored();
  if (all && all.user !== user) forgetDrafts();
}

const subscribe = (tell: () => void) => { listeners.add(tell); return () => { listeners.delete(tell); }; };
export const useHasDraft = (of: DraftOf) => useSyncExternalStore(subscribe, () => readDraft(of) !== null, () => false);
