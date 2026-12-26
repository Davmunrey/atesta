import { readFileSync } from "node:fs";
import { join } from "node:path";
import { load } from "js-yaml";
import pages from "@/content/frameworks.json";
import fixture from "@/content/landing-fixture.json";
import type { Evidence } from "./ens-story";

/**
 * What the public site says of each framework (landing-legal amendment A8), read from its pack at build
 * time (CLAUDE.md rules 9 and 10): which frameworks have a page is content, never a code path.
 * Build-time only: it reads the file system, so only server components and tests import it.
 */
export type Item = { id: string; label: string; title_es: string; title_en: string | null; source: string | null; /** What our own guide says to have ready, where the pack has one (A11). */ evidence: string | null };
export type Group = { prefix: string; title_es: string; title_en: string | null; items: Item[] };
export type Related = { pack: string; name: string; count: number };
export type MappingRow = { framework: string; items: Item[] };
export type FrameworkMapping = { control: { id: string; title_es: string; title_en: string }; rows: MappingRow[] };
export type FrameworkPageCatalog = {
  key: string; pack: string; href: string; source: string; count: number; groups: Group[]; related: Related[];
  /** The address of its self-check, and whether the sample rehearsal is of this framework (A10). */ check: string | null; example: boolean;
  scope: string; limits: string; /** The pack holds the official text, and not only references to it. */ official: boolean; mapping: FrameworkMapping;
};
export type ComparisonCatalog = { frameworks: (FrameworkRow & { source: string })[]; mapping: FrameworkMapping };
export type SelfCheck = { key: string; href: string; total: number; questions: { code: string; title: string; evidence: string }[] };
export type FrameworkRow = { key: string; pack: string; href: string; count: number };
/** A sheet of the home's story: a real requirement, whether the sample draws it and whether the shared control answers it. */
export type Sheet = { code: string; label: string; framework: string; sampled: boolean; shared: boolean };
export type HomeCatalog = {
  frameworks: FrameworkRow[]; sheets: Sheet[]; sample: { code: string; title: string }[];
  /** The two first things the official guide lists for the measure in question. */ guide: Evidence[]; /** What the guide lists for the whole sample, three per measure at most. */ requests: number;
};

type Requirement = { id: string; title_es: string; title_en: string | null; source: string; attributes: { official_text_es?: string; guidance_en?: string; expected_evidence?: { reviewed_by?: string | null; items: Evidence[] } } };
type Pack = { name: string; status: string; source: string; attributes: { groups_es: { prefix: string; title: string; title_en?: string }[]; scope_en: string; limitations_en: string } };
type Mapping = { requirement_id: string; control_id: string };

const CATALOG = join(process.cwd(), "../../catalog");
const REQUESTS = 3; // audit-rehearsal spec: the guide's items per measure
const read = <T>(catalog: string, path: string) => load(readFileSync(join(catalog, path), "utf8")) as T;
const packOf = (catalog: string, pack: string) => read<Pack>(catalog, `frameworks/${pack}/pack.yaml`);
const requirementsOf = (catalog: string, pack: string) => read<{ requirements: Requirement[] }>(catalog, `frameworks/${pack}/requirements.yaml`).requirements;
const mapped = (catalog: string, pack: string, control: string) =>
  new Set(read<{ mappings: Mapping[] }>(catalog, `frameworks/${pack}/mappings.yaml`).mappings.filter((m) => m.control_id === control).map((m) => m.requirement_id));

/** "c2.art9" and "c4s1.art24" read "art. 9" and "art. 24"; a code that is already a reference stays as it is. */
export const labelOf = (id: string) => id.replace(/^(?:c\d+(?:s\d+)?\.)?art/, "art. ");

/** The evidence a pack's own guide ends with, as a sentence. */
function evidenceOf(r: Requirement | undefined): string | null {
  const text = r?.attributes.guidance_en?.split(/\bEvidence: /)[1]?.trim();
  return text ? text.charAt(0).toUpperCase() + text.slice(1) : null;
}

function item(r: Requirement, home: string): Item {
  // A link that only repeats the framework's own page says nothing about this requirement.
  return { id: r.id, label: labelOf(r.id), title_es: r.title_es, title_en: r.title_en, source: r.source === home ? null : r.source, evidence: evidenceOf(r) };
}

/** The requirements one common control answers in each framework of the public site. */
function mapping(catalog: string, id: string): FrameworkMapping {
  const control = read<{ id: string; title_es: string; title_en: string }>(catalog, `controls/${id.replace("ctl.", "")}.yaml`);
  const rows = pages.map(({ pack }) => {
    const answers = mapped(catalog, pack, id);
    const { source } = packOf(catalog, pack);
    return { framework: pack, items: requirementsOf(catalog, pack).filter((r) => answers.has(r.id)).map((r) => item(r, source)) };
  });
  return { control: { id: control.id, title_es: control.title_es, title_en: control.title_en }, rows };
}

export const slugOf = (href: string) => href.split("/").at(-1)!;
export const frameworkSlugs = () => pages.filter((p) => p.href.startsWith("/frameworks/")).map((p) => slugOf(p.href));

export const checkSlugs = () => pages.filter((p) => p.check.length > 0).map((p) => slugOf(p.href));

/** The self-check's questions (A10): the pack's own title and the evidence its own guide ends with. */
export function loadSelfCheck(slug: string, catalog = CATALOG): SelfCheck {
  const page = pages.find((p) => p.href === `/frameworks/${slug}` && p.check.length > 0);
  if (!page) throw new Error(`No self-check is called ${slug}`);
  const requirements = new Map(requirementsOf(catalog, page.pack).map((r) => [r.id, r]));
  const questions = page.check.map((code) => {
    const r = requirements.get(code);
    const evidence = evidenceOf(r);
    if (!r?.title_en || !evidence) throw new Error(`${page.pack}: ${code} has no title or evidence in its guide`);
    return { code, title: r.title_en, evidence };
  });
  return { key: page.key, href: page.href, total: requirements.size, questions };
}

/** The frameworks side by side (A11): what a pack knows of each, and one control they share. */
export function loadComparison(catalog = CATALOG): ComparisonCatalog {
  return {
    frameworks: pages.map(({ key, pack, href }) => ({ key, pack, href, count: requirementsOf(catalog, pack).length, source: packOf(catalog, pack).source })),
    mapping: mapping(catalog, fixture.rehearsal.control),
  };
}

export function loadFrameworkPage(slug: string, catalog = CATALOG): FrameworkPageCatalog {
  const page = pages.find((p) => p.href === `/frameworks/${slug}`);
  if (!page) throw new Error(`No framework page is called ${slug}`);
  const pack = packOf(catalog, page.pack);
  if (pack.status !== "draft") throw new Error(`${page.pack} is no longer a draft: its page says that it is`);
  const requirements = requirementsOf(catalog, page.pack);
  const groups = pack.attributes.groups_es;
  // Each requirement goes under the longest prefix that fits it, once.
  const groupOf = (id: string) => groups.filter((g) => id === g.prefix || id.startsWith(`${g.prefix}.`)).sort((a, b) => b.prefix.length - a.prefix.length)[0]?.prefix;
  const orphan = requirements.find((r) => !groupOf(r.id));
  if (orphan) throw new Error(`${page.pack}: ${orphan.id} has no group`);
  return {
    key: page.key, pack: page.pack, href: page.href, source: pack.source, count: requirements.length,
    // "CC1 · Culture and governance" already carries its number.
    groups: groups.map((g) => ({ prefix: /^c\d/.test(g.prefix) || g.title.includes(" · ") ? "" : labelOf(g.prefix), title_es: g.title, title_en: g.title_en ?? null, items: requirements.filter((r) => groupOf(r.id) === g.prefix).map((r) => item(r, pack.source)) })).filter((g) => g.items.length > 0),
    related: page.related.map((key) => ({ pack: key, name: packOf(catalog, key).name, count: requirementsOf(catalog, key).length })),
    check: page.check.length > 0 ? `${page.href}/self-check` : null, example: page.pack === fixture.rehearsal.example.framework,
    scope: pack.attributes.scope_en, limits: pack.attributes.limitations_en,
    official: requirements.every((r) => r.attributes.official_text_es), mapping: mapping(catalog, fixture.rehearsal.control),
  };
}

/** `count` requirements of a pack in its own order: the ones the story needs, then an even spread of the rest. */
function sheetsOf(catalog: string, pack: string, count: number, sampled: readonly string[]): Sheet[] {
  const shared = mapped(catalog, pack, fixture.rehearsal.control);
  const all = requirementsOf(catalog, pack);
  const needed = all.filter((r) => sampled.includes(r.id) || shared.has(r.id));
  const rest = all.filter((r) => !needed.includes(r));
  const spare = count - needed.length;
  const kept = new Set([...needed, ...rest.filter((_, i) => Math.floor((i + 1) * spare / rest.length) > Math.floor(i * spare / rest.length))]);
  return all.filter((r) => kept.has(r)).map((r) => ({ code: r.id, label: labelOf(r.id), framework: pack, sampled: sampled.includes(r.id), shared: shared.has(r.id) }));
}

export function loadHome(catalog = CATALOG): HomeCatalog {
  const { sample, focus } = fixture.rehearsal;
  const asked = pages.find((p) => p.pack === fixture.rehearsal.framework); // the one whose official guide Atesta holds
  const requirements = new Map(requirementsOf(catalog, asked!.pack).map((r) => [r.id, r]));
  const evidence = (code: string) => {
    const expected = requirements.get(code)?.attributes.expected_evidence;
    if (!expected?.reviewed_by) throw new Error(`${code}: its evidence guide is missing or unreviewed`);
    return expected.items;
  };
  return {
    frameworks: pages.map(({ key, pack, href }) => ({ key, pack, href, count: requirementsOf(catalog, pack).length })),
    sheets: pages.flatMap((p) => sheetsOf(catalog, p.pack, p.sheets, p === asked ? sample : [])),
    sample: sample.map((code) => ({ code, title: requirements.get(code)!.title_es })),
    guide: evidence(focus).slice(0, 2).map(({ es, en, ref }) => ({ es, en, ref })),
    requests: sample.filter((code) => !fixture.story.pending.includes(code)).reduce((n, code) => n + Math.min(REQUESTS, evidence(code).length), 0),
  };
}
