// @vitest-environment jsdom
import { readdirSync, readFileSync } from "node:fs";
import { join, relative } from "node:path";
import { cleanup, fireEvent, screen, within } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import robots from "@/app/robots";
import sitemap from "@/app/sitemap";
import Seguridad from "@/app/(public)/security/page";
import { AuditorsPage } from "@/components/public/auditors-page";
import { ContactPage } from "@/components/public/contact-page";
import { HELP_TOPICS, HelpPage } from "@/components/public/help-page";
import { PageTitle } from "@/components/public/page-title";
import { RehearsalPage } from "@/components/public/rehearsal-page";
import { PublicHeader } from "@/components/public-header";
import { PublicFooter } from "@/components/public/public-footer";
import { checkSlugs, frameworkSlugs, loadHome } from "@/lib/catalog/frameworks";
import { pageMetadata } from "@/lib/page-metadata";
import { ORIGIN, SITE } from "@/lib/site";
import { securityTxt } from "../../scripts/security-txt";
import en from "../../messages/en.json";
import { renderWithProviders } from "./render";

/** The whole public site: its map, titles and new pages (landing-legal amendment A9, issues 711 to 714). */
let path = "/";
vi.mock("next/navigation", () => ({ usePathname: () => path }));
afterEach(cleanup);

const app = join(import.meta.dirname, "../../src/app");
const files = (dir: string): string[] => readdirSync(dir, { withFileTypes: true }).flatMap((e) => e.isDirectory() ? files(join(dir, e.name)) : e.name === "page.tsx" ? [join(dir, e.name)] : []);
const PAGES = ["(public)", "(guest)"].flatMap((group) => files(join(app, group)).map((file) => ({ route: `/${relative(join(app, group), join(file, "..")).replaceAll("\\", "/")}`, source: readFileSync(file, "utf8") })));

it("lists every page a search engine may show, and no page opened from a private link", () => {
  const listed = SITE.map((p) => p.path);
  const open = PAGES.filter((p) => !p.source.includes("robots: { index: false }")).flatMap((p) => p.route.includes("[slug]") ? (p.route.endsWith("/self-check") ? checkSlugs() : frameworkSlugs()).map((slug) => p.route.replace("[slug]", slug)) : [p.route]);
  expect(listed.toSorted()).toEqual(open.toSorted());
  for (const route of ["/invite", "/training", "/report", "/unsubscribe", "/signin", "/supplier-questionnaire", "/evidence", "/trust"]) expect(listed).not.toContain(route);
  expect(sitemap().map((e) => e.url)).toEqual(listed.map((p) => `${ORIGIN}${p}`));
});

it("points robots.txt at the map, keeps the console out and lets private-link pages say noindex", () => {
  const { rules, sitemap: map } = robots();
  expect(map).toBe(`${ORIGIN}/sitemap.xml`);
  expect(rules).toMatchObject({ disallow: ["/app", "/auth", "/api"] });
  // One address for the site: security.txt already names it.
  expect(securityTxt(new Date("2026-12-25T00:00:00Z"))).toContain(`Canonical: ${ORIGIN}/`);
});

it("gives each page its own title and description in, short enough for a result", () => {
  const messages = en;
  const all = Object.values(messages.meta);
  expect(Object.keys(messages.meta).toSorted()).toEqual(SITE.map((p) => p.key).toSorted());
  expect(new Set(all.map((m) => m.title)).size).toBe(all.length);
  expect(new Set(all.map((m) => m.description)).size).toBe(all.length);
  expect(all.filter((m) => m.title.length > 70 || m.description.length > 170)).toEqual([]);
  expect(all.filter((m) => !m.title.includes("Grulla") && !/· Grulla$/.test(m.title))).toEqual([]);
});

it("serves Spanish metadata with a canonical address, and refuses a page missing from the map", () => {
  expect(pageMetadata("/ens")).toMatchObject({ title: en.meta.ens.title, alternates: { canonical: "/ens" } });
  expect(() => pageMetadata("/nope")).toThrow("content/pages.json");
});

it("changes the browser's title with the language, and leaves an unlisted page alone", () => {
  path = "/auditors/";
  renderWithProviders(<PageTitle />);
  expect(document.title).toBe(en.meta.auditors.title);
  cleanup();
  path = "/signin";
  document.title = "x";
  renderWithProviders(<PageTitle />);
  expect(document.title).toBe("x");
});

it("reaches every listed page from the menu or the footer", () => {
  renderWithProviders(<><PublicHeader /><PublicFooter /></>);
  const linked = new Set([...document.querySelectorAll("a")].map((a) => a.getAttribute("href")!.split("#")[0]));
  expect(SITE.map((p) => p.path).filter((p) => !linked.has(p))).toEqual([]);
});

it("/audit-rehearsal states the rules and the limits of audit-rehearsal.md", () => {
  renderWithProviders(<RehearsalPage catalog={loadHome()} />);
  expect(screen.getAllByRole("heading", { level: 1 })).toHaveLength(1);
  const limits = document.getElementById("limits")!.textContent;
  for (const claim of ["It does not predict your audit's result", "It uses no AI", "nonconformity", "external auditor"]) expect(limits).toContain(claim);
  expect(document.getElementById("questions")!.textContent).toContain("exist only for the ENS");
});

it("/auditors says what the role cannot do", () => {
  renderWithProviders(<AuditorsPage />);
  const section = document.getElementById("permissions")!;
  expect(within(section).getByText("Get in after the end date")).toBeTruthy();
  expect(within(section).getAllByRole("listitem")).toHaveLength(6);
});

it("/contact gives four reasons, each with its mailbox, and promises a reply time only to customers (owner, 2026-12-25)", () => {
  const { container } = renderWithProviders(<ContactPage />);
  const mails = [...container.querySelectorAll<HTMLAnchorElement>("a[href^='mailto:']")].map((a) => a.getAttribute("href")!.split("?")[0]);
  expect(mails).toEqual(["mailto:hello@atesta.cloud", "mailto:hello@atesta.cloud", "mailto:security@atesta.cloud", "mailto:hello@atesta.cloud"]);
  expect(securityTxt(new Date())).toContain("mailto:security@atesta.cloud");
  expect([...container.querySelectorAll(".contact-reasons li")].filter((li) => /\d+ (hours|days?|h)\b|working day/.test(li.textContent!)).map((li) => li.id)).toEqual(["customer"]);
});

it("/help keeps the anchors the console links to, and every topic answers", () => {
  renderWithProviders(<HelpPage />);
  expect(HELP_TOPICS.map((t) => t.id)).toEqual(["start", "people", "measures", "evidence", "auditor", "trial", "leaving"]);
  for (const { id, questions } of HELP_TOPICS) {
    expect(document.getElementById(id)!.querySelectorAll("details")).toHaveLength(questions.length);
    expect(Object.keys(en.help.topics[id]).filter((k) => k !== "title")).toEqual([...questions]);
  }
  // The help names the button of the console as it is written there (#705).
  expect(document.getElementById("leaving")!.textContent).toContain(en.settings.exportFiles);
});


it("/security and /contact send a security flaw to the mailbox security.txt names", () => {
  const { container } = renderWithProviders(<><ContactPage /><Seguridad /></>);
  expect([...container.querySelectorAll("a[href^='mailto:security@atesta.cloud']")]).toHaveLength(2);
  for (const messages of [en]) expect(messages.security.report.body).not.toMatch(/without technical/);
});

it("lets a visitor answer a sample rehearsal: what is missing becomes a task, with no score and nothing sent (#722)", () => {
  const sent = vi.fn();
  vi.stubGlobal("fetch", sent);
  renderWithProviders(<RehearsalPage catalog={loadHome()} />);
  const section = document.getElementById("try")!;
  const result = within(section).getByRole("status");
  const questions = within(section).getAllByRole("group");
  expect(questions).toHaveLength(4);
  expect(result.textContent).toContain("You have not answered yet.");
  fireEvent.click(within(questions[0]!).getByRole("radio", { name: "I cannot show it" }));
  expect(result.textContent).toContain("Answered 1 of 4. You cannot show 1.");
  expect(within(result).getByText("Show that the accounts in “Third quarter” were removed")).toBeTruthy();
  // Changing the answer takes the task back.
  for (const q of questions) fireEvent.click(within(q).getByRole("radio", { name: "I can show it" }));
  expect(within(result).queryByRole("listitem")).toBeNull();
  expect(result.textContent).toContain("You could show it all");
  expect(result.textContent).not.toMatch(/%|pass|fit\b/i);
  fireEvent.click(within(section).getByRole("button", { name: "Start again" }));
  expect(within(section).queryAllByRole("radio", { checked: true })).toHaveLength(0);
  expect(sent).not.toHaveBeenCalled();
  vi.unstubAllGlobals();
});
