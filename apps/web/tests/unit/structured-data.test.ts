import { expect, it } from "vitest";
import { homeStructuredData } from "@/lib/structured-data";
import en from "../../messages/en.json";

it("says who Atesta is with the page's own texts, and claims no price, rating or customer (#776)", () => {
  const text = homeStructuredData();
  const data = JSON.parse(text) as { "@graph": Record<string, unknown>[] };
  expect(data["@graph"].map((node) => node["@type"])).toEqual(["Organization", "WebSite", "SoftwareApplication"]);
  for (const node of data["@graph"]) expect(node.name).toBe(en.brand.name);
  expect(data["@graph"][2]!.description).toBe(en.meta.home.description);
  expect(text).not.toMatch(/offers|price|aggregateRating|review|<|\[PENDING\]/i);
});
