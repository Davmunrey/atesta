import type { components } from "./api/schema";

type Framework = components["schemas"]["FrameworkOut"];
/** `levels` null is every level. `narrowed` marks a framework that stays with fewer levels. */
export type FrameworkChange = { key: string; name: string; levels: string[] | null; kind: "whole" | "widened" | "narrowed" };

/** What a plan and its add-ons grant together: the widest levels win. */
function union(grants: Framework[][]): Map<string, Framework> {
  const all = new Map<string, Framework>();
  for (const grant of grants.flat()) {
    const seen = all.get(grant.key);
    const levels = !seen ? grant.levels : seen.levels === null || grant.levels === null ? null : [...new Set([...seen.levels, ...grant.levels])].sort();
    all.set(grant.key, { ...grant, levels });
  }
  return all;
}

const covers = (a: string[] | null, b: string[] | null) => a === null || (b !== null && b.every((level) => a.includes(level)));

/** Frameworks gained and lost between two sets of grants, for the plan editor's preview (issue 495). */
export function frameworkChanges(before: Framework[][], after: Framework[][]): { gained: FrameworkChange[]; lost: FrameworkChange[] } {
  const [old, next] = [union(before), union(after)];
  const gained: FrameworkChange[] = [];
  const lost: FrameworkChange[] = [];
  for (const f of next.values()) {
    const had = old.get(f.key);
    if (!had) gained.push({ ...f, kind: "whole" });
    else if (!covers(had.levels, f.levels)) gained.push({ ...f, kind: "widened" });
  }
  for (const f of old.values()) {
    const has = next.get(f.key);
    if (!has) lost.push({ ...f, kind: "whole" });
    else if (!covers(has.levels, f.levels)) lost.push({ ...f, levels: has.levels, kind: "narrowed" });
  }
  return { gained, lost };
}
