/** Reads a ZIP in the browser, one entry at a time (auditor-package spec): the file stays on disk, and only
 *  its directory and the entry asked for are in memory. Stored and deflated entries, ZIP64 included. */

export type ZipEntry = { name: string; read: (max: number) => Promise<Uint8Array<ArrayBuffer>> };

const LOCAL = 0x04034b50, CENTRAL = 0x02014b50, END = 0x06054b50, END64 = 0x06064b50, LOCATOR64 = 0x07064b50;
const FULL = 0xffffffff; // the real value is in the ZIP64 part
const MAX_DIRECTORY = 50_000_000;
const damaged = () => new Error("This ZIP cannot be read");

const part = async (file: Blob, from: number, length: number) => {
  if (from < 0 || length < 0 || from + length > file.size) throw damaged();
  return new DataView(await file.slice(from, from + length).arrayBuffer());
};
const long = (view: DataView, at: number) => Number(view.getBigUint64(at, true));

export const isZip = async (file: Blob) => file.size >= 22 && [LOCAL, END].includes((await part(file, 0, 4)).getUint32(0, true));

async function directory(file: Blob) {
  const tail = await part(file, Math.max(0, file.size - 65_557), Math.min(file.size, 65_557)); // the end and its longest comment
  let at = tail.byteLength - 22;
  while (at >= 0 && tail.getUint32(at, true) !== END) at--;
  if (at < 0) throw damaged();
  const plain = { size: tail.getUint32(at + 12, true), from: tail.getUint32(at + 16, true) };
  if (at < 20 || tail.getUint32(at - 20, true) !== LOCATOR64) return plain;
  const end = await part(file, long(tail, at - 12), 56);
  if (end.getUint32(0, true) !== END64) throw damaged();
  return { size: long(end, 40), from: long(end, 48) };
}

/** The bytes of an entry. Past `max` it stops: a few kilobytes can expand into gigabytes. */
async function inflate(data: ArrayBuffer, max: number) {
  const stream = new DecompressionStream("deflate-raw");
  const writer = stream.writable.getWriter();
  // A failure shows in the reader, which is where it is handled.
  void writer.write(new Uint8Array(data)).catch(() => undefined);
  void writer.close().catch(() => undefined);
  const reader = stream.readable.getReader();
  const pieces: Uint8Array[] = [];
  let length = 0;
  for (;;) {
    const { done, value } = await reader.read();
    if (done) break;
    length += value.length;
    if (length > max) { void reader.cancel().catch(() => undefined); throw damaged(); }
    pieces.push(value);
  }
  const whole = new Uint8Array(length);
  let from = 0;
  for (const piece of pieces) { whole.set(piece, from); from += piece.length; }
  return whole;
}

/** The files inside, without the folders and what a Mac adds. It throws when it is not a whole ZIP. */
export async function openZip(file: Blob): Promise<ZipEntry[]> {
  const { size, from } = await directory(file);
  if (size > MAX_DIRECTORY) throw damaged();
  const view = await part(file, from, size);
  const entries: ZipEntry[] = [];
  for (let at = 0; at < size;) {
    if (at + 46 > size || view.getUint32(at, true) !== CENTRAL) throw damaged();
    const flags = view.getUint16(at + 8, true), method = view.getUint16(at + 10, true);
    const [named, extra, comment] = [28, 30, 32].map((o) => view.getUint16(at + o, true)) as [number, number, number];
    let compressed = view.getUint32(at + 20, true), start = view.getUint32(at + 42, true);
    const real = view.getUint32(at + 24, true);
    const next = at + 46 + named + extra + comment;
    if (next > size) throw damaged();
    const name = new TextDecoder().decode(new Uint8Array(view.buffer, at + 46, named));
    for (let x = at + 46 + named; x + 4 <= at + 46 + named + extra;) {
      const [id, length] = [view.getUint16(x, true), view.getUint16(x + 2, true)];
      if (id === 1) { // ZIP64: only the values that did not fit, in this order
        let o = x + 4;
        const end = Math.min(o + length, next);
        const take = () => { if (o + 8 > end) throw damaged(); o += 8; return long(view, o - 8); };
        if (real === FULL) take();
        if (compressed === FULL) compressed = take();
        if (start === FULL) start = take();
      }
      x += 4 + length;
    }
    at = next;
    if (name.endsWith("/") || name.startsWith("__MACOSX/") || name.split("/").at(-1) === ".DS_Store") continue;
    entries.push({ name, read: async (max) => {
      if ((flags & 1) !== 0 || compressed > max || (method !== 0 && method !== 8)) throw damaged();
      const head = await part(file, start, 30);
      if (head.getUint32(0, true) !== LOCAL) throw damaged();
      const data = (await part(file, start + 30 + head.getUint16(26, true) + head.getUint16(28, true), compressed)).buffer as ArrayBuffer;
      return method === 0 ? new Uint8Array(data) : inflate(data, max);
    } });
  }
  return entries;
}
