// @vitest-environment node
import { readFileSync, readdirSync, statSync } from "node:fs";
import { join } from "node:path";
import { describe, expect, it } from "vitest";
import { messageKey } from "@atesta/ui/api-error";
import codes from "../../../operator/contract/error-codes.json";
import { MESSAGES } from "@/lib/messages";
import en from "../../messages/en.json";

/** Every portal string is in the messages (english-only spec; operator-portal spec, "Strings"). */
function leaves(tree: object, prefix = ""): [string, string][] {
  return Object.entries(tree).flatMap(([key, value]) => {
    const path = prefix ? `${prefix}.${key}` : key;
    return value !== null && typeof value === "object" ? leaves(value as object, path) : [[path, String(value)] as [string, string]];
  });
}
function sources(dir: string): string[] {
  return readdirSync(dir).flatMap((name) => {
    const path = join(dir, name);
    return statSync(path).isDirectory() ? sources(path) : path.endsWith(".tsx") ? [path] : [];
  });
}

describe("portal messages", () => {
  it("hold no empty text", () => {
    for (const [key, text] of leaves(en)) expect(text.trim(), key).not.toBe("");
  });

  it("give every operator API error code a text, and nothing else under errors", () => {
    expect(leaves(MESSAGES.errors).map(([k]) => k).sort()).toEqual([...codes, "network", "unconfirmed", "unknown"].sort());
    for (const code of codes) expect(messageKey(code, MESSAGES)).toBe(`errors.${code}`);
  });

  it("take the operator.* texts from the API's contract, never a copy", () => {
    expect(JSON.stringify(en)).not.toContain("\"operator\":");
  });

  it("use ICU plurals for counts", () => {
    const counted = leaves(en).filter(([, v]) => /\{(count|total|rows|members)\}/.test(v) && !v.includes(", plural,"));
    expect(counted.map(([k]) => k)).toEqual([]);
  });

  it("no component writes user-facing text inline", () => {
    const offenders = sources(join(import.meta.dirname, "../../src")).flatMap((file) => {
      const code = readFileSync(file, "utf8").replace(/\{\/\*[\s\S]*?\*\/\}/g, "");
      const text = [...code.matchAll(/>([^<>{}()?:=&|;`]*[A-Za-zÀ-ÿ]{2,}[^<>{}()?:=&|;`]*)</g)].map((m) => m[1]!.trim());
      const attrs = [...code.matchAll(/\b(aria-label|title|placeholder|alt)="([^"]*[A-Za-zÀ-ÿ]{2,}[^"]*)"/g)].map((m) => m[2]!);
      return [...text, ...attrs].filter(Boolean).map((t) => `${file}: ${t}`);
    });
    expect(offenders).toEqual([]);
  });
});
