import type { components } from "@/lib/api/schema";
import type { DossierExtract } from "@/components/dossier-view";
import type { Dossier } from "@/lib/api/dossier";
import type { ZipEntry } from "@/lib/document/unzip";

export type CopyKey = components["schemas"]["CopyKey"];
/** What was signed, format 1 (verifiable-dossier spec). It stays readable for good. */
export type VerifiedCopy = {
  format: 1; organization: string; prepared_by: { name: string; contact: string } | null;
} & ({ contents: "complete"; dossier: Dossier } | { contents: "applicability"; dossier: DossierExtract });

/** Only `authentic` carries content: nothing from a file whose signature does not hold is ever shown. */
export type CopyCheck =
  | { state: "authentic"; copy: VerifiedCopy; sha256: string }
  | { state: "newer"; sha256: string }
  | { state: "changed" | "unknownKey" | "notACopy" };

/** A dossier takes a few hundred kilobytes and an uploaded document 25 MB at most; past this it is something else, and is not read. */
export const MAX_COPY_BYTES = 30_000_000;
const PART = /^[A-Za-z0-9_-]+$/;

function bytes(part: string): Uint8Array<ArrayBuffer> {
  const text = atob(part.replace(/-/g, "+").replace(/_/g, "/"));
  return Uint8Array.from(text, (c) => c.charCodeAt(0));
}
const json = (part: string): unknown => JSON.parse(new TextDecoder("utf-8", { fatal: true }).decode(bytes(part)));
const isRecord = (x: unknown): x is Record<string, unknown> => typeof x === "object" && x !== null && !Array.isArray(x);

/** The SHA-256 of some bytes, in hexadecimal. */
export async function sha256Hex(data: BufferSource): Promise<string> {
  return Array.from(new Uint8Array(await crypto.subtle.digest("SHA-256", data)), (b) => b.toString(16).padStart(2, "0")).join("");
}

/** The three parts of the file and its key id, or null when it is not a verifiable copy. */
function parts(text: string) {
  try {
    const file = JSON.parse(text) as unknown;
    if (!isRecord(file)) return null;
    const { payload, protected: header, signature } = file;
    if (![payload, header, signature].every((p) => typeof p === "string" && PART.test(p))) return null;
    const named = json(header as string);
    if (!isRecord(named) || named.typ !== "dossier-copy" || named.alg !== "ES256" || typeof named.kid !== "string") return null;
    return { payload: payload as string, header: header as string, signature: bytes(signature as string), kid: named.kid };
  } catch {
    return null;
  }
}

/** Checks a copy against Grulla's public keys, in this browser: a JSON Web Signature, ES256 (ADR-021). */
export async function checkCopy(text: string, keys: CopyKey[]): Promise<CopyCheck> {
  const file = parts(text);
  if (!file) return { state: "notACopy" };
  const jwk = keys.find((k) => k.kid === file.kid);
  if (!jwk) return { state: "unknownKey" };
  const curve = { name: "ECDSA", namedCurve: "P-256" };
  const key = await crypto.subtle.importKey("jwk", { kty: jwk.kty, crv: jwk.crv, x: jwk.x, y: jwk.y }, curve, false, ["verify"]);
  const signed = new TextEncoder().encode(`${file.header}.${file.payload}`);
  if (!await crypto.subtle.verify({ name: "ECDSA", hash: "SHA-256" }, key, file.signature, signed)) return { state: "changed" };
  const sha256 = await sha256Hex(bytes(file.payload));
  const copy = json(file.payload) as VerifiedCopy; // signed by Grulla, so it has the shape of its format
  return copy.format === 1 ? { state: "authentic", copy, sha256 } : { state: "newer", sha256 };
}

export type ListedDocument = { name: string; collectedAt: string; blocked: boolean; measures: string[] };

/** The uploaded documents that a copy lists, by their SHA-256, and the measures each supports. */
export function documentsOf(dossier: Dossier | DossierExtract): Map<string, ListedDocument[]> {
  const found = new Map<string, Map<string, ListedDocument>>();
  for (const r of "requirements" in dossier ? dossier.requirements : []) for (const c of r.controls) for (const e of c.evidence) {
    if (e.sha256 === null || e.file_name === null) continue;
    const same = found.get(e.sha256) ?? new Map<string, ListedDocument>();
    const key = `${e.file_name} ${e.collected_at}`;
    const entry = same.get(key) ?? { name: e.file_name, collectedAt: e.collected_at, blocked: false, measures: [] };
    entry.blocked ||= e.scan_status === "threats_found";
    if (!entry.measures.includes(r.code)) entry.measures.push(r.code);
    found.set(e.sha256, same.set(key, entry));
  }
  return new Map([...found].map(([sha256, same]) => [sha256, [...same.values()]]));
}

/** The copy inside an auditor's package (auditor-package spec), also when somebody packed it again in a folder. */
const COPY_FILE = "verifiable-copy.json";
export function packedCopy(entries: ZipEntry[]): ZipEntry | undefined {
  const depth = (e: ZipEntry) => e.name.split("/").length;
  return entries.filter((e) => e.name.split("/").at(-1) === COPY_FILE).sort((a, b) => depth(a) - depth(b))[0];
}

export type Packed = { here: ListedDocument[]; missing: ListedDocument[]; foreign: string[]; total: number };

/** Each file that travels with a copy against the ones that the copy lists, byte for byte. Their names decide nothing. */
export async function comparePacked(dossier: Dossier | DossierExtract, files: ZipEntry[], progress: (done: number) => boolean): Promise<Packed | null> {
  const listed = documentsOf(dossier);
  const seen = new Set<string>();
  const foreign: string[] = [];
  for (const [i, file] of files.entries()) { // one at a time: each is held whole in memory
    if (!progress(i)) return null; // nobody is waiting any more
    const sha256 = await file.read(MAX_COPY_BYTES).then(sha256Hex, () => null);
    if (sha256 !== null && file.hidden) continue; // it holds what it says, and nothing after it
    if (sha256 !== null && listed.has(sha256)) seen.add(sha256);
    else foreign.push(file.name);
  }
  const all = [...listed];
  return { total: all.length, foreign, here: all.filter(([s]) => seen.has(s)).flatMap(([, x]) => x), missing: all.filter(([s]) => !seen.has(s)).map(([, x]) => x[0]!) };
}

/** In groups of eight, so two people can compare it out loud or against a printed page. */
export const inGroups = (sha256: string) => sha256.match(/.{1,8}/g)?.join(" ") ?? sha256;
