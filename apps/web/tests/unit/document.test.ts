import { expect, it } from "vitest";
import { type DocumentFile, fileName } from "@/lib/document";
import { localDay } from "@/lib/document/dates";
import { docx, sheetNames, xlsx } from "@/lib/document/ooxml";
import { csv, markdown } from "@/lib/document/text";

/** Reads a stored zip through its central directory, as Office does. */
function unzip(bytes: Uint8Array<ArrayBuffer>): Map<string, string> {
  const view = new DataView(bytes.buffer);
  const end = bytes.length - 22;
  expect(view.getUint32(end, true)).toBe(0x06054b50);
  const text = (from: number, length: number) => new TextDecoder().decode(bytes.subarray(from, from + length));
  const files = new Map<string, string>();
  let at = view.getUint32(end + 16, true);
  for (let i = 0; i < view.getUint16(end + 10, true); i++) {
    expect(view.getUint32(at, true)).toBe(0x02014b50);
    const size = view.getUint32(at + 24, true), name = view.getUint16(at + 28, true), local = view.getUint32(at + 42, true);
    expect(view.getUint32(local, true)).toBe(0x04034b50);
    files.set(text(at + 46, name), text(local + 30 + view.getUint16(local + 26, true) + view.getUint16(local + 28, true), size));
    at += 46 + name;
  }
  return files;
}

const hostile = "=HYPERLINK(\"http://x\") <b>&amp;</b> | [a](b)\n# no\u0000 \uD800 ñ";
const table = { name: "Datos: uno/dos", columns: ["Código", "Texto", "Fecha", "Total"], rows: [["a.1", hostile, { date: "2026-12-24" }, 3], ["a.2", null, null, 0]] };
const doc: DocumentFile = {
  name: "Informe de Señales", stamp: "2026-12-24", title: "Título & más", subtitle: "Equipo", notice: "No es una certificación.", notes: ["Estado actual."], lang: "es",
  blocks: [{ kind: "heading", level: 1, text: "Uno" }, { kind: "text", text: hostile }, { kind: "facts", items: [["Medidas", 73]] }, { kind: "list", items: ["1. uno", "- dos", { text: "tres", link: "https://x.test/run_1/<a>" }] },
    { kind: "table", table }, { kind: "signature", labels: ["Nombre"] }],
  sheets: [table, { ...table, rows: [] }], flat: table,
};

it("writes a Word document with real headings, a repeated table header and inert text (#635)", () => {
  const files = unzip(docx(doc));
  const body = files.get("word/document.xml")!;
  expect(body).toContain('<w:pStyle w:val="Heading1"/>');
  expect(body).toContain("<w:tblHeader/>");
  expect(body).toContain("&lt;b&gt;&amp;amp;&lt;/b&gt;");
  expect(body).not.toMatch(/[\u0000\uD800]/);
  for (const [name, content] of files) expect(content.startsWith("<?xml"), name).toBe(true);
  // Every part a relationship names is in the file.
  for (const [, target] of files.get("word/_rels/document.xml.rels")!.matchAll(/Target="([^"]+)"/g)) expect(files.has(`word/${target}`), target).toBe(true);
});

it("writes one filterable sheet per table, with dates and numbers as such and no formula (#635)", () => {
  const files = unzip(xlsx(doc));
  const sheet = files.get("xl/worksheets/sheet2.xml")!;
  expect(sheet).toContain('<c r="C2" s="2"><v>46380</v></c>'); // 2026-12-24
  expect(sheet).toContain('<c r="D2"><v>3</v></c>');
  expect(sheet).toContain('<c r="D3"><v>0</v></c>');
  expect(sheet).toContain('state="frozen"');
  expect(sheet).toContain('<autoFilter ref="A1:D3"/>');
  expect(sheet).not.toContain("<f>");
  expect(files.get("xl/workbook.xml")).toContain('name="Datos  uno dos (2)"');
});

it("keeps a cell within Excel's limit", () => {
  const long = unzip(xlsx({ ...doc, sheets: [{ ...table, rows: [["x".repeat(40_000)]] }] })).get("xl/worksheets/sheet2.xml")!;
  expect(/x{1000,}/.exec(long)![0]).toHaveLength(32_767);
});

it("names sheets as Excel allows", () => {
  expect(sheetNames(["A".repeat(40), "A".repeat(40), "a/b", "", "'x'"])).toEqual(["A".repeat(31), `${"A".repeat(27)} (2)`, "a b", "—", "x"]);
});

it("writes Markdown in which what a person typed stays text (#635)", () => {
  const text = markdown(doc);
  expect(text).toContain("# Título & más\n\nEquipo\n\n> No es una certificación.\n\n## Uno");
  expect(text).toContain("\\<b\\>\\&amp;\\</b\\> \\| \\[a\\](b)  \n\\# no");
  expect(text).toContain("- 1\\. uno\n- \\- dos\n- tres  \n  <https://x.test/run_1/%3Ca%3E>");
  expect(text).toContain("| a.2 |  |  | 0 |");
  expect(text.split("\n").filter((l) => l.startsWith("| "))).toHaveLength(4);
});

it("writes a CSV a spreadsheet opens with its accents and no formula (#635)", () => {
  const text = csv(doc);
  expect(text.startsWith("\uFEFF# Título & más\r\n# Equipo\r\n# No es una certificación.\r\n# Estado actual.\r\nCódigo,Texto,Fecha,Total\r\n")).toBe(true);
  expect(text).toContain("a.1,\"'=HYPERLINK(\"\"http://x\"\")");
  expect(text).toContain("2026-12-24,3\r\n");
});

it("gives a file name every system takes", () => {
  expect(fileName({ name: "Dossier · ENS RD 311/2022 ñ", stamp: "2026-12-24" }, "docx")).toBe("dossier-ens-rd-311-2022-n-2026-12-24.docx");
  expect(fileName({ name: "x ".repeat(90), stamp: "2026-12-24" }, "csv")).toMatch(/^(x-){49}x-2026-12-24\.csv$/);
});

it("puts a moment on the reader's day, as the page does (#635)", () => {
  expect(localDay("2026-11-22T23:30:00Z", "Europe/Madrid")).toBe("2026-11-23");
  expect(localDay("2026-11-22T23:30:00Z", "UTC")).toBe("2026-11-22");
});
