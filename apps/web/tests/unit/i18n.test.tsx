// @vitest-environment jsdom
/** Guards on the texts a person reads (english-only spec). */
import { readdirSync, readFileSync, statSync } from "node:fs";
import { join } from "node:path";
import { cleanup, screen } from "@testing-library/react";
import { createTranslator } from "next-intl";
import { afterEach, describe, expect, it, vi } from "vitest";
import { CatalogPreparation, RequirementGuidance, SourceCoverage } from "@/components/catalog-preparation";
import { FrameworkDetailView } from "@/components/framework-detail";
import { LOCALE } from "@atesta/ui/i18n/locale";
import { percent } from "@atesta/ui/format";
import en from "../../messages/en.json";
import { framework, preparationFramework } from "../fixtures/framework";
import { renderWithProviders, stubApi } from "./render";

afterEach(() => { cleanup(); vi.unstubAllGlobals(); });

function leaves(tree: object, prefix = ""): [string, string][] {
  return Object.entries(tree).flatMap(([key, value]) => {
    const path = prefix ? `${prefix}.${key}` : key;
    return value !== null && typeof value === "object" ? leaves(value as object, path) : [[path, String(value)] as [string, string]];
  });
}

function sources(dir: string): string[] {
  return readdirSync(dir).flatMap((name) => {
    const path = join(dir, name);
    return statSync(path).isDirectory() ? sources(path) : path.endsWith(".tsx") ? [path] : [];
  });
}
const SRC = join(__dirname, "../../src");
const UI = join(__dirname, "../../../../packages/ui/src"); // shared components (ADR-017)

describe("messages", () => {
  const COUNTS = /\{(count|total|shown|evaluated|expected|assessed|applies|implemented|partial|notApplicable|days|requirements|controls)\}/;

  it("every counted message has plural forms", () => {
  const messages = en;
    const missing = leaves(messages).filter(([, value]) => COUNTS.test(value) && !value.includes(", plural,")).map(([key]) => key);
    expect(missing).toEqual([]);
  });

  it.each([[1, "1 available requirement"], [2, "2 available requirements"]] as const)("%d requirements", (count, text) => {
    const t = createTranslator({ locale: LOCALE, messages: en });
    expect(t("preparation.requirementsCount", { count })).toBe(text);
  });

  it("no component writes user-facing text inline", () => {
    const offenders = [SRC, UI].flatMap(sources).flatMap((file) => {
      const code = readFileSync(file, "utf8").replace(/\{\/\*[\s\S]*?\*\/\}/g, "");
      const text = [...code.matchAll(/>([^<>{}()?:=&|;`]*[A-Za-zÀ-ÿ]{2,}[^<>{}()?:=&|;`]*)</g)].map((m) => m[1]!.trim());
      const attrs = [...code.matchAll(/\b(aria-label|title|placeholder|alt)="([^"]*[A-Za-zÀ-ÿ]{2,}[^"]*)"/g)].map((m) => m[2]!);
      return [...text, ...attrs].filter(Boolean).map((t) => `${file.replace(SRC, "src")}: ${t}`);
    });
    expect(offenders).toEqual([]);
  });

  it("percentages come from the locale, never from a hand-written sign", () => {
    // A number shown as a percentage, built by hand; CSS lengths (`${x}%` in style) are not text.
    const offenders = [SRC, UI].flatMap(sources).filter((file) => /\} %`|format\.number\([^`]*\)\}%/.test(readFileSync(file, "utf8")));
    expect(offenders).toEqual([]);
  });
});

describe("formats", () => {
  it("formats a score in the locale's percent style", () => {
    expect(percent("es", 45.25)).toBe("45,3\u00a0%"); // a Spanish document; Intl keeps the sign on the number's line
    expect(percent(LOCALE, 45.25)).toBe("45.3%");
    expect(percent(LOCALE, 100)).toBe("100%");
  });
});

describe("official text published only in Spanish", () => {
  it("marks fallback titles as Spanish and says once that they are official", async () => {
    stubApi({ "GET /api/v1/orgs/primary/frameworks/synthetic_alpha": [200, {
      ...framework, requirements: framework.requirements.map((r) => ({ ...r, title_en: null })),
    }] });
    renderWithProviders(<FrameworkDetailView orgId="primary" frameworkKey="synthetic_alpha" />);
    const title = await screen.findByText(framework.requirements[0]!.title_es!);
    expect(title.closest("[lang]")?.getAttribute("lang")).toBe("es");
    expect(screen.getAllByText(/official Spanish text/)).toHaveLength(1);
  });
});

describe("official text (content model v2)", () => {
  const eu = { official_text_es: "Texto oficial en español.", official_text_en: "Official English text.", section: "Artículo 21", source_sha256: "b".repeat(64) };

  it("shows the official English text", () => {
    stubApi({});
    renderWithProviders(<RequirementGuidance guidance={eu} />);
    expect(screen.getByText("Official English text.").closest("[lang]")!.getAttribute("lang")).toBe("en");
    expect(screen.queryByRole("table")).toBeNull(); // no selection table without selection rules
  });

  it("falls back to the Spanish text, marked as such, when no official English exists", () => {
    stubApi({});
    renderWithProviders(<RequirementGuidance guidance={{ ...eu, official_text_en: null }} />);
    expect(screen.getByText("Texto oficial en español.").closest("[lang]")!.getAttribute("lang")).toBe("es");
  });

  it("shows a licensed standard's guide as Grulla's, never as official text", () => {
    stubApi({});
    const { container } = renderWithProviders(<RequirementGuidance guidance={{ section: "A.5.1", guidance_es: "Guía propia.\n\nEvidencia: acta.", guidance_en: "Own guide.\n\nEvidence: minutes." }} />);
    expect(screen.getByRole("heading", { name: "Grulla guide" })).toBeTruthy();
    expect(screen.getByText("Own guide.")).toBeTruthy();
    expect(screen.getByText("Evidence: minutes.")).toBeTruthy();
    expect(screen.getByText(/not the text of the standard/)).toBeTruthy();
    expect(container.querySelector("blockquote, details")).toBeNull();
  });

  it("shows a text published only in English beside the guide, each one labelled", () => {
    stubApi({});
    renderWithProviders(<RequirementGuidance guidance={{ section: "1", guidance_es: "Guía propia.", guidance_en: "Own guide.", official_text_en: "The publisher's words.", source_sha256: "b".repeat(64) }} />);
    expect(screen.getByRole("heading", { name: "Grulla guide" })).toBeTruthy();
    expect(screen.getByText("The publisher's words.").closest("blockquote")!.getAttribute("lang")).toBe("en");
    expect(screen.getByText(/The official text is below/)).toBeTruthy();
    expect(screen.queryByText(/not the text of the standard/)).toBeNull();
  });

  it("says whose text it is and on what terms", () => {
    stubApi({});
    renderWithProviders(<CatalogPreparation context={preparationFramework.catalog_context!} requirements={1} controls={0} license="Synthetic licence." />);
    expect(screen.getByText("Synthetic licence.")).toBeTruthy();
  });

  it("lists every unit of the source, imported or excluded with its reason", () => {
    stubApi({});
    renderWithProviders(<SourceCoverage coverage={{ source: "Synthetic act", entries: [
      { units: ["art20", "art21.1-4"], status: "covered", requirements: ["a", "b", "c"] },
      { units: ["art1", "annex3", "da2", "dt"], status: "excluded", reason_es: "Motivo sintético.", reason_en: "Synthetic reason." },
    ] }} />);
    expect(screen.getByText("2 parts imported as requirements and 4 excluded with their reasons.")).toBeTruthy();
    expect(screen.getByText("Art. 20, Art. 21.1-4")).toBeTruthy();
    expect(screen.getByText("imported: 3 requirements")).toBeTruthy();
    expect(screen.getByText("Art. 1, Annex III, Additional provision 2, Transitional provision")).toBeTruthy();
    expect(screen.getByText("Synthetic reason.")).toBeTruthy();
  });
});
