// @vitest-environment jsdom
import { readFileSync, readdirSync } from "node:fs";
import { join } from "node:path";
import { cleanup } from "@testing-library/react";
import { afterEach, expect, it } from "vitest";
import CookiesPage from "@/app/(public)/cookies/page";
import { renderWithProviders } from "./render";

// The cookies page names everything the web app keeps in a browser (launch-readiness spec, #777).
const REPO = join(import.meta.dirname, "../../../..");
/** The channel that tells other tabs of a sign-out: it stores nothing. */
const NOT_STORED = ["atesta_sign_out"];

function sources(dir: string, ending: RegExp): string[] {
  return readdirSync(join(REPO, dir), { recursive: true, withFileTypes: true })
    .filter((f) => f.isFile() && ending.test(f.name) && f.name !== "schema.d.ts")
    .map((f) => readFileSync(join(f.parentPath, f.name), "utf8"));
}
const found = (files: string[], pattern: RegExp) => [...new Set(files.flatMap((text) => [...text.matchAll(pattern)].map((m) => m[1]!)))];

afterEach(cleanup);

it("names every cookie of the API and every storage key of the web app", () => {
  const cookies = found(sources("apps/api/src/atesta_api/modules", /\.py$/), /^[A-Z_]*COOKIE = "(\w+)"/gm);
  const web = [...sources("apps/web/src", /\.tsx?$/), ...sources("packages/ui/src", /\.tsx?$/)];
  const keys = found(web, /["'`](atesta_[a-z0-9_]+(?::v\d+|:)?)(?:["'`]|\$\{)/g).filter((key) => !NOT_STORED.includes(key));
  expect(cookies.length).toBeGreaterThanOrEqual(5);
  expect(keys.length).toBeGreaterThanOrEqual(11);

  renderWithProviders(<CookiesPage />);
  const named = [...document.querySelectorAll("main code")].map((c) => c.textContent);
  expect([...cookies, ...keys].filter((name) => !named.includes(name))).toEqual([]);
});

it("no storage is used under a name written elsewhere", () => {
  const web = [...sources("apps/web/src", /\.tsx?$/), ...sources("packages/ui/src", /\.tsx?$/)];
  expect(web.flatMap((text) => text.match(/[sS]torage(?:\(\))?\??\.setItem\(\s*["'`][^"'`]*/g) ?? [])).toEqual([]);
});
