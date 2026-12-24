import { expect, type Page, test } from "@playwright/test";
import { expectPolished, settled } from "@atesta/ui/e2e-polish";

/**
 * Landing, part 1 (landing-legal spec, #308): no third party and no cookie before the visitor acts,
 * motion that rests on its final state, stops under reduced motion and never loops, and a stable
 * layout. Accessibility, overflow, text size and targets are in public-pages.spec.ts.
 */
test("the landing calls no third party and sets no cookie before the visitor acts", async ({ page, context }) => {
  const hosts = new Set<string>();
  page.on("request", (request) => hosts.add(new URL(request.url()).host));
  await page.goto("/");
  await expect(page.getByRole("heading", { level: 1 })).toHaveText("El ENS son 73 medidas. Atesta las pone en orden.");
  await page.waitForLoadState("networkidle");
  expect([...hosts]).toEqual(["localhost:3000"]);
  expect(await context.cookies()).toEqual([]);
});

test("motion stops under reduced motion and nothing runs after five seconds", async ({ page }) => {
  await page.emulateMedia({ reducedMotion: "reduce" });
  // Every transition or animation that starts is recorded from the first style on, so the check does
  // not depend on the frame it samples (#456). The web fonts are held until the page has rendered:
  // their swap changes every width set in `ch`, and that change must not animate either.
  await page.addInitScript(() => {
    const started: string[] = [];
    Object.assign(window, { motionStarted: started });
    for (const type of ["transitionrun", "animationstart"]) addEventListener(type, (event) => {
      const { propertyName, animationName } = event as TransitionEvent & AnimationEvent;
      started.push(`${propertyName ?? animationName} on <${(event.target as Element).tagName.toLowerCase()} class="${(event.target as Element).className}">`);
    }, true);
  });
  let rendered!: () => void;
  const fontsHeld = new Promise<void>((resolve) => { rendered = resolve; });
  await page.route(/\.woff2$/, async (route) => { await fontsHeld; await route.continue(); });
  await page.goto("/", { waitUntil: "domcontentloaded" }); // the load event waits for the held, preloaded fonts
  await expect(page.getByRole("figure").first()).toBeVisible();
  await page.evaluate(() => new Promise((resolve) => requestAnimationFrame(() => requestAnimationFrame(resolve)))); // a frame is on screen
  rendered();
  const live = await page.evaluate(async () => {
    await document.fonts.ready;
    // getAnimations() flushes style, so anything the swap starts exists now; two frames later its event has fired.
    const live = document.getAnimations().map((a) => `${(a as CSSTransition).transitionProperty ?? (a as CSSAnimation).animationName}`);
    await new Promise((resolve) => requestAnimationFrame(() => requestAnimationFrame(resolve)));
    return live;
  });
  expect(live, "live animations under reduced motion").toEqual([]);
  expect(await page.evaluate(() => (window as unknown as { motionStarted: string[] }).motionStarted), "motion started under reduced motion").toEqual([]);
  await page.unrouteAll();
  await page.emulateMedia({ reducedMotion: "no-preference" });
  await page.goto("/");
  await page.waitForTimeout(5_000);
  // Scroll timelines move only with the reader (A2); A4 removed the marquee, so nothing is exempt.
  const running = await page.evaluate(() => document.getAnimations().filter((a) => a.playState === "running"
    && a.timeline === document.timeline).map((a) => (a as CSSAnimation).animationName));
  expect(running).toEqual([]);
});

test("the layout stays put while the landing loads", async ({ page }) => {
  await page.goto("/");
  await page.waitForTimeout(3_000);
  const cls = await page.evaluate(() => new Promise<number>((resolve) => {
    let total = 0;
    new PerformanceObserver((list) => {
      for (const entry of list.getEntries() as (PerformanceEntry & { value: number; hadRecentInput: boolean })[]) if (!entry.hadRecentInput) total += entry.value;
    }).observe({ type: "layout-shift", buffered: true });
    setTimeout(() => resolve(total), 200);
  }));
  expect(cls).toBeLessThan(0.1);
});

test("a check that waits for the page to settle finds the story's tiles at rest", async ({ page }) => {
  // The tiles drop in for 1.1 s, moved by a script: document.getAnimations() does not list them.
  const tiles = () => page.locator(".story-stage .story-tile").evaluateAll((els) => els.map((el) => (el as HTMLElement).style.cssText));
  await page.goto("/", { waitUntil: "commit" }); // before the story has even started
  await expect(page.locator(".story-stage .story-tile")).toHaveCount(73);
  await settled(page);
  const first = await tiles();
  expect(first.filter((style) => !/opacity: 1(;|$)/.test(style)), "tiles still fading in").toEqual([]);
  await page.waitForTimeout(300);
  expect(await tiles()).toEqual(first);
});

const sceneTop = (scene: string) => `[data-scene="${scene}"]`;
/** Scrolls until a scene's copy is in place, and waits for the tiles to follow. */
async function readScene(page: Page, scene: string, extra = 0) {
  await page.locator(sceneTop(scene)).evaluate((el, by) => window.scrollTo(0, el.getBoundingClientRect().top + window.scrollY + innerHeight * by), extra);
  await expect.poll(() => page.evaluate(async () => {
    const read = () => [...document.querySelectorAll<HTMLElement>(".story-stage .story-tile")].map((t) => t.style.transform).join();
    const before = read();
    await new Promise((resolve) => setTimeout(resolve, 120));
    return before === read();
  })).toBe(true);
}

test("the tiles follow the story at each scene, on a phone and on a desktop", async ({ page }) => {
  for (const [width, height] of [[390, 664], [1280, 800]] as const) {
    await page.setViewportSize({ width, height });
    await page.goto("/");
    const stage = page.locator(".story-stage");
    await expect(stage.locator(".story-tile")).toHaveCount(73);
    const tile = (selector: string) => stage.locator(`.story-tile${selector}`);

    await readScene(page, "order");
    // Every tile is in its place, on screen, and none is over the copy.
    const copy = (await page.locator(`${sceneTop("order")} .story-copy-inner`).boundingBox())!;
    const boxes = await tile("").evaluateAll((els) => els.map((el) => { const b = el.getBoundingClientRect(); return [b.left, b.top, b.right, b.bottom] as const; }));
    for (const [left, top, right, bottom] of boxes) {
      expect(left >= 0 && right <= width && top >= 0 && bottom <= height, `${width}px tile on screen`).toBe(true);
      expect(right <= copy.x || left >= copy.x + copy.width || bottom <= copy.y || top >= copy.y + copy.height, `${width}px tile over the copy`).toBe(true);
    }

    await readScene(page, "category");
    await expect(tile('[data-off="true"]')).toHaveCount(5);
    await page.getByRole("radio", { name: "BÁSICA" }).check({ force: true });
    await expect(tile('[data-off="true"]')).toHaveCount(21);
    await expect(page.locator(`${sceneTop("category")} [role="status"]`)).toContainText("52");

    await readScene(page, "measure");
    await expect(stage.locator(".story-card")).toBeVisible();
    await expect(stage.locator(".story-dossier")).toBeHidden();

    await readScene(page, "progress", width < 1024 ? 0.35 : 0.95);
    await expect(page.locator("[data-count]")).toHaveText("58");
    await expect(tile('[data-status="missing"]')).toHaveCount(4);

    await readScene(page, "dossier");
    await expect(stage.locator(".story-dossier")).toBeVisible();
    await expect(stage.locator(".story-card")).toBeHidden();
    // The stage leaves with the story: nothing of it stays over the next section.
    await page.locator(".landing-cycle").evaluate((el) => window.scrollTo(0, el.getBoundingClientRect().top + window.scrollY));
    expect(await stage.evaluate((el) => el.getBoundingClientRect().bottom)).toBeLessThanOrEqual(1);
  }
});

test("the first screen carries the headline, the request and the loose measures", async ({ page }) => {
  for (const [width, height] of [[375, 667], [390, 664], [1024, 768], [1440, 900], [1920, 1080]] as const) {
    await page.setViewportSize({ width, height });
    await page.goto("/");
    const size = await page.getByRole("heading", { level: 1 }).evaluate((h) => parseFloat(getComputedStyle(h).fontSize));
    expect(size, `${width}px headline size`).toBeLessThanOrEqual(80);
    const request = (await page.locator(".story-hero .landing-cta").boundingBox())!;
    expect(request.y + request.height, `${width}px request above the fold`).toBeLessThan(height);
    await expect.poll(() => page.locator(".story-stage .story-tile").evaluateAll((els, h) => els.filter((el) => el.getBoundingClientRect().top < h && getComputedStyle(el).opacity === "1").length, height), `${width}px loose measures`).toBeGreaterThan(25);
  }
});

test("the landing shows no proof strip (amendment A5)", async ({ page }) => {
  await page.goto("/");
  await expect(page.locator(".proof-strip")).toHaveCount(0);
});

test("reduced motion, a very short screen and no scripting get the whole story, still", async ({ page, browser }) => {
  const still = async (target: Page, where: string) => {
    await expect(target.locator(".story-stage"), where).toBeHidden();
    for (const scene of ["order", "category", "measure", "progress", "dossier"]) await expect(target.locator(`${sceneTop(scene)} .story-static`), `${where} ${scene}`).toBeVisible();
    expect(await target.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth), where).toBe(0);
  };
  await page.emulateMedia({ reducedMotion: "reduce" });
  for (const width of [375, 1280]) {
    await page.setViewportSize({ width, height: 800 });
    await page.goto("/");
    await still(page, `reduced ${width}`);
    await expect(page.locator("[data-count]")).toHaveText("58");
    await expectPolished(page, `reduced motion ${width}`);
  }
  await page.emulateMedia({ reducedMotion: "no-preference" });
  await page.setViewportSize({ width: 812, height: 375 });
  await page.goto("/");
  await still(page, "landscape phone");
  const context = await browser.newContext({ javaScriptEnabled: false, locale: "es-ES" });
  const plain = await context.newPage();
  await plain.goto("/");
  await expect(plain.locator(".story-stage")).toBeHidden();
  await expect(plain.locator(`${sceneTop("order")} .story-static`)).toBeVisible();
  await context.close();
});

test("the assistant launcher stays clear of the hero on a phone and shows on ink", async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto("/");
  const launcher = page.locator(".assistant-launcher");
  const covers = await launcher.evaluate((el) => {
    if (getComputedStyle(el).opacity === "0") return false;
    const box = el.getBoundingClientRect();
    const hero = document.querySelector(".story-hero")!.getBoundingClientRect();
    return box.top < hero.bottom && box.bottom > hero.top;
  });
  expect(covers).toBe(false);
  // Keyboard users still reach it at the top of the page: focus shows it.
  await launcher.focus();
  await expect(launcher).toHaveCSS("opacity", "1");
  await launcher.blur();
  await page.locator(".landing-close").scrollIntoViewIfNeeded();
  await expect(launcher).toHaveCSS("opacity", "1");
  // On ink it keeps a light keyline, so it does not disappear into the band.
  expect(await launcher.evaluate((el) => getComputedStyle(el).boxShadow)).toContain("246, 247, 249");
});

test("the landing is polished at 1440 px, light and dark, and its LCP stays fast", async ({ page }) => {
  await page.setViewportSize({ width: 1440, height: 900 });
  for (const colorScheme of ["light", "dark"] as const) {
    await page.emulateMedia({ colorScheme });
    await page.goto("/");
    await expectPolished(page, `landing 1440 ${colorScheme}`);
  }
  const lcp = await page.evaluate(() => new Promise<number>((resolve) => {
    new PerformanceObserver((list) => { const entries = list.getEntries(); resolve(entries.at(-1)!.startTime); }).observe({ type: "largest-contentful-paint", buffered: true });
  }));
  expect(lcp).toBeLessThan(2500);
});
