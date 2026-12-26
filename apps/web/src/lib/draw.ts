import { sha256Hex } from "@/lib/verifiable-copy";

export const groupOf = (code: string) => code.slice(0, Math.max(code.lastIndexOf("."), 0)) || code;

/** The same draw as the server's (`atesta_core.rehearsal.draw`): one of each group first, then the rest, in the order
 *  that the seed gives. A test on each side holds the same example, so a sample drawn there can be repeated here. */
export async function draw(codes: string[], size: number, seed: string): Promise<string[]> {
  const place = new Map(await Promise.all([...new Set(codes)].map(async (code) => [code, await sha256Hex(new TextEncoder().encode(`${seed}\n${code}`))] as const)));
  const order = [...place].sort(([, a], [, b]) => (a < b ? -1 : 1)).map(([code]) => code);
  const groups = new Set<string>();
  const first = order.filter((code) => !groups.has(groupOf(code)) && groups.add(groupOf(code)));
  return [...first, ...order.filter((code) => !first.includes(code))].slice(0, size);
}

/** Sixteen hexadecimal digits from the browser's own random source. */
export const newSeed = () => Array.from(crypto.getRandomValues(new Uint8Array(8)), (b) => b.toString(16).padStart(2, "0")).join("");
