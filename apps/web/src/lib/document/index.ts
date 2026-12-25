import type { DocumentFile, Format } from "./model";
import { docx, xlsx } from "./ooxml";
import { csv, markdown } from "./text";

export * from "./model";

const TYPES: Record<Format, string> = {
  docx: "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
  xlsx: "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
  md: "text/markdown;charset=utf-8", csv: "text/csv;charset=utf-8",
};
const WRITERS: Record<Format, (doc: DocumentFile) => string | Uint8Array<ArrayBuffer>> = { docx, xlsx, md: markdown, csv };

const slug = (text: string) => text.normalize("NFD").replace(/\p{M}/gu, "").toLowerCase().replace(/[^a-z0-9]+/g, "-");

/** Plain letters, digits and hyphens: a name every file system takes. The date is never cut. */
export const fileName = ({ name, stamp }: Pick<DocumentFile, "name" | "stamp">, format: Format | "json") =>
  `${slug(name).slice(0, 100).replace(/^-+|-+$/g, "")}-${slug(stamp)}.${format}`;

export function saveDocument(doc: DocumentFile, format: Format): void {
  const url = URL.createObjectURL(new Blob([WRITERS[format](doc)], { type: TYPES[format] }));
  const link = document.createElement("a");
  link.href = url;
  link.download = fileName(doc, format);
  link.click();
  // The browser reads the address after the click returns.
  setTimeout(() => URL.revokeObjectURL(url), 60_000);
}
