import type { Attention } from "@/components/readiness";

/** The arithmetic of the queue (queue spec): what is now, what is this week, and what comes after a task. */
export type When = "now" | "week" | "later";
export const WHENS: When[] = ["now", "week", "later"];

const WEEK = 7 * 86_400_000;

/** `today` as an ISO day. The order of the list already goes by these three, so grouping moves nothing. */
export function whenOf(item: Pick<Attention, "group" | "due">, today: string): When {
  if (item.group <= 1) return "now";
  return item.group === 2 || item.due <= Date.parse(`${today}T00:00:00Z`) + WEEK ? "week" : "later";
}

/** The task a person opened, with the place it had: once done it is gone, and the place says which one follows. */
export type Held = { key: string; index: number; covers?: string[] };

/** Whether this line is that task, on its own or among others alike. */
export const stands = (item: Attention, key: string | null | undefined) => key != null && (item.key === key || Boolean(item.covers?.includes(key)));

/** Whether any of what was opened still waits in this line: a line of many can also come apart. */
export const isHeld = (item: Attention, held: Held) => [held.key, ...(held.covers ?? [])].some((key) => stands(item, key));

/** What comes after the open task. After the last one, the first that is left. */
export function following(items: Attention[], held: Held): { done: boolean; next: Attention | null } {
  const at = items.findIndex((i) => isHeld(i, held));
  if (at < 0) return { done: true, next: items[held.index] ?? items[0] ?? null };
  return { done: false, next: [...items.slice(at + 1), ...items.slice(0, at)].find((i) => !isHeld(i, held)) ?? null };
}
