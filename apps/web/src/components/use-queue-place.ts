import { useCallback, useState } from "react";
import { type Held, isHeld } from "@/lib/queue";
import type { Tab } from "./console-shell";
import type { Opened } from "./queue-place";
import type { Attention } from "./readiness";

/** `at`: the page the task opened (`addressOf`). */
type Place = { org: string; section: string; tab: Tab; held: (Held & { at: string }) | null };
/** `from`: the page the link was followed on. */
type Going = Place & { from: string; at: string };

const RECORD = ["id", "framework", "measure", "task"];

/** A page and the record it shows, for comparing two of them. */
export const addressOf = (pathname: string, params: { get: (name: string) => string | null }) => [pathname, ...RECORD.map((name) => params.get(name) ?? "")].join("\n");

/** Whether both are the same page, about different records. A page with no record is about none. */
function anotherRecord(a: string, b: string): boolean {
  const [[page, ...one], [other, ...two]] = [a.split("\n"), b.split("\n")];
  return page === other && one.some((value, i) => value !== "" && two[i] !== "" && value !== two[i]);
}

/**
 * Where a person is in the menu (queue spec): the tab that holds their page, unless they chose another
 * one there, or came from the queue. Both end when they change section, and the task also when the page
 * shows another record. Kept in memory only: a reload or a shared link shows the page as anybody finds it.
 */
export function useQueuePlace(org: string, section: string, address: string, holds: Tab, items: Attention[]) {
  // `going`: a task whose page has not arrived. Until then the menu and the bar stay as they are.
  const [said, setSaid] = useState<{ here: Place | null; going: Going | null }>({ here: null, going: null });
  let { here, going } = said;
  if (going && going.org === org && going.at === address) [here, going] = [going, null];
  else {
    if (going && going.from !== address) going = null; // they went somewhere else instead
    if (here && (here.org !== org || here.section !== section)) here = null;
    if (here?.held && anotherRecord(here.held.at, address)) here = { ...here, held: null };
  }
  // The place of the task while it waits: when it is done, the one that takes its place comes next.
  const at = here?.held ? items.findIndex((i) => isHeld(i, here!.held!)) : -1;
  if (here?.held && at >= 0 && at !== here.held.index) here = { ...here, held: { ...here.held, index: at } };
  if (here !== said.here || going !== said.going) setSaid({ here, going });

  /** Looking at another tab leaves the task open. */
  const choose = useCallback((tab: Tab) => setSaid((s) => ({ here: { org, section, held: s.here?.held ?? null, tab }, going: null })), [org, section]);
  const open = useCallback((opened: Opened, target: { section: string; at: string }) => {
    const index = items.findIndex((i) => i.key === opened.key);
    if (index >= 0) setSaid((s) => ({ here: s.here, going: { org, from: address, ...target, tab: "queue", held: { key: opened.key, covers: items[index]!.covers, index, at: target.at } } }));
  }, [org, address, items]);
  return { tab: here?.tab ?? holds, held: here?.held ?? null, choose, open };
}
