import { expect, it } from "vitest";
import en from "../../messages/en.json";
import outgoing from "../../messages/outgoing-es.json";

function leaves(tree: object, prefix = ""): Map<string, unknown> {
  const out = new Map<string, unknown>();
  for (const [key, value] of Object.entries(tree)) {
    const path = prefix ? `${prefix}.${key}` : key;
    if (value !== null && typeof value === "object") {
      for (const [k, v] of leaves(value as object, path)) out.set(k, v);
    } else {
      out.set(path, value);
    }
  }
  return out;
}

it("the Spanish of what leaves Grulla says what the English says, with the same values", () => {
  const values = (text: unknown) => [...String(text).matchAll(/\{(\w+)[,}]/g)].map((m) => m[1]!).sort();
  const english = leaves(en);
  for (const [key, value] of leaves(outgoing)) {
    expect(english.has(key), key).toBe(true);
    expect([...new Set(values(value))], key).toEqual([...new Set(values(english.get(key)))]);
  }
});

it("every message is a non-empty string", () => {
  for (const [key, value] of [...leaves(en), ...leaves(outgoing)]) {
    expect(typeof value === "string" && value.trim() !== "", key).toBe(true);
  }
});

it("never says \"routines\", nor \"rutinas\", in user-facing text", () => {
  for (const [key, value] of leaves(outgoing)) expect(String(value), key).not.toMatch(/rutina/i);
  for (const [key, value] of leaves(en)) expect(String(value), key).not.toMatch(/routine/i);
});
