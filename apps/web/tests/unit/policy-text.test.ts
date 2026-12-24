import { describe, expect, it } from "vitest";
import { changedLines, fillGaps, nextVersion, parsePolicy } from "@/lib/policy-text";

describe("parsePolicy", () => {
  it("reads headings, lists, steps, bold, gaps and paragraphs", () => {
    expect(parsePolicy("# Uno\n\nHola **mundo**\nsigue\n\n- a\n- [[Quién]]\n\n3. c\n4) d\n### Tres")).toEqual([
      { kind: "heading", level: 1, content: [{ kind: "text", text: "Uno" }] },
      { kind: "paragraph", content: [{ kind: "text", text: "Hola " }, { kind: "bold", text: "mundo" }, { kind: "text", text: "\nsigue" }] },
      { kind: "bullets", items: [[{ kind: "text", text: "a" }], [{ kind: "gap", text: "Quién" }]] },
      { kind: "steps", start: 3, items: [[{ kind: "text", text: "c" }], [{ kind: "text", text: "d" }]] },
      { kind: "heading", level: 3, content: [{ kind: "text", text: "Tres" }] },
    ]);
  });
  it("keeps HTML and links as text, and separate lists apart", () => {
    expect(parsePolicy("<script>x</script> [a](https://e.test)")).toEqual([{ kind: "paragraph", content: [{ kind: "text", text: "<script>x</script> [a](https://e.test)" }] }]);
    expect(parsePolicy("- a\n\n- b")).toHaveLength(2);
    expect(parsePolicy("**ver [[X]]**")).toEqual([{ kind: "paragraph", content: [{ kind: "text", text: "ver " }, { kind: "gap", text: "X" }] }]);
    expect(parsePolicy("")).toEqual([]);
  });
});

it("fills every occurrence of a gap, literally, and leaves the empty ones", () => {
  expect(fillGaps("[[A]], [[ A ]] y [[B]] y [[constructor]]", { A: " $& Ana ", B: "  " })).toBe("$& Ana, $& Ana y [[B]] y [[constructor]]");
});

it("proposes the next version", () => {
  expect(nextVersion([])).toBe("1.0");
  expect(nextVersion(["1.9", "1.10", "borrador"])).toBe("1.11");
  expect(nextVersion(["2.0", "1.4"])).toBe("2.1");
  expect(nextVersion(["2026-A"])).toBe("");
});

describe("changedLines", () => {
  it("lists what was removed and added, with the unchanged lines counted", () => {
    expect(changedLines("a\n\nb\nc\nd\n", "a\nB\nc\nd\ne\n")).toEqual([
      { kind: "same", count: 1 }, { kind: "removed", text: "b" }, { kind: "added", text: "B" }, { kind: "same", count: 2 }, { kind: "added", text: "e" },
    ]);
    expect(changedLines("a\nb", "a\n\nb\n")).toEqual([{ kind: "same", count: 2 }]);
    expect(changedLines("", "x")).toEqual([{ kind: "added", text: "x" }]);
  });
  it("gives up on texts too long to compare, and not on a long text with one change", () => {
    const long = (mark: string) => Array.from({ length: 3000 }, (_, i) => `${mark}${i}`).join("\n");
    expect(changedLines(long("a"), long("b"))).toBeNull();
    expect(changedLines(long("a"), `${long("a")}\nz`)).toEqual([{ kind: "same", count: 3000 }, { kind: "added", text: "z" }]);
  });
});
