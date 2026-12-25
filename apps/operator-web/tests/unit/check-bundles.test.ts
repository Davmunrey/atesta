import { expect, it } from "vitest";
import { leaks, ownTexts, routes } from "../../scripts/check-bundles";

it("lists an export's routes without the root and error pages", () => {
  expect(routes(["index.html", "404.html", "_not-found.html", "team.html", "app/org.html", "x.js"])).toEqual(["/team", "/app/org"]);
});

it("keeps only long texts that the other app does not have", () => {
  const mine = { portal: { name: "Grulla operations portal", short: "Team" }, shared: { retry: "Try the request again now" } };
  const theirs = { app: { retry: "Try the request again now" } };
  expect(ownTexts([mine], [theirs])).toEqual(["Grulla operations portal"]);
});

it("catches a planted route and a planted text", () => {
  const files = { "index.html": "<p>hello</p>", "team.html": "", "_next/static/chunks/a.js": 'x="Grulla operations portal"' };
  expect(leaks(files, ["/team", "/log"], ["Grulla operations portal"])).toEqual([
    "route /team", '_next/static/chunks/a.js: "Grulla operations portal"']);
  expect(leaks({ "index.html": "" }, ["/team"], ["Grulla operations portal"])).toEqual([]);
});
