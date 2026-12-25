// @vitest-environment jsdom
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { cleanup, fireEvent, screen, within } from "@testing-library/react";
import { load } from "js-yaml";
import { afterEach, expect, it, vi } from "vitest";
import { LandingPage } from "@/components/landing/landing-page";
import { layoutRehearsal, REHEARSAL_SCENES } from "@/components/landing/rehearsal-layout";
import { IncidentView } from "@/components/landing/moment-views";
import { PublicHeader } from "@/components/public-header";
import { legalEntity } from "@/content/legal-entity";
import fixture from "@/content/landing-fixture.json";
import { loadHome } from "@/lib/catalog/frameworks";
import en from "../../messages/en.json";
import { legalIssues } from "../../scripts/check-legal";
import { renderWithProviders } from "./render";

// The home (landing-legal spec, L6; amendment A8, issue 706: an audit rehearsal tells it).
vi.mock("next/navigation", () => ({ usePathname: () => "/" }));
afterEach(cleanup);

const WEB = join(import.meta.dirname, "../..");
const CATALOG = join(WEB, "../../catalog");
const catalog = loadHome(CATALOG);
const landing = () => renderWithProviders(<LandingPage catalog={catalog} />);
const yaml = <T,>(path: string) => load(readFileSync(join(CATALOG, path), "utf8")) as T;
type Requirement = { id: string; title_es: string; source: string; attributes: Record<string, unknown> };

function words(value: unknown): number {
  if (typeof value === "string") return value.split(/\s+/).filter((w) => /[\p{L}\p{N}]/u.test(w)).length;
  if (value && typeof value === "object") return Object.entries(value).filter(([key]) => key !== "view").reduce((n, [, v]) => n + words(v), 0);
  return 0;
}

// Amendment A8: the rehearsal, a row for each framework and three more registers.
it("keeps the marketing copy within 1100 words, product views excluded", () => {
  const messages = en;
  expect(words(messages.landing)).toBeLessThanOrEqual(1100);
  expect(words(messages.landing)).toBeGreaterThan(300);
});

it("tells an audit rehearsal, then the frameworks, the registers, the readers and the doubts", () => {
  landing();
  expect(screen.getAllByRole("heading", { level: 2 }).map((h) => h.textContent)).toEqual([
    "The auditor picks the sample. You do not.", "It asks what nobody had checked", "Every gap gets a name and a date",
    "Repeat the sample and see what you have fixed", "Record it once and it counts in six frameworks", "A page for each framework",
    "Everything else, in the same place", "Why Grulla, depending on your role", "Before you write to us", "Bring your next audit and we will rehearse it with you",
  ]);
  expect([...document.querySelectorAll<HTMLElement>("[data-scene]")].map((el) => el.dataset.scene)).toEqual([...REHEARSAL_SCENES]);
});

it("leads with the audit, names the six frameworks and asks for access by email", () => {
  landing();
  expect(screen.getByRole("heading", { level: 1 }).textContent).toBe("Walk into the audit knowing what you will be asked.");
  expect(screen.getByText("ISO 27001, SOC 2, ENS, NIS2, DORA and GDPR.")).toBeTruthy();
  const requests = screen.getAllByRole("link", { name: "Request access" });
  expect(requests).toHaveLength(2);
  for (const link of requests) expect(link.getAttribute("href")).toBe(`mailto:${legalEntity.email}?subject=Access%20to%20Grulla`);
  expect(document.querySelector(screen.getByRole("link", { name: "See a rehearsal" }).getAttribute("href")!)).toBeTruthy();
});

it("draws the sheets from the packs: six frameworks, the ten of the sample, and the ones a shared control answers", () => {
  const { sheets, frameworks } = catalog;
  expect(sheets).toHaveLength(80);
  expect(new Set(sheets.map((s) => `${s.framework} ${s.code}`)).size).toBe(80);
  expect(sheets.filter((s) => s.sampled).map((s) => s.code).sort()).toEqual([...fixture.rehearsal.sample].sort());
  for (const { pack, count } of frameworks) {
    const ids = yaml<{ requirements: Requirement[] }>(`frameworks/${pack}/requirements.yaml`).requirements.map((r) => r.id);
    expect(count).toBe(ids.length);
    for (const s of sheets.filter((x) => x.framework === pack)) expect(ids).toContain(s.code);
    const answers = yaml<{ mappings: { requirement_id: string; control_id: string }[] }>(`frameworks/${pack}/mappings.yaml`).mappings.filter((m) => m.control_id === fixture.rehearsal.control).map((m) => m.requirement_id);
    expect(sheets.filter((s) => s.framework === pack && s.shared).map((s) => s.code).sort(), pack).toEqual([...new Set(answers)].sort());
    expect(answers.length, pack).toBeGreaterThan(0);
  }
});

it("asks in the console's own words, and counts what it shows", () => {
  landing();
  const scene = (name: string) => document.querySelector<HTMLElement>(`[data-scene="${name}"]`)!;
  expect(scene("question").textContent).toContain("decided to remove 2 accounts with no record of what became of them. What shows that they no longer have access?");
  const guide = yaml<{ requirements: Requirement[] }>("frameworks/ens_rd311_2022/requirements.yaml").requirements.find((r) => r.id === fixture.rehearsal.focus)!.attributes.expected_evidence as { items: { en: string }[] };
  expect(scene("question").textContent).toContain(guide.items[0]!.en);
  expect(scene("answer").querySelectorAll(".rehearsal-answers li")).toHaveLength(4);
  // Nine of the ten are declared, and each has at least three things in the guide or fewer.
  expect(scene("answer").textContent).toContain(`10 measures, 4 objections to your records and ${catalog.requests} requests from the guide`);
  expect(scene("answer").textContent).toContain(en.rehearsals.answer.missing);
  expect(scene("repeat").querySelectorAll("s")).toHaveLength(fixture.rehearsal.solved.length);
});

it("promises no result, says where the guide's requests exist, and hides the stage from assistive technology", () => {
  landing();
  expect(screen.getByText(/it does not predict the audit's result/)).toBeTruthy();
  expect(screen.getByText(/That part exists only for the ENS today/)).toBeTruthy();
  expect(screen.getByText(/Fixed rules, no AI and no grade/)).toBeTruthy();
  expect(screen.getByText(/^No\. Grulla prepares your requirements/)).toBeTruthy();
  expect(screen.getByText(/Most mappings between frameworks and controls are drafts, awaiting review by a specialist/)).toBeTruthy();
  expect(screen.getByText(/^Coming soon, with read-only permissions/)).toBeTruthy();
  expect(screen.getByText(/^It is not open to the public yet/)).toBeTruthy();
  expect(document.querySelector(".story-rail")!.getAttribute("aria-hidden")).toBe("true");
});

it("places every sheet inside the stage, off the copy, at any size", () => {
  const tiles = catalog.sheets.map((s) => ({ group: s.framework, sampled: s.sampled }));
  const groups = catalog.frameworks.map((f) => f.pack);
  for (const [width, height, heroBottom] of [[360, 640, 480], [390, 664, 470], [768, 1024, 520], [1024, 768, 560], [1440, 900, 620], [1920, 1080, 700]] as const) {
    const stage = layoutRehearsal(tiles, groups, { width, height, heroBottom, inkBottom: 300 });
    const r = stage.region;
    for (const scene of ["question", "frameworks"] as const) {
      const seen = stage.scenes[scene].filter((p) => p.opacity > 0);
      expect(seen).toHaveLength(scene === "question" ? 10 : 80);
      expect(new Set(seen.map((p) => `${Math.round(p.x)},${Math.round(p.y)}`)).size, `${width} ${scene}`).toBe(seen.length);
      for (const p of seen) {
        expect(p.x, `${width} ${scene}`).toBeGreaterThanOrEqual(r.x - 1);
        expect(p.x + stage.tile.width, `${width} ${scene}`).toBeLessThanOrEqual(r.x + r.width + 1);
        expect(p.y + stage.tile.height, `${width} ${scene}`).toBeLessThanOrEqual(r.y + r.height + 1);
      }
    }
    if (!stage.wide) for (const p of stage.scenes.hero) expect(p.y, `${width}`).toBeGreaterThan(heroBottom);
  }
});

it("draws the sample between its copy and the pile, and no resting sheet covers another", () => {
  const tiles = catalog.sheets.map((s) => ({ group: s.framework, sampled: s.sampled }));
  const groups = catalog.frameworks.map((f) => f.pack);
  // Where the copy ends at rest, as Chromium lays it out.
  for (const [width, height, inkBottom] of [[360, 640, 478], [390, 700, 455], [768, 1024, 420], [1024, 768, 295], [1280, 600, 287], [1366, 650, 298], [1440, 900, 331], [1920, 1080, 352]] as const) {
    const stage = layoutRehearsal(tiles, groups, { width, height, heroBottom: height * 0.7, inkBottom });
    // The box a sheet takes on screen: it turns and grows from its centre.
    const box = (p: (typeof stage.scenes.sample)[number]) => {
      const a = Math.abs(p.turn) * Math.PI / 180;
      const [w, h] = [stage.tile.width * p.scale / 2, stage.tile.height * p.scale / 2];
      const [across, down] = [w * Math.cos(a) + h * Math.sin(a), w * Math.sin(a) + h * Math.cos(a)];
      const [x, y] = [p.x + stage.tile.width / 2, p.y + stage.tile.height / 2];
      return { left: x - across, right: x + across, top: y - down, bottom: y + down };
    };
    const where = `${width}x${height}`;
    const drawn = stage.scenes.sample.filter((_, i) => tiles[i]!.sampled).map(box);
    expect(drawn).toHaveLength(10);
    expect(Math.min(...drawn.map((b) => b.top)), where).toBeGreaterThan(inkBottom);
    for (const scene of ["hero", "sample"] as const) {
      const boxes = stage.scenes[scene].map(box);
      const covered = boxes.flatMap((b, i) => boxes.slice(i + 1).filter((c) => Math.min(b.right, c.right) - Math.max(b.left, c.left) > 2 && Math.min(b.bottom, c.bottom) - Math.max(b.top, c.top) > 2));
      expect(covered, `${where} ${scene}`).toEqual([]);
    }
  }
});

it("links each framework to its page and calls them all drafts", () => {
  landing();
  const section = screen.getByRole("heading", { level: 2, name: "A page for each framework" }).closest("section")!;
  expect(within(section.querySelector("ul")!).getAllByRole("link").map((a) => [a.querySelector("strong")!.textContent, a.getAttribute("href")])).toEqual([
    ["ISO 27001", "/frameworks/iso-27001"], ["SOC 2", "/frameworks/soc-2"], ["ENS", "/ens"], ["NIS2", "/frameworks/nis2"], ["DORA", "/frameworks/dora"], ["GDPR", "/frameworks/gdpr"]]);
  expect(within(section).getByRole("link", { name: "Compare them side by side" }).getAttribute("href")).toBe("/frameworks");
  expect(section.textContent).toContain("73 requirements");
  expect(en.landing.frameworks.note).toMatch(/^All of them are drafts, awaiting qualified review/);
  for (const pack of [...catalog.frameworks.map((f) => f.pack), "lopdgdd"]) expect(yaml<{ status: string }>(`frameworks/${pack}/pack.yaml`).status, `${pack} is no longer a draft: change the note`).toBe("draft");
});

it("shows the ENS incident duty, art. 33.7 of RD 311/2022, with no invented deadline", () => {
  renderWithProviders(<IncidentView />);
  const view = screen.getByRole("figure");
  expect(view.textContent).toContain("art. 33.7");
  expect(view.textContent).toContain("INCIBE-CERT");
  expect(view.textContent).not.toMatch(/NIS2|2022\/2555|Vence|\b\d+ ?h\b/);
  expect(view.querySelector(".li-bar, .li-clock")).toBeNull();
});

it("says how the trial works and gives no price, which is the owner's to set (L6)", () => {
  for (const m of [en]) {
    expect(m.landing.questions.cost.a).toMatch(/14/);
    expect(JSON.stringify(m.landing)).not.toMatch(/€|EUR|\$\d/);
  }
});

it("closes by saying what happens after writing to us", () => {
  landing();
  const close = screen.getByRole("heading", { level: 2, name: "Bring your next audit and we will rehearse it with you" }).closest("section")!;
  expect(within(close).getByText(/Tell us which frameworks you are being asked for and we will show you a rehearsal with sample data/)).toBeTruthy();
  expect(within(close).getByText(legalEntity.email)).toBeTruthy();
});

it("renders the English home completely", () => {
  landing();
  expect(screen.getByRole("heading", { level: 1 }).textContent).toBe("Walk into the audit knowing what you will be asked.");
  expect(screen.getAllByRole("heading", { level: 2 })).toHaveLength(10);
  expect(document.querySelector('[data-scene="question"]')!.textContent).toContain("Periodic reviews of access permissions.");
});

// The critique's lines (A4): a sober, direct tone has no taglines, puns or plan wording.
const BANNED = [
  "El ENS no cabe en una hoja de cálculo", "Tu próxima auditoría, preparada", "Míralo con tus propias measures",
  "Lo que Grulla puede tocar", "Sin fuente, no hay answer", "Según el plan", "según tu plan", "Un año de ENS",
  "does not fit in a spreadsheet", "Your next audit, prepared", "See it with your own measures", "What Grulla can touch, ",
  "No source, no answer", "By plan", "more by plan", "A year of ENS",
];
it("keeps the replaced lines out of the messages", () => {
  const messages = en;
  const text = JSON.stringify(messages);
  for (const line of BANNED) expect(text, line).not.toContain(line);
});

it("never breaks body text inside a word, and keeps figures and headlines in their limits", () => {
  const base = readFileSync(join(WEB, "../../packages/ui/src/styles/base.css"), "utf8");
  const css = readFileSync(join(WEB, "src/styles/landing.css"), "utf8");
  const tokens = readFileSync(join(WEB, "../../packages/ui/src/styles/tokens.css"), "utf8");
  // Public pages break a word only when it cannot fit; the console keeps `anywhere` for long names.
  expect(base).toMatch(/\.landing :is\(h1, h2, p, li\) \{ overflow-wrap: break-word; \}/);
  expect(base).toMatch(/text-wrap: pretty/);
  // Nothing overshoots: no cubic-bezier with a y control point above 1.
  for (const [, , y1, , y2] of tokens.matchAll(/cubic-bezier\(([\d.]+), ([\d.]+), ([\d.]+), ([\d.]+)\)/g)) {
    expect(Number(y1)).toBeLessThanOrEqual(1);
    expect(Number(y2)).toBeLessThanOrEqual(1);
  }
  // The hero headline stops at 5rem (DESIGN.md).
  for (const [, max] of css.matchAll(/\.landing-title[^{]*\{[^}]*font-size: clamp\([^,]+,[^,]+, ([\d.]+)rem\)/g)) expect(Number(max)).toBeLessThanOrEqual(5);
});

it("names every ENS measure in the product views exactly as the catalog does", () => {
  const ens = yaml<{ requirements: Requirement[] }>("frameworks/ens_rd311_2022/requirements.yaml").requirements;
  const names = new Map(ens.map((r) => [r.id, r.title_es]));
  expect(fixture.origin).toBe("illustrative");
  for (const item of fixture.attention) expect(names.get(item.code), item.code).toBe(item.title_es);
  expect(fixture.counts.total).toBe(names.size);
});

it("puts the brand lockup, sign-in and the access request in the landing header", () => {
  renderWithProviders(<PublicHeader />);
  const home = screen.getByRole("link", { name: "Back to Grulla home" });
  expect(home.querySelector("svg[aria-hidden='true']")).toBeTruthy();
  expect(screen.getByRole("link", { name: "Sign in" }).getAttribute("href")).toBe("/auth/login");
  expect(screen.getByRole("link", { name: "Request access" }).getAttribute("href")).toBe(`mailto:${legalEntity.email}`);
});

it("blocks a release while any legal field is still a placeholder", () => {
  expect(legalIssues(legalEntity)).toEqual(["name", "nif", "address", "registry"]);
  expect(legalEntity.email).toBe("hello@atesta.cloud");
  expect(legalIssues({ name: "A", nif: "B", address: "C", registry: "D", email: "pendiente@atesta.invalid" })).toEqual(["email"]);
});

it("shows the other registers with the console's own columns and states, labelled once (A7, issue 685)", () => {
  landing();
  const section = document.querySelector<HTMLElement>(".landing-breadth")!;
  expect(within(section).getAllByText("Sample data")).toHaveLength(1);
  const tabs = within(section).getAllByRole("tab");
  expect(tabs.map((x) => x.textContent)).toEqual(["Plan", "Risks", "Suppliers", "Policies", "Internal audits", "Continuity", "Governance", "Privacy", "Monthly report"]);
  // Every view is in the page, the first one showing, so nothing depends on a script but the choice.
  const panels = [...section.querySelectorAll<HTMLElement>("[role=tabpanel]")];
  expect(panels.map((p) => p.hidden)).toEqual([false, ...Array<boolean>(8).fill(true)]);
  const columns = { 0: en.plan.kinds.corrective_action, 1: en.risks.residual, 2: en.routines.suppliers.criticality, 3: en.routines.policies.unapproved, 4: en.routines.audits.findings, 5: en.routines.continuity.rto, 6: en.governance.objectives.target, 7: en.privacy.impactColumn, 8: en.report.worse };
  for (const [i, column] of Object.entries(columns)) expect(panels[Number(i)]!.textContent).toContain(column);
  // The risk levels are the method's own words.
  const levels = yaml<{ risks: { en: string }[] }>("risk_methods/magerit_v3.yaml").risks;
  for (const risk of Object.values(en.landing.view.breadth.risks)) expect(levels.map((l) => l.en)).toContain(risk.level);
});

it("moves between the registers with the keyboard, selection following focus", () => {
  landing();
  const tab = (name: string) => screen.getByRole("tab", { name });
  tab("Risks").focus();
  for (const [key, name] of [["ArrowRight", "Risks"], ["ArrowDown", "Suppliers"], ["End", "Monthly report"], ["ArrowDown", "Plan"], ["ArrowUp", "Monthly report"], ["Home", "Plan"]] as const) {
    fireEvent.keyDown(document.activeElement!, { key });
    expect(document.activeElement).toBe(tab(name));
    expect(tab(name).getAttribute("aria-selected")).toBe("true");
    expect(screen.getByRole("tabpanel").getAttribute("aria-labelledby")).toBe(tab(name).id);
    expect(screen.getAllByRole("tab").filter((x) => x.tabIndex === 0)).toEqual([tab(name)]);
  }
  fireEvent.keyDown(document.activeElement!, { key: "a" });
  fireEvent.keyDown(document.activeElement!, { key: "ArrowLeft", altKey: true }); // the browser's "back"
  expect(tab("Plan").getAttribute("aria-selected")).toBe("true");
  fireEvent.click(tab("Continuity"));
  expect(screen.getByRole("tabpanel").textContent).toContain("The last test had problems");
});

it("keeps the sample report in step with the other views", () => {
  landing();
  fireEvent.click(screen.getByRole("tab", { name: "Monthly report" }));
  const text = screen.getByRole("tabpanel").textContent!;
  expect(text).toContain(`${fixture.counts.implemented} of ${fixture.counts.total} measures implemented`);
  expect(text).toContain("approve 1 continuity plan and treat or accept 1 risk above the limit");
});

it("says why Grulla to a company, a consultancy and an auditor", () => {
  landing();
  const section = screen.getByRole("heading", { level: 2, name: "Why Grulla, depending on your role" }).closest("section")!;
  expect(within(section).getAllByRole("heading", { level: 3 })).toHaveLength(3);
  expect(within(section).getByRole("link", { name: "Grulla for consultancies" }).getAttribute("href")).toBe("/consultancies");
});

it("sends whoever has ISO 27001 to its self-check (A10)", () => {
  landing();
  expect(screen.getByRole("link", { name: "Is it ISO 27001? Take the free self-check first" }).getAttribute("href")).toBe("/frameworks/iso-27001/self-check");
});
