import { readFileSync } from "node:fs";
import { expect, it } from "vitest";
import { pageMetadata } from "@/lib/page-metadata";
import { SITE } from "@/lib/site";
import messages from "../../messages/en.json";

// The picture of a shared link (launch-readiness spec, #801).
it("every public page names the image, with its size and what it says", () => {
  const image = { url: "/brand/share.png", width: 1200, height: 630, alt: "Grulla. Walk into the audit knowing what you will be asked." };
  for (const { path } of SITE) {
    expect(pageMetadata(path).openGraph, path).toMatchObject({ images: [image] });
    expect(pageMetadata(path).twitter, path).toMatchObject({ card: "summary_large_image", images: [image] });
  }
});

it("the file is a PNG of that size, light enough for the services that read it", () => {
  const png = readFileSync("public/brand/share.png");
  expect(png.subarray(1, 4).toString()).toBe("PNG");
  expect([png.readUInt32BE(16), png.readUInt32BE(20)]).toEqual([1200, 630]);
  expect(png.length).toBeLessThan(300_000);
});

it("was drawn with today's name and headline: after changing one, run scripts/share-image.ts and update this", () => {
  expect([messages.brand.name, messages.landing.headline, messages.landing.frameworksLine]).toMatchInlineSnapshot(`
    [
      "Grulla",
      "Walk into the audit knowing <hl>what you will be asked</hl>.",
      "ENS, ISO 27001, NIS2, DORA and GDPR.",
    ]
  `);
});
