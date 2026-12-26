import { about, type Block, type Cell, type DocumentFile, type Item, type Table } from "./model";

export const plain = (cell: Cell): string => cell === null ? "" : typeof cell === "object" ? cell.date : String(cell);

// Text a person wrote must read as text: not as a heading, a link, a table column or HTML.
const inline = (text: string) => text.replace(/[\\`*_[\]<>|~]/g, "\\$&").replace(/&(?=#?\w+;)/g, "\\&").replace(/\s*[\r\n]+\s*/g, " ").trim();
const line = (text: string) => inline(text).replace(/^([#+=-])/, "\\$1").replace(/^(\d+)([.)])(?=\s|$)/, "$1\\$2");
/** Line breaks a person typed are kept, each as a Markdown hard break. */
const paragraph = (text: string) => text.split(/\r\n|\r|\n/).filter((l) => l.trim()).map(line).join("  \n");

/** An address goes between angle brackets, untouched but for what would end them. */
const mdLink = (link: string) => /^https?:\/\//i.test(link) ? `<${link.replace(/[<>\s]/g, encodeURIComponent)}>` : inline(link);
const mdItem = (item: Item): string => typeof item === "string" ? paragraph(item).replaceAll("\n", "\n  ") : [mdItem(item.text), ...(item.link ? [mdLink(item.link)] : [])].join("  \n  ");

function mdTable({ columns, rows }: Table): string {
  const row = (cells: string[]) => `| ${cells.join(" | ")} |`;
  return [row(columns.map(inline)), row(columns.map(() => "---")), ...rows.map((r) => row(r.map((c) => inline(plain(c)))))].join("\n");
}

function mdBlock(block: Block): string {
  switch (block.kind) {
    case "heading": return `${"#".repeat(block.level + 1)} ${inline(block.text)}`;
    case "text": return paragraph(block.text);
    case "facts": return block.items.map(([label, value]) => `- **${inline(label)}:** ${inline(String(value))}`).join("\n");
    case "list": return block.items.map((i) => `- ${mdItem(i)}`).join("\n");
    case "table": return mdTable(block.table);
    case "signature": return block.labels.map((l) => `- ${inline(l)}: ____________________`).join("\n");
  }
}

export function markdown(doc: DocumentFile): string {
  return [`# ${inline(doc.title)}`, paragraph(doc.subtitle), `> ${inline(doc.notice)}`, ...doc.blocks.map(mdBlock)].filter(Boolean).join("\n\n") + "\n";
}

/** Spreadsheet formula injection: the same rule as the API's exports (OWASP CSV injection). */
export const safe = (cell: Cell) => typeof cell === "string" && /^[=+\-@\t\r]/.test(cell) ? `'${cell}` : plain(cell);
const quoted = (text: string) => /[",\r\n]/.test(text) ? `"${text.replaceAll('"', '""')}"` : text;

/** Rows as a CSV file: the byte order mark lets Excel read the accents. */
export const csvRows = (rows: Cell[][]): string => "\uFEFF" + rows.map((r) => r.map((c) => quoted(safe(c))).join(",")).join("\r\n") + "\r\n";

export function csv(doc: DocumentFile): string {
  const { columns, rows } = doc.flat;
  return csvRows([...about(doc).map((l) => [`# ${l.replace(/\s+/g, " ")}`]), columns, ...rows]);
}
