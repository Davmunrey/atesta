import { readFileSync } from "node:fs";
import { join } from "node:path";
import { load } from "js-yaml";
import { loadEnsCatalog } from "./ens";

/**
 * The ENS story's catalog content (landing-legal amendments A4 and A6), read at build time so no
 * official text is typed by hand (CLAUDE.md rule 10): one measure with its clause, and the 73 with
 * their groups. Build-time only: it reads the file system, so only server components and tests import it.
 */
type GuideRef = { guide: string; edition: string; section: string; page: number };
export type Evidence = { es: string; en: string; ref: GuideRef };
export type HeroMeasure = { code: string; title: string; section: string; source: string; paragraphs: string[]; level: string; rule: string; evidence: Evidence[] };
/** One of the 73 measures in the story (A6): its official group and whether the selection table names
 *  it for BÁSICA, MEDIA and ALTA, counting every dimension at the category's own level. */
export type StoryMeasure = { code: string; group: "org" | "op" | "mp"; applies: [boolean, boolean, boolean] };
export type StoryCatalog = { measures: StoryMeasure[]; groups: { prefix: "org" | "op" | "mp"; title: string }[] };
export type EnsStoryCatalog = { measure: HeroMeasure; story: StoryCatalog };

/** The hero's measure: authentication, from reinforcement R8 (two factors from uncontrolled zones,
 *  such as the Internet) to its clause, which is highlighted. R8 applies at every level. */
const MEASURE = { code: "op.acc.6", from: "Refuerzo R8-", to: "– [op.acc.6.r8.1]", level: "MEDIO" };

type Requirement = { id: string; title_es: string; title_en: string | null; source: string; attributes: Record<string, unknown> };

const read = <T>(catalog: string, path: string) => load(readFileSync(join(catalog, path), "utf8")) as T;
const requirements = (catalog: string, pack: string) => read<{ requirements: Requirement[] }>(catalog, `frameworks/${pack}/requirements.yaml`).requirements;

function heroMeasure(catalog: string): HeroMeasure {
  const r = requirements(catalog, "ens_rd311_2022").find((x) => x.id === MEASURE.code);
  if (!r) throw new Error(`${MEASURE.code} is missing from the ENS pack`);
  const text = String(r.attributes.official_text_es).split("\n\n");
  const start = text.findIndex((p) => p.startsWith(MEASURE.from));
  const end = text.findIndex((p) => p.startsWith(MEASURE.to));
  if (start < 0 || end < start) throw new Error(`${MEASURE.code}: the excerpt is no longer in the official text`);
  const rule = (r.attributes.selection_rules as { level: string; rule: string }[]).find((x) => x.level === MEASURE.level)?.rule;
  // Only reviewed guides reach a public page; the reviewer's name stays in the catalog.
  const expected = r.attributes.expected_evidence as { reviewed_by?: string | null; items: Evidence[] } | undefined;
  if (!rule || !expected?.reviewed_by) throw new Error(`${MEASURE.code}: the proposal rule changed or the evidence guide is unreviewed`);
  const evidence = expected.items.map(({ es, en, ref }) => ({ es, en, ref }));
  return { code: r.id, title: r.title_es, section: String(r.attributes.section), source: r.source, paragraphs: text.slice(start, end + 1), level: MEASURE.level, rule, evidence };
}

/** The rules are the ones /ens prints: "n.a." means the table does not ask for the measure. */
function story(catalog: string): StoryCatalog {
  const { frameworks } = loadEnsCatalog(catalog);
  const prefix = (value: string) => value as StoryMeasure["group"];
  return {
    groups: frameworks.map((f) => ({ prefix: prefix(f.prefix), title: f.title })),
    measures: frameworks.flatMap((f) => f.groups.flatMap((g) => g.measures.map((m): StoryMeasure => {
      if (m.rules.some((rule) => rule === "")) throw new Error(`${m.code}: the selection table has no rule for a category`);
      const [basic, medium, high] = m.rules;
      return { code: m.code, group: prefix(f.prefix), applies: [basic !== "n.a.", medium !== "n.a.", high !== "n.a."] };
    }))),
  };
}

export function loadEnsStory(catalog = join(process.cwd(), "../../catalog")): EnsStoryCatalog {
  return { measure: heroMeasure(catalog), story: story(catalog) };
}
