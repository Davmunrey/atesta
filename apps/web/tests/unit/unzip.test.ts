import { deflateRawSync, inflateRawSync } from "node:zlib";
import { afterEach, expect, it, vi } from "vitest";
import { isZip, openZip } from "@/lib/document/unzip";
import { zip } from "@/lib/document/zip";

afterEach(() => vi.unstubAllGlobals());

/** One deflated entry, as a program that writes while it compresses leaves it: no sizes in its first header. */
function streamed(name: string, content: string, { zip64 = false, flags = 8, level = 6, after: junk = new Uint8Array() } = {}) {
  const data = Buffer.concat([deflateRawSync(content, { level }), junk]);
  const path = Buffer.from(name);
  const real = Buffer.byteLength(content);
  const local = Buffer.alloc(30);
  local.writeUInt32LE(0x04034b50); local.writeUInt16LE(flags, 6); local.writeUInt16LE(8, 8); local.writeUInt16LE(path.length, 26);
  const after = Buffer.alloc((flags & 8) === 0 ? 0 : 16);
  if (after.length > 0) after.writeUInt32LE(0x08074b50);
  else { local.writeUInt32LE(data.length, 18); local.writeUInt32LE(real, 22); }
  const from = local.length + path.length + data.length + after.length;
  const extra = Buffer.alloc(zip64 ? 28 : 0);
  if (zip64) { extra.writeUInt16LE(1); extra.writeUInt16LE(24, 2); extra.writeBigUInt64LE(BigInt(real), 4); extra.writeBigUInt64LE(BigInt(data.length), 12); }
  const central = Buffer.alloc(46);
  central.writeUInt32LE(0x02014b50); central.writeUInt16LE(flags, 8); central.writeUInt16LE(8, 10); central.writeUInt16LE(path.length, 28); central.writeUInt16LE(extra.length, 30);
  central.writeUInt32LE(zip64 ? 0xffffffff : data.length, 20); central.writeUInt32LE(zip64 ? 0xffffffff : real, 24); central.writeUInt32LE(zip64 ? 0xffffffff : 0, 42);
  const size = central.length + path.length + extra.length;
  const wide = Buffer.alloc(zip64 ? 76 : 0);
  if (zip64) {
    wide.writeUInt32LE(0x06064b50); wide.writeBigUInt64LE(44n, 4); wide.writeBigUInt64LE(1n, 24); wide.writeBigUInt64LE(1n, 32); wide.writeBigUInt64LE(BigInt(size), 40); wide.writeBigUInt64LE(BigInt(from), 48);
    wide.writeUInt32LE(0x07064b50, 56); wide.writeBigUInt64LE(BigInt(from + size), 64);
  }
  const end = Buffer.alloc(22);
  end.writeUInt32LE(0x06054b50); end.writeUInt16LE(1, 8); end.writeUInt16LE(1, 10); end.writeUInt32LE(zip64 ? 0xffffffff : size, 12); end.writeUInt32LE(zip64 ? 0xffffffff : from, 16);
  return Buffer.concat([local, path, data, after, central, path, extra, wide, end]);
}
const read = async (bytes: BlobPart, max = 1000) => Promise.all((await openZip(new Blob([bytes]))).filter((e) => !e.hidden).map(async (e) => [e.name, new TextDecoder().decode(await e.read(max))]));

it("reads stored and compressed entries, the wide format included, and leaves out what is no file", async () => {
  expect(await read(zip([["a/", ""], ["a/uno.txt", "hola"], ["__MACOSX/a/._uno.txt", "x"], ["a/.DS_Store", "x"]]))).toEqual([["a/uno.txt", "hola"]]);
  const long = "acción ".repeat(100);
  expect(await read(streamed("dos.txt", long))).toEqual([["dos.txt", long]]);
  expect(await read(streamed("tres.txt", long, { zip64: true }))).toEqual([["tres.txt", long]]);
});

it("stops at what expands too far, is encrypted or is cut", async () => {
  await expect(read(streamed("bomb", "0".repeat(1_000_000)), 50_000)).rejects.toThrow();
  await expect(read(streamed("secret", "x", { flags: 9 }))).rejects.toThrow();
  const whole = streamed("a", "0".repeat(500));
  for (let cut = 1; cut < whole.length; cut += 3) await expect(read(whole.subarray(0, whole.length - cut)), String(cut)).rejects.toThrow();
  // A byte changed anywhere gives an answer or an error, never a loop.
  for (let at = 0; at < whole.length; at++) { const bad = Buffer.from(whole); bad[at] = bad[at]! ^ 0xff; await read(bad).catch(() => undefined); }
});

it("lists every file that another program would take out", async () => {
  expect((await read(zip([["__MACOSX/report.pdf", "x"], ["folder/", "x"]]))).map(([name]) => name)).toEqual(["__MACOSX/report.pdf", "folder/"]);
  const good = Buffer.from(zip([["a.txt", "uno"]])), other = Buffer.from(zip([["b.txt", "dos"]]));
  const directoryAt = good.length - 22 - 51;
  const moved = Buffer.from(good.subarray(directoryAt));
  const hidden = other.subarray(0, 30 + 5 + 3); // an entry that the directory does not name
  moved.writeUInt32LE(directoryAt + hidden.length, moved.length - 6);
  const comment = Buffer.from(good); comment.writeUInt16LE(other.length, good.length - 2);
  const renamed = Buffer.from(good); renamed.write("z", 30);
  const counted = Buffer.from(good); counted.writeUInt16LE(2, good.length - 12);
  const resized = Buffer.from(good); resized.writeUInt32LE(2, 18);
  for (const [what, bytes] of Object.entries({ hidden: Buffer.concat([good.subarray(0, directoryAt), hidden, moved]), first: Buffer.concat([other, good]),
    comment: Buffer.concat([comment, other]), trailing: Buffer.concat([good, Buffer.from("x")]), renamed, counted, resized }))
    await expect(read(bytes), what).rejects.toThrow();
  expect(await read(good)).toEqual([["a.txt", "uno"]]);
});

// Small ZIPs with made-up contents, in which programs do not agree on the files.
const CASES = {
  name: "UEsDBBQAAAAAAAAAIQA2Vi97BAAAAAQAAAAUAAAAdmVyaWZpYWJsZS1jb3B5Lmpzb25DT1BZUEsDBBQAAAAAAAAAIQAmoxFaBAAAAAQAAAAWAAAAZG9jdW1lbnRzL2EvcG9saWN5LnBkZkdPT0RQSwMEFAAAAAAAAAAhAObcbrsEAAAABAAAAB4AAABkb2N1bWVudHMvYXVkaXQucGRmAC8uRFNfU3RvcmVFVklMUEsBAhQDFAAAAAAAAAAhADZWL3sEAAAABAAAABQAAAAAAAAAAAAAAAAAAAAAAHZlcmlmaWFibGUtY29weS5qc29uUEsBAhQDFAAAAAAAAAAhACajEVoEAAAABAAAABYAAAAAAAAAAAAAAAAANgAAAGRvY3VtZW50cy9hL3BvbGljeS5wZGZQSwECFAMUAAAAAAAAACEA5txuuwQAAAAEAAAAHgAAAAAAAAAAAAAAAABuAAAAZG9jdW1lbnRzL2F1ZGl0LnBkZgAvLkRTX1N0b3JlUEsFBgAAAAADAAMA0gAAAK4AAAAAAA==",
  path: "UEsDBBQAAAAAAAAAIQA2Vi97BAAAAAQAAAAUAAAAdmVyaWZpYWJsZS1jb3B5Lmpzb25DT1BZUEsDBBQAAAAAAAAAIQAmoxFaBAAAAAQAAAAWAAAAZG9jdW1lbnRzL2EvcG9saWN5LnBkZkdPT0RQSwMEFAAAAAAAAAAhAObcbrsEAAAABAAAAAwAHABfX01BQ09TWC8uX3h1cBgAAX7jhkJkb2N1bWVudHMvYXVkaXQucGRmRVZJTFBLAQIUAxQAAAAAAAAAIQA2Vi97BAAAAAQAAAAUAAAAAAAAAAAAAAAAAAAAAAB2ZXJpZmlhYmxlLWNvcHkuanNvblBLAQIUAxQAAAAAAAAAIQAmoxFaBAAAAAQAAAAWAAAAAAAAAAAAAAAAADYAAABkb2N1bWVudHMvYS9wb2xpY3kucGRmUEsBAhQDFAAAAAAAAAAhAObcbrsEAAAABAAAAAwAHAAAAAAAAAAAAAAAbgAAAF9fTUFDT1NYLy5feHVwGAABfuOGQmRvY3VtZW50cy9hdWRpdC5wZGZQSwUGAAAAAAMAAwDcAAAAuAAAAAAA",
  data: "UEsDBBQAAAAAAAAAIQA2Vi97BAAAAAQAAAAUAAAAdmVyaWZpYWJsZS1jb3B5Lmpzb25DT1BZUEsDBBQAAAAAAAAAIQAmoxFaBAAAAAQAAAAWAAAAZG9jdW1lbnRzL2EvcG9saWN5LnBkZkdPT0RQSwMEFAAIAAgAAAAhAAAAAAAAAAAAAAAAAAwAAABfX01BQ09TWC8uX3irAABQSwcIgxbcjAMAAAABAAAAUEsDBBQAAAAAAAAAIQDm3G67BAAAAAQAAAAWAAAAZG9jdW1lbnRzL2EvcG9saWN5LnBkZkVWSUxQSwcIgxbcjEsAAAABAAAAUEsBAhQDFAAAAAAAAAAhADZWL3sEAAAABAAAABQAAAAAAAAAAAAAAAAAAAAAAHZlcmlmaWFibGUtY29weS5qc29uUEsBAhQDFAAAAAAAAAAhACajEVoEAAAABAAAABYAAAAAAAAAAAAAAAAANgAAAGRvY3VtZW50cy9hL3BvbGljeS5wZGZQSwECFAMUAAgACAAAACEAgxbcjEsAAAABAAAADAAAAAAAAAAAAAAAAABuAAAAX19NQUNPU1gvLl94UEsFBgAAAAADAAMAwAAAAPMAAAAAAA==",
  record: "UEsDBBQAAAAAAAAAIQA2Vi97BAAAAAQAAAAUAAAAdmVyaWZpYWJsZS1jb3B5Lmpzb25DT1BZUEsDBBQAAAAAAAAAIQAmoxFaBAAAAAQAAAAWAAAAZG9jdW1lbnRzL2EvcG9saWN5LnBkZkdPT0RQSwECFAMUAAAAAAAAACEANlYvewQAAAAEAAAAFAAAAAAAAAAAAAAAAAAAAAAAdmVyaWZpYWJsZS1jb3B5Lmpzb25QSwECFAMUAAAAAAAAACEAJqMRWgQAAAAEAAAAFgAAAAAAAAAAAAAAAAA2AAAAZG9jdW1lbnRzL2EvcG9saWN5LnBkZlBLBgbqAAAAAAAAAC0ALQAAAAAAAAAAAAIAAAAAAAAAAgAAAAAAAACGAAAAAAAAAG4AAAAAAAAAUEsDBBQAAAAAAAAAIQDm3G67BAAAAAQAAAAWAAAAZG9jdW1lbnRzL2EvcG9saWN5LnBkZkVWSUxQSwECFAMUAAAAAAAAACEANlYvewQAAAAEAAAAFAAAAAAAAAAAAAAAAAAAAAAAdmVyaWZpYWJsZS1jb3B5Lmpzb25QSwECFAMUAAAAAAAAACEA5txuuwQAAAAEAAAAFgAAAAAAAAAAAAAAAAAsAQAAZG9jdW1lbnRzL2EvcG9saWN5LnBkZlBLBgcAAAAA9AAAAAAAAAABAAAAUEsFBgAAAAACAAIAhgAAAGQBAAAAAA==",
};
const names = async (bytes: Uint8Array<ArrayBuffer>) => Promise.all((await openZip(new Blob([bytes]))).map(async (e) => [e.name, e.hidden, await e.read(1000).then(() => true, () => false)]));
const from64 = (text: string) => new Uint8Array(Buffer.from(text, "base64"));

it("says so when a file could be another one in another program", async () => {
  await expect(names(from64(CASES.name))).rejects.toThrow();
  await expect(names(from64(CASES.record))).rejects.toThrow();
  expect((await names(from64(CASES.path))).at(-1)).toEqual(["__MACOSX/._x", false, true]);
  expect((await names(from64(CASES.data))).at(-1)).toEqual(["__MACOSX/._x", true, false]); // and it counts as a foreign file
});

it("finds bytes after the data in a browser that ignores them", async () => {
  vi.stubGlobal("DecompressionStream", class {
    constructor() {
      return new TransformStream<Uint8Array, Uint8Array>({ transform: (data, out) => { try { out.enqueue(new Uint8Array(inflateRawSync(data))); } catch (e) { out.error(e); } } });
    }
  });
  expect((await names(from64(CASES.data))).at(-1)).toEqual(["__MACOSX/._x", true, false]);
  const other = zip([["b.txt", "dos"]]);
  for (const name of ["__MACOSX/._x", "a.txt"]) {
    expect((await names(new Uint8Array(streamed(name, "uno"))))[0]![2], name).toBe(true);
    expect((await names(new Uint8Array(streamed(name, "uno", { after: other }))))[0]![2], name).toBe(false);
  }
  // The same four bytes inside a document's own data are no other file.
  const inside = "PK\u0003\u0004".repeat(3) + "x";
  expect((await names(new Uint8Array(streamed("a.txt", inside, { level: 0 }))))[0]).toEqual(["a.txt", false, true]);
});

it("hides no name that Windows would cut in two", async () => {
  expect(await names(zip([["__MACOSX/._a\\report.pdf", "x"]]))).toEqual([["__MACOSX/._a\\report.pdf", false, true]]);
});

it("takes the sizes of an entry from one place only", async () => {
  const ours = Buffer.from(zip([["__MACOSX/._x", "one, and two"]]));
  const field = Buffer.alloc(20); // the first header says that the data ends before the directory says
  field.writeUInt16LE(1); field.writeUInt16LE(16, 2); field.writeBigUInt64LE(3n, 4); field.writeBigUInt64LE(3n, 12);
  const open = (extra: Buffer) => {
    const bytes = Buffer.concat([ours.subarray(0, 42), extra, ours.subarray(42)]);
    bytes.writeUInt16LE(extra.length, 28); bytes.writeUInt32LE(0xffffffff, 18); bytes.writeUInt32LE(0xffffffff, 22);
    bytes.writeUInt32LE(ours.readUInt32LE(ours.length - 6) + extra.length, bytes.length - 6);
    return names(new Uint8Array(bytes));
  };
  await expect(open(field)).rejects.toThrow();
  field.writeBigUInt64LE(12n, 4); field.writeBigUInt64LE(12n, 12);
  expect(await open(field)).toEqual([["__MACOSX/._x", true, true]]);
  expect(await open(Buffer.concat([field, field]))).toEqual([["__MACOSX/._x", false, true]]);
});

it("refuses more entries than a dossier can have", async () => {
  await expect(openZip(new Blob([zip(Array.from({ length: 10_001 }, (_, i) => [`${i}`, ""]))]))).rejects.toThrow();
});

it("tells a ZIP by its first bytes", async () => {
  expect(await isZip(new Blob([zip([["a", "b"]])]))).toBe(true);
  expect(await isZip(new Blob(["{\"payload\":\"\",\"protected\":\"\"}"]))).toBe(false);
  expect(await isZip(new Blob(["PK"]))).toBe(false);
});
