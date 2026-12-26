/**
 * Draws the pictures in `public/brand` that a chat or a social network shows beside a link to the public
 * site (launch-readiness spec, issue 801): the mark, the name and a headline on charcoal. `share.png` has the
 * home's; a page with an `image` in `content/pages.json` has its own (landing-legal amendment A11). It also draws
 * `src/app/apple-icon.png`, the icon of the site on an iPhone's home screen.
 * Run it by hand after a change of brand or headline: `node scripts/share-image.ts`.
 */
import { readFileSync } from "node:fs";
import { chromium } from "@playwright/test";
import messages from "../messages/en.json" with { type: "json" };

const file = (path: string) => readFileSync(new URL(path, import.meta.url));
const font = (name: string) => `url(data:font/woff2;base64,${file(`../../../packages/ui/src/styles/fonts/${name}`).toString("base64")})`;
const marked = (text: string) => text.replace("<hl>", "<em>").replace("</hl>", "</em>");
const mark = file("../public/brand/grulla-mark.svg").toString().replace(/ color="[^"]*"/, "");
const { selfCheck, public: site } = messages;
const cards = {
  "share": [messages.landing.headline, messages.landing.frameworksLine],
  "share-iso-27001-self-check": [selfCheck.title.replace("{name}", site.nav.names.iso27001), site.selfCheckShare],
};

// The colours are DESIGN.md's: charcoal ground, white text, mint for the key phrase.
const card = ([title, line]: string[]) => `<!doctype html><meta charset="utf-8"><style>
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
</style><header>${mark}${messages.brand.name}</header>
<h1>${marked(title!)}</h1><p>${line}</p>`;
const icon = `<!doctype html><style>body { margin: 0; display: grid; place-items: center; height: 180px; background: #26282b; color: #fff }
svg { width: 132px; height: 132px } svg circle { fill: #87d7be }</style>${mark}`;

const browser = await chromium.launch({ executablePath: process.env.PW_CHROMIUM_PATH });
const tab = await browser.newPage({ viewport: { width: 1200, height: 630 } });
const draw = async (content: string, path: string) => {
  await tab.setContent(content);
  await tab.evaluate(() => document.fonts.ready);
  await tab.screenshot({ path: new URL(path, import.meta.url).pathname });
};
for (const [name, words] of Object.entries(cards)) await draw(card(words), `../public/brand/${name}.png`);
await tab.setViewportSize({ width: 180, height: 180 });
await draw(icon, "../src/app/apple-icon.png");
await browser.close();
