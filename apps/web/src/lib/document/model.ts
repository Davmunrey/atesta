/** A document described once and written in any format (document-downloads spec). */

/** A date is "YYYY-MM-DD": a spreadsheet gets a real date. */
export type Cell = string | number | { date: string } | null;

export type Table = { name: string; columns: string[]; rows: Cell[][] };

/** A link is written as an address, never as text to escape. */
export type Item = string | { text: string; link: string | null };

export type Block =
  | { kind: "heading"; level: 1 | 2 | 3; text: string }
  | { kind: "text"; text: string }
  | { kind: "facts"; items: [label: string, value: string | number][] }
  | { kind: "list"; items: Item[] }
  | { kind: "table"; table: Table }
  | { kind: "signature"; labels: string[] };

export type DocumentFile = {
  /** The file name's words, shortened when needed, and the date or month that always closes it. */
  name: string;
  stamp: string;
  title: string;
  subtitle: string;
  notice: string;
  /** What a reader must know to read the figures; the data formats say it before them. */
  notes: string[];
  lang: "es" | "en";
  /** As it reads: Word and Markdown. */
  blocks: Block[];
  /** As data: one Excel sheet each. */
  sheets: Table[];
  /** Everything in one flat table: CSV. */
  flat: Table;
};

export const FORMATS = ["docx", "xlsx", "md", "csv"] as const;
export type Format = (typeof FORMATS)[number];

/** What the file is, for the formats that carry data and no prose. */
export const about = (doc: DocumentFile): string[] => [doc.title, doc.subtitle, doc.notice, ...doc.notes];
