// @vitest-environment jsdom
import { existsSync, readdirSync, readFileSync } from "node:fs";
import { resolve } from "node:path";
import { render } from "@testing-library/react";
import { expect, it } from "vitest";
import { CONNECTOR_LOGOS, ConnectorLogo, logoFiles } from "@/components/connector-logo";

const root = resolve(import.meta.dirname, "../../../..");
const folder = resolve(root, "apps/web/public/connector-logos");

it("shows each logo from a file of its owner, whose terms are written down", () => {
  const notices = readFileSync(resolve(root, "THIRD_PARTY_NOTICES.md"), "utf8").split("\n");
  const files = Object.entries(CONNECTOR_LOGOS).flatMap(([key, { dark }]) => {
    expect(existsSync(resolve(root, `catalog/connectors/${key}.yaml`)), key).toBe(true);
    expect(notices.some((line) => line.startsWith(`| ${key} | `) && line.includes("https://")), key).toBe(true);
    return dark ? [`${key}.svg`, `${key}-dark.svg`] : [`${key}.svg`];
  });
  expect(readdirSync(folder).filter((f) => f !== "local").sort()).toEqual(files.sort());
});

it("offers the owner's dark version only where there is one", () => {
  const sources = (provider: string) => [...render(<ConnectorLogo provider={provider} />).container.querySelectorAll("source, img")]
    .map((e) => e.getAttribute("srcset") ?? e.getAttribute("src"));
  expect(sources("github")).toEqual(["/connector-logos/github-dark.svg", "/connector-logos/github.svg"]);
  expect(sources("netbird")).toEqual(["/connector-logos/netbird.svg"]);
});

it("uses a logo kept out of git when this build has its file", () => {
  const local = ["slack.svg", "datadog.svg", "datadog-dark.svg", "zoom.png"];
  expect(logoFiles("slack", local)).toEqual({ light: "/connector-logos/local/slack.svg", dark: undefined });
  expect(logoFiles("datadog", local)).toEqual({ light: "/connector-logos/local/datadog.svg", dark: "/connector-logos/local/datadog-dark.svg" });
  expect(logoFiles("zoom", local)?.light).toBe("/connector-logos/local/zoom.png");
  expect(logoFiles("github", ["github.png"])?.light).toBe("/connector-logos/github.svg");
});

it("keeps the folder of local logos out of git", () => {
  expect(readFileSync(resolve(root, ".gitignore"), "utf8").split("\n")).toContain("apps/web/public/connector-logos/local/");
});

it.each(["slack", "m365", "constructor"])("shows the neutral icon for %s when its file is missing", (provider) => {
  const { container } = render(<ConnectorLogo provider={provider} local={["zoom.png"]} />);
  expect(container.querySelector("img")).toBeNull();
  expect(container.querySelector("svg")).not.toBeNull();
});
