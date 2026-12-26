import { deflateRawSync } from "node:zlib";
import { expect, it } from "vitest";
import { isZip, openZip } from "@/lib/document/unzip";
import { zip } from "@/lib/document/zip";

/** One deflated entry, as a program that writes while it compresses leaves it: no sizes in its first header. */
function streamed(name: string, content: string, { zip64 = false, flags = 8 } = {}) {
  const data = deflateRawSync(content);
  const path = Buffer.from(name);
  const real = Buffer.byteLength(content);
  const local = Buffer.alloc(30);
  local.writeUInt32LE(0x04034b50); local.writeUInt16LE(flags, 6); local.writeUInt16LE(8, 8); local.writeUInt16LE(path.length, 26);
  const from = local.length + path.length + data.length;
  const extra = Buffer.alloc(zip64 ? 28 : 0);
  if (zip64) { extra.writeUInt16LE(1); extra.writeUInt16LE(24, 2); extra.writeBigUInt64LE(BigInt(real), 4); extra.writeBigUInt64LE(BigInt(data.length), 12); }
  const central = Buffer.alloc(46);
  central.writeUInt32LE(0x02014b50); central.writeUInt16LE(flags, 8); central.writeUInt16LE(8, 10); central.writeUInt16LE(path.length, 28); central.writeUInt16LE(extra.length, 30);
  central.writeUInt32LE(zip64 ? 0xffffffff : data.length, 20); central.writeUInt32LE(zip64 ? 0xffffffff : real, 24); central.writeUInt32LE(zip64 ? 0xffffffff : 0, 42);
  const size = central.length + path.length + extra.length;
  const wide = Buffer.alloc(zip64 ? 76 : 0);
  if (zip64) {
    wide.writeUInt32LE(0x06064b50); wide.writeBigUInt64LE(BigInt(size), 40); wide.writeBigUInt64LE(BigInt(from), 48);
    wide.writeUInt32LE(0x07064b50, 56); wide.writeBigUInt64LE(BigInt(from + size), 64);
  }
  const end = Buffer.alloc(22);
  end.writeUInt32LE(0x06054b50); end.writeUInt32LE(zip64 ? 0xffffffff : size, 12); end.writeUInt32LE(zip64 ? 0xffffffff : from, 16);
  return Buffer.concat([local, path, data, central, path, extra, wide, end]);
}
const read = async (bytes: BlobPart, max = 1000) => Promise.all((await openZip(new Blob([bytes]))).map(async (e) => [e.name, new TextDecoder().decode(await e.read(max))]));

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

it("tells a ZIP by its first bytes", async () => {
  expect(await isZip(new Blob([zip([["a", "b"]])]))).toBe(true);
  expect(await isZip(new Blob(["{\"payload\":\"\",\"protected\":\"\"}"]))).toBe(false);
  expect(await isZip(new Blob(["PK"]))).toBe(false);
});
