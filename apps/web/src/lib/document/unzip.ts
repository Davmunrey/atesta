/** Reads a ZIP in the browser, one entry at a time (auditor-package spec): the file stays on disk, and only
 *  its directory and the entry asked for are in memory. Stored and deflated entries, ZIP64 included.
 *  It is strict: every program that opens the ZIP finds the files that this one lists, or it is not read. */

export type ZipEntry = { name: string; read: (max: number) => Promise<Uint8Array<ArrayBuffer>> };

const LOCAL = 0x04034b50, CENTRAL = 0x02014b50, END = 0x06054b50, END64 = 0x06064b50, LOCATOR64 = 0x07064b50;
const FULL = 0xffffffff; // the real value is in the ZIP64 part
const MAX_DIRECTORY = 50_000_000;
const MAX_ENTRIES = 10_000;
const DESCRIPTORS = [12, 16, 20, 24]; // the sizes after an entry written as it was compressed
const damaged = () => new Error("This ZIP cannot be read");

const part = async (file: Blob, from: number, length: number) => {
  if (from < 0 || length < 0 || from + length > file.size) throw damaged();
  return new DataView(await file.slice(from, from + length).arrayBuffer());
};
const long = (view: DataView, at: number) => Number(view.getBigUint64(at, true));

export const isZip = async (file: Blob) => file.size >= 22 && [LOCAL, END].includes((await part(file, 0, 4)).getUint32(0, true));

/** Where the directory is and how many entries it has: it ends where the end record begins, and that one ends the file. */
async function directory(file: Blob) {
  const tail = await part(file, Math.max(0, file.size - 65_557), Math.min(file.size, 65_557)); // the end and its longest comment
  let at = tail.byteLength - 22;
  while (at >= 0 && tail.getUint32(at, true) !== END) at--;
  if (at < 0 || at + 22 + tail.getUint16(at + 20, true) !== tail.byteLength) throw damaged();
  let found = { count: tail.getUint16(at + 10, true), size: tail.getUint32(at + 12, true), from: tail.getUint32(at + 16, true) };
  let after = file.size - tail.byteLength + at;
  if (at >= 20 && tail.getUint32(at - 20, true) === LOCATOR64) {
    const where = long(tail, at - 12);
    const end = await part(file, where, 56);
    if (end.getUint32(0, true) !== END64 || where + 12 + long(end, 4) !== after - 20) throw damaged();
    found = { count: long(end, 32), size: long(end, 40), from: long(end, 48) };
    after = where;
  }
  if (found.from + found.size !== after || found.count > MAX_ENTRIES || found.size > MAX_DIRECTORY) throw damaged();
  return found;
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

type Listed = { name: string; path: Uint8Array; flags: number; method: number; compressed: number; real: number; start: number };

/** The entries of the directory, folders included. */
function listed(view: DataView<ArrayBuffer>, count: number): Listed[] {
  const entries: Listed[] = [];
  let at = 0;
  while (at < view.byteLength) {
    if (at + 46 > view.byteLength || view.getUint32(at, true) !== CENTRAL || entries.length === count) throw damaged();
    const [named, extra, comment] = [28, 30, 32].map((o) => view.getUint16(at + o, true)) as [number, number, number];
    let compressed = view.getUint32(at + 20, true), real = view.getUint32(at + 24, true), start = view.getUint32(at + 42, true);
    const extras = at + 46 + named;
    const next = extras + extra + comment;
    if (next > view.byteLength) throw damaged();
    for (let x = extras; x + 4 <= extras + extra;) {
      const [id, length] = [view.getUint16(x, true), view.getUint16(x + 2, true)];
      if (id === 1) { // ZIP64: only the values that did not fit, in this order
        let o = x + 4;
        const end = Math.min(o + length, extras + extra);
        const take = () => { if (o + 8 > end) throw damaged(); o += 8; return long(view, o - 8); };
        if (real === FULL) real = take();
        if (compressed === FULL) compressed = take();
        if (start === FULL) start = take();
      }
      x += 4 + length;
    }
    const path = new Uint8Array(view.buffer, view.byteOffset + at + 46, named);
    entries.push({ name: new TextDecoder().decode(path), path, flags: view.getUint16(at + 8, true), method: view.getUint16(at + 10, true), compressed, real, start });
    at = next;
  }
  if (entries.length !== count) throw damaged();
  return entries;
}

/** Where the data of each entry begins. The entries fill the file up to the directory, and each says of itself what the
 *  directory says: a program that reads from the first byte on finds the same ones. */
async function placed(file: Blob, entries: Listed[], until: number) {
  const data = new Map<Listed, number>();
  const inOrder = [...entries].sort((a, b) => a.start - b.start);
  let expected = 0;
  for (const [i, e] of inOrder.entries()) {
    if (e.start !== expected) throw damaged();
    const head = await part(file, e.start, 30 + e.path.length);
    const same = head.getUint32(0, true) === LOCAL && head.getUint16(6, true) === e.flags && head.getUint16(8, true) === e.method
      && head.getUint16(26, true) === e.path.length && e.path.every((b, n) => head.getUint8(30 + n) === b);
    const later = (e.flags & 8) !== 0; // its sizes come after the data
    const sizes = [[18, e.compressed], [22, e.real]] as const;
    if (!same || sizes.some(([o, size]) => ![size, FULL, ...(later ? [0] : [])].includes(head.getUint32(o, true)))) throw damaged();
    const from = e.start + head.byteLength + head.getUint16(28, true);
    const next = inOrder[i + 1]?.start ?? until;
    const gap = next - from - e.compressed;
    if (later ? !DESCRIPTORS.includes(gap) : gap !== 0) throw damaged();
    data.set(e, from);
    expected = next;
  }
  if (expected !== until) throw damaged();
  return data;
}

/** An empty folder, and what a Mac adds by itself: its companion files begin with "._". */
const unseen = ({ name, real }: Listed) => {
  const last = name.split("/").at(-1)!;
  return (last === "" && real === 0) || last === ".DS_Store" || (name.startsWith("__MACOSX/") && last.startsWith("._"));
};

/** The files inside. It throws when it is not a whole ZIP. */
export async function openZip(file: Blob): Promise<ZipEntry[]> {
  const { count, size, from } = await directory(file);
  const entries = listed(await part(file, from, size), count);
  const data = await placed(file, entries, from);
  return entries.filter((e) => !unseen(e)).map((e) => ({ name: e.name, read: async (max) => {
    if ((e.flags & 1) !== 0 || e.compressed > max || (e.method !== 0 && e.method !== 8)) throw damaged();
    const bytes = (await part(file, data.get(e)!, e.compressed)).buffer;
    const whole = e.method === 0 ? new Uint8Array(bytes) : await inflate(bytes, max);
    if (whole.length !== e.real) throw damaged();
    return whole;
  } }));
}
