/**
 * Draws `public/brand/share.png`, the picture a chat or a social network shows beside a link to the
 * public site (launch-readiness spec, issue 801): the mark, the name and the home's headline on charcoal.
 * Run it by hand after a change of brand or headline: `node scripts/share-image.ts`.
 */
import { readFileSync } from "node:fs";
import { chromium } from "@playwright/test";
import messages from "../messages/en.json" with { type: "json" };

const file = (path: string) => readFileSync(new URL(path, import.meta.url));
const font = (name: string) => `url(data:font/woff2;base64,${file(`../../../packages/ui/src/styles/fonts/${name}`).toString("base64")})`;
const headline = messages.landing.headline.replace("<hl>", "<em>").replace("</hl>", "</em>");

// The colours are DESIGN.md's: charcoal ground, white text, mint for the key phrase.
const page = `<!doctype html><meta charset="utf-8"><style>
@font-face { font-family: Display; src: ${font("source-serif-4-latin-opsz-normal.woff2")}; font-weight: 200 900 }
@font-face { font-family: Text; src: ${font("figtree-latin-wght-normal.woff2")}; font-weight: 300 900 }
body { margin: 0; box-sizing: border-box; width: 1200px; height: 630px; padding: 72px 80px; background: #26282b; color: #fff;
  display: flex; flex-direction: column; justify-content: space-between }
header { display: flex; align-items: center; gap: 20px; font: 600 60px/1 Display }
svg { width: 96px; height: 96px; color: #fff }
svg circle { fill: #87d7be }
h1 { margin: 0; max-width: 1000px; font: 600 80px/1.1 Display; letter-spacing: -0.02em; text-wrap: balance }
em { font-style: normal; color: #87d7be }
p { margin: 0; font: 500 30px/1.3 Text; color: #f0f1f2 }
</style><header>${file("../public/brand/grulla-mark.svg").toString().replace(/ color="[^"]*"/, "")}${messages.brand.name}</header>
<h1>${headline}</h1><p>${messages.landing.frameworksLine}</p>`;

const browser = await chromium.launch({ executablePath: process.env.PW_CHROMIUM_PATH });
const tab = await browser.newPage({ viewport: { width: 1200, height: 630 } });
await tab.setContent(page);
await tab.evaluate(() => document.fonts.ready);
await tab.screenshot({ path: new URL("../public/brand/share.png", import.meta.url).pathname });
await browser.close();
