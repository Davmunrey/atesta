import { readFileSync } from "node:fs";
import { expect, it } from "vitest";
import { pageMetadata } from "@/lib/page-metadata";
import { SITE } from "@/lib/site";
import messages from "../../messages/en.json";

// The picture of a shared link (launch-readiness spec, #801).
it("every public page names the image, with its size and what it says", () => {
  const home = { url: "/brand/share.png", width: 1200, height: 630, alt: "Grulla. Walk into the audit knowing what you will be asked." };
  expect(SITE.filter((p) => p.image).map((p) => p.path)).toEqual(["/frameworks/iso-27001/self-check"]);
  for (const { path, key, image: own } of SITE) {
    // A page with its own picture says its own title (landing-legal amendment A11).
    const image = own ? { ...home, url: `/brand/${own}.png`, alt: `Grulla. ${messages.meta[key].title}` } : home;
    expect(pageMetadata(path).openGraph, path).toMatchObject({ images: [image] });
    expect(pageMetadata(path).twitter, path).toMatchObject({ card: "summary_large_image", images: [image] });
  }
});

it("the file is a PNG of that size, light enough for the services that read it", () => {
  for (const name of ["share", ...SITE.flatMap((p) => p.image ?? [])]) {
    const png = readFileSync(`public/brand/${name}.png`);
    expect(png.subarray(1, 4).toString(), name).toBe("PNG");
    expect([png.readUInt32BE(16), png.readUInt32BE(20)], name).toEqual([1200, 630]);
    expect(png.length, name).toBeLessThan(300_000);
  }
});

it("was drawn with today's name and headline: after changing one, run scripts/share-image.ts and update this", () => {
  expect([messages.brand.name, messages.landing.headline, messages.landing.frameworksLine, messages.selfCheck.title, messages.public.selfCheckShare]).toMatchInlineSnapshot(`
    [
      "Grulla",
      "Walk into the audit knowing <hl>what you will be asked</hl>.",
      "ISO 27001, SOC 2, ENS, NIS2, DORA and GDPR.",
      "What could you show an <hl>{name}</hl> auditor tomorrow?",
      "Twelve questions. Free, and without an account.",
    ]
  `);
});
