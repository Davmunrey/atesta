import { about, type Block, type Cell, type DocumentFile, type Table } from "./model";
import { plain } from "./text";
import { zip } from "./zip";

const HEAD = '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n';
const PACKAGE = "http://schemas.openxmlformats.org/package/2006";
const OFFICE = "http://schemas.openxmlformats.org/officeDocument/2006/relationships";
const EXCEL_CELL = 32_767;

/** Without the characters XML 1.0 forbids, half surrogate pairs included. */
// Text inside a Word or Excel part, never HTML: & < > " are all that XML text and our quoted attributes need.
// nosemgrep: javascript.audit.detect-replaceall-sanitization.detect-replaceall-sanitization
export const xml = (text: string) => text
  .replace(/[^\t\n\r\u0020-\uD7FF\uE000-\uFFFD\u{10000}-\u{10FFFF}]/gu, "")
  .replaceAll("&", "&amp;").replaceAll("<", "&lt;").replaceAll(">", "&gt;").replaceAll('"', "&quot;");

/** `rel`: what the part is to the main one. */
type Part = { path: string; type: string; rel: string; content: string };

function office(main: Part, rel: string, parts: Part[], title: string): Uint8Array<ArrayBuffer> {
  const core: Part = { path: "docProps/core.xml", type: "application/vnd.openxmlformats-package.core-properties+xml", rel: "",
    content: `<cp:coreProperties xmlns:cp="${PACKAGE}/metadata/core-properties" xmlns:dc="http://purl.org/dc/elements/1.1/"><dc:title>${xml(title)}</dc:title><dc:creator>Atesta</dc:creator></cp:coreProperties>` };
  const all = [main, ...parts, core];
  return zip([
    ["[Content_Types].xml", `${HEAD}<Types xmlns="${PACKAGE}/content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Default Extension="xml" ContentType="application/xml"/>${
      all.map((p) => `<Override PartName="/${p.path}" ContentType="${p.type}"/>`).join("")}</Types>`],
    ["_rels/.rels", relationships([[`${OFFICE}/officeDocument`, main.path], [`${PACKAGE}/relationships/metadata/core-properties`, core.path]])],
    [rel, relationships(parts.map((p) => [`${OFFICE}/${p.rel}`, p.path.replace(/^\w+\//, "")]))],
    ...all.map((p): [string, string] => [p.path, HEAD + p.content]),
  ]);
}
const relationships = (items: [type: string, target: string][]) =>
  `${HEAD}<Relationships xmlns="${PACKAGE}/relationships">${items.map(([type, target], i) => `<Relationship Id="rId${i + 1}" Type="${type}" Target="${target}"/>`).join("")}</Relationships>`;

// --- Word ---------------------------------------------------------------------------------------

const W = "http://schemas.openxmlformats.org/wordprocessingml/2006/main";
const WORD = "application/vnd.openxmlformats-officedocument.wordprocessingml";
/** A4 with 2 cm margins, in twentieths of a point. */
const PAGE = { width: 11906, height: 16838, margin: 1134 };
const TEXT_WIDTH = PAGE.width - 2 * PAGE.margin;

const run = (text: string, bold = false) => `<w:r>${bold ? "<w:rPr><w:b/></w:rPr>" : ""}${
  text.split(/\r\n|\r|\n/).map((l) => `<w:t xml:space="preserve">${xml(l)}</w:t>`).join("<w:br/>")}</w:r>`;
const p = (content: string, style?: string) => `<w:p>${style ? `<w:pPr><w:pStyle w:val="${style}"/></w:pPr>` : ""}${content}</w:p>`;

/** Column widths by the text they hold: no word is cut while there is room, then long text gets the rest. */
function widths({ columns, rows }: Table, total: number): number[] {
  const texts = columns.map((c, i) => [c, ...rows.map((r) => plain(r[i] ?? null))]);
  // About 115 twentieths of a point a character at 9 points in bold, and the cell's margins.
  const words = texts.map((t) => 260 + 115 * Math.min(24, Math.max(...t.flatMap((x) => x.split(/\s+/)).map((w) => w.length))));
  const needed = words.reduce((a, b) => a + b, 0);
  if (needed >= total) return words.map((w) => Math.floor((w / needed) * total));
  const longest = texts.map((t) => Math.min(60, Math.max(...t.map((x) => x.length))));
  const sum = longest.reduce((a, b) => a + b, 0);
  return words.map((w, i) => Math.floor(w + (longest[i]! / sum) * (total - needed)));
}

function wordTable(table: Table): string {
  const size = widths(table, TEXT_WIDTH);
  const row = (cells: Cell[], header: boolean) => `<w:tr><w:trPr><w:cantSplit/>${header ? "<w:tblHeader/>" : ""}</w:trPr>${cells.map((c, i) =>
    `<w:tc><w:tcPr><w:tcW w:w="${size[i]}" w:type="dxa"/>${header ? '<w:shd w:val="clear" w:color="auto" w:fill="EEF0F3"/>' : ""}</w:tcPr>${p(run(plain(c), header), "Cell")}</w:tc>`).join("")}</w:tr>`;
  const border = ["top", "left", "bottom", "right", "insideH", "insideV"].map((s) => `<w:${s} w:val="single" w:sz="4" w:space="0" w:color="C6CAD1"/>`).join("");
  return `<w:tbl><w:tblPr><w:tblW w:w="${TEXT_WIDTH}" w:type="dxa"/><w:tblBorders>${border}</w:tblBorders><w:tblLayout w:type="fixed"/></w:tblPr><w:tblGrid>${
    size.map((w) => `<w:gridCol w:w="${w}"/>`).join("")}</w:tblGrid>${row(table.columns, true)}${table.rows.map((r) => row(r, false)).join("")}</w:tbl>${p("")}`;
}

function wordBlock(block: Block): string {
  switch (block.kind) {
    case "heading": return p(run(block.text), `Heading${block.level}`);
    case "text": return p(run(block.text));
    case "facts": return block.items.map(([label, value]) => p(run(`${label}: `, true) + run(String(value)), "Fact")).join("");
    case "list": return block.items.map((i) => p(run(typeof i === "string" ? i : [i.text, i.link].filter(Boolean).join("\n")), "Bullet")).join("");
    case "table": return wordTable(block.table);
    case "signature": return block.labels.map((l) => p(`${run(`${l}: `, true)}<w:r><w:tab/></w:r>`, "Signature")).join("");
  }
}

function styles(lang: string): string {
  const style = (id: string, name: string, ppr: string, rpr = "", based = "Normal") =>
    `<w:style w:type="paragraph" w:styleId="${id}"><w:name w:val="${name}"/>${id === "Normal" ? "" : `<w:basedOn w:val="${based}"/>`}<w:qFormat/><w:pPr>${ppr}</w:pPr><w:rPr>${rpr}</w:rPr></w:style>`;
  const heading = (n: number, size: number, before: number) => style(`Heading${n}`, `heading ${n}`,
    `<w:keepNext/><w:spacing w:before="${before}" w:after="80"/><w:outlineLvl w:val="${n - 1}"/>`, `<w:b/><w:sz w:val="${size}"/>`);
  return `<w:styles xmlns:w="${W}"><w:docDefaults><w:rPrDefault><w:rPr><w:rFonts w:ascii="Calibri" w:hAnsi="Calibri" w:eastAsia="Calibri" w:cs="Calibri"/><w:sz w:val="21"/><w:lang w:val="${lang}"/></w:rPr></w:rPrDefault><w:pPrDefault><w:pPr><w:spacing w:after="120" w:line="264" w:lineRule="auto"/></w:pPr></w:pPrDefault></w:docDefaults>${[
    `<w:style w:type="paragraph" w:default="1" w:styleId="Normal"><w:name w:val="Normal"/><w:qFormat/></w:style>`,
    style("Title", "Title", '<w:spacing w:after="60"/>', '<w:b/><w:sz w:val="44"/>'),
    style("Subtitle", "Subtitle", '<w:spacing w:after="240"/>', '<w:color w:val="5A6270"/><w:sz w:val="24"/>'),
    heading(1, 32, 480), heading(2, 25, 320), heading(3, 22, 200),
    style("Notice", "Notice", '<w:pBdr><w:top w:val="single" w:sz="4" w:space="6" w:color="C6CAD1"/><w:bottom w:val="single" w:sz="4" w:space="6" w:color="C6CAD1"/></w:pBdr>'),
    style("Fact", "Fact", '<w:spacing w:after="40"/>'),
    style("Bullet", "List Bullet", '<w:numPr><w:ilvl w:val="0"/><w:numId w:val="1"/></w:numPr><w:spacing w:after="60"/>'),
    style("Cell", "Table Cell", '<w:spacing w:before="40" w:after="40" w:line="240" w:lineRule="auto"/>', '<w:sz w:val="18"/>'),
    style("Signature", "Signature Line", `<w:keepNext/><w:tabs><w:tab w:val="right" w:leader="underscore" w:pos="${Math.floor(TEXT_WIDTH * 0.7)}"/></w:tabs><w:spacing w:before="280"/>`),
  ].join("")}</w:styles>`;
}

export function docx(doc: DocumentFile): Uint8Array<ArrayBuffer> {
  const body = [p(run(doc.title), "Title"), p(run(doc.subtitle), "Subtitle"), p(run(doc.notice), "Notice"), ...doc.blocks.map(wordBlock)].join("");
  const parts: Part[] = [
    { path: "word/styles.xml", type: `${WORD}.styles+xml`, rel: "styles", content: styles(doc.lang === "es" ? "es-ES" : "en-GB") },
    { path: "word/numbering.xml", type: `${WORD}.numbering+xml`, rel: "numbering", content: `<w:numbering xmlns:w="${W}"><w:abstractNum w:abstractNumId="0"><w:multiLevelType w:val="hybridMultilevel"/><w:lvl w:ilvl="0"><w:start w:val="1"/><w:numFmt w:val="bullet"/><w:lvlText w:val="•"/><w:lvlJc w:val="left"/><w:pPr><w:ind w:left="454" w:hanging="284"/></w:pPr></w:lvl></w:abstractNum><w:num w:numId="1"><w:abstractNumId w:val="0"/></w:num></w:numbering>` },
    { path: "word/footer1.xml", type: `${WORD}.footer+xml`, rel: "footer", content: `<w:ftr xmlns:w="${W}"><w:p><w:pPr><w:jc w:val="right"/></w:pPr><w:r><w:t xml:space="preserve">${xml(doc.title)} · </w:t></w:r><w:fldSimple w:instr=" PAGE "><w:r><w:t>1</w:t></w:r></w:fldSimple></w:p></w:ftr>` },
  ];
  const main: Part = { path: "word/document.xml", type: `${WORD}.document.main+xml`, rel: "officeDocument",
    content: `<w:document xmlns:w="${W}" xmlns:r="${OFFICE}"><w:body>${body}<w:sectPr><w:footerReference w:type="default" r:id="rId3"/><w:pgSz w:w="${PAGE.width}" w:h="${PAGE.height}"/><w:pgMar w:top="${PAGE.margin}" w:right="${PAGE.margin}" w:bottom="${PAGE.margin}" w:left="${PAGE.margin}" w:header="567" w:footer="567" w:gutter="0"/></w:sectPr></w:body></w:document>` };
  return office(main, "word/_rels/document.xml.rels", parts, doc.title);
}

// --- Excel --------------------------------------------------------------------------------------

const S = "http://schemas.openxmlformats.org/spreadsheetml/2006/main";
const SHEET = "application/vnd.openxmlformats-officedocument.spreadsheetml";
const STYLE = { text: 0, header: 1, date: 2, title: 3 } as const;

const letter = (i: number): string => (i >= 26 ? letter(Math.floor(i / 26) - 1) : "") + String.fromCharCode(65 + (i % 26));
/** Days since 30 December 1899, Excel's day zero for every date after February 1900. */
const serial = (iso: string) => Date.parse(`${iso}T00:00:00Z`) / 86_400_000 + 25_569;

function cell(value: Cell, ref: string, style: number): string {
  if (value === null || value === "") return "";
  if (typeof value === "number") return `<c r="${ref}"><v>${value}</v></c>`;
  if (typeof value === "object") return `<c r="${ref}" s="${STYLE.date}"><v>${serial(value.date)}</v></c>`;
  // Stored as text, so what a person typed is never a formula.
  return `<c r="${ref}" s="${style}" t="inlineStr"><is><t xml:space="preserve">${xml(value.slice(0, EXCEL_CELL))}</t></is></c>`;
}

const sheetRow = (cells: Cell[], n: number, style: number) => `<row r="${n}">${cells.map((c, i) => cell(c, `${letter(i)}${n}`, style)).join("")}</row>`;
const columnWidths = (columns: string[], rows: Cell[][]) => `<cols>${columns.map((c, i) => {
  const longest = Math.max(c.length + 4, ...rows.map((r) => Math.max(...plain(r[i] ?? null).split("\n").map((l) => l.length))));
  return `<col min="${i + 1}" max="${i + 1}" width="${Math.min(60, longest + 2)}" customWidth="1"/>`;
}).join("")}</cols>`;

function dataSheet({ columns, rows }: Table): string {
  const range = `A1:${letter(columns.length - 1)}${rows.length + 1}`;
  return `<worksheet xmlns="${S}"><sheetViews><sheetView workbookViewId="0"><pane ySplit="1" topLeftCell="A2" activePane="bottomLeft" state="frozen"/></sheetView></sheetViews>${columnWidths(columns, rows)}<sheetData>${
    sheetRow(columns, 1, STYLE.header)}${rows.map((r, i) => sheetRow(r, i + 2, STYLE.text)).join("")}</sheetData><autoFilter ref="${range}"/></worksheet>`;
}

/** Excel allows 31 characters, none of : \ / ? * [ ], and no repeated name. */
export function sheetNames(names: string[]): string[] {
  const used = new Set<string>();
  return names.map((name) => {
    const base = name.replace(/[:\\/?*[\]]/g, " ").replace(/^'+|'+$/g, "").trim() || "—";
    let unique = base.slice(0, 31).trim();
    for (let n = 2; used.has(unique.toLowerCase()); n++) unique = `${base.slice(0, 31 - ` (${n})`.length).trim()} (${n})`;
    used.add(unique.toLowerCase());
    return unique;
  });
}

export function xlsx(doc: DocumentFile): Uint8Array<ArrayBuffer> {
  const names = sheetNames([doc.title, ...doc.sheets.map((s) => s.name)]);
  const sheets = [
    `<worksheet xmlns="${S}"><cols><col min="1" max="1" width="100" customWidth="1"/></cols><sheetData>${about(doc).map((line, i) => sheetRow([line], i + 1, i === 0 ? STYLE.title : STYLE.text)).join("")}</sheetData></worksheet>`,
    ...doc.sheets.map(dataSheet),
  ];
  const parts: Part[] = [
    ...sheets.map((content, i): Part => ({ path: `xl/worksheets/sheet${i + 1}.xml`, type: `${SHEET}.worksheet+xml`, rel: "worksheet", content })),
    { path: "xl/styles.xml", type: `${SHEET}.styles+xml`, rel: "styles", content: `<styleSheet xmlns="${S}"><fonts count="3"><font><sz val="11"/><name val="Calibri"/></font><font><b/><sz val="11"/><name val="Calibri"/></font><font><b/><sz val="16"/><name val="Calibri"/></font></fonts><fills count="3"><fill><patternFill patternType="none"/></fill><fill><patternFill patternType="gray125"/></fill><fill><patternFill patternType="solid"><fgColor rgb="FFEEF0F3"/></patternFill></fill></fills><borders count="1"><border/></borders><cellStyleXfs count="1"><xf/></cellStyleXfs><cellXfs count="4"><xf applyAlignment="1"><alignment vertical="top" wrapText="1"/></xf><xf fontId="1" fillId="2" applyFont="1" applyFill="1"/><xf numFmtId="14" applyNumberFormat="1" applyAlignment="1"><alignment horizontal="left" vertical="top"/></xf><xf fontId="2" applyFont="1"/></cellXfs><cellStyles count="1"><cellStyle name="Normal" xfId="0" builtinId="0"/></cellStyles></styleSheet>` },
  ];
  const filters = doc.sheets.map((s, i) => `<definedName name="_xlnm._FilterDatabase" localSheetId="${i + 1}" hidden="1">'${xml(names[i + 1]!.replaceAll("'", "''"))}'!$A$1:$${letter(s.columns.length - 1)}$${s.rows.length + 1}</definedName>`).join("");
  const main: Part = { path: "xl/workbook.xml", type: `${SHEET}.sheet.main+xml`, rel: "officeDocument",
    content: `<workbook xmlns="${S}" xmlns:r="${OFFICE}"><sheets>${names.map((n, i) => `<sheet name="${xml(n)}" sheetId="${i + 1}" r:id="rId${i + 1}"/>`).join("")}</sheets>${filters ? `<definedNames>${filters}</definedNames>` : ""}</workbook>` };
  return office(main, "xl/_rels/workbook.xml.rels", parts, doc.title);
}
