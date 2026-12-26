import { expect, type Page, test } from "@playwright/test";
import { expectPolished, settled } from "@atesta/ui/e2e-polish";

/** The home's sheets: ENS measures and requirements of the other four frameworks (A8). */
const HOME_SHEETS = 80;

/**
 * Landing, part 1 (landing-legal spec, #308): no third party and no cookie before the visitor acts,
 * motion that rests on its final state, stops under reduced motion and never loops, and a stable
 * layout. Accessibility, overflow, text size and targets are in public-pages.spec.ts.
 */
test("the landing calls no third party and sets no cookie before the visitor acts", async ({ page, context }) => {
  const hosts = new Set<string>();
  page.on("request", (request) => hosts.add(new URL(request.url()).host));
  await page.goto("/");
  await expect(page.getByRole("heading", { level: 1 })).toHaveText("Walk into the audit knowing what you will be asked.");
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
  await expect(page.locator(".story-stage .story-tile")).toHaveCount(HOME_SHEETS);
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

test("the story follows the next scroll after the browser drops a frame (#800)", async ({ page }) => {
  // One animation frame that never comes, as Safari's engine did once in CI.
  await page.addInitScript(() => {
    const request = window.requestAnimationFrame.bind(window);
    const drop = { next: false, dropped: 0 };
    Object.assign(window, { frames: drop });
    window.requestAnimationFrame = (callback) => {
      if (!drop.next) return request(callback);
      drop.next = false;
      drop.dropped += 1;
      return request(() => undefined);
    };
  });
  await page.goto("/");
  const stage = page.locator(".story-stage");
  await readScene(page, "question");
  await expect(stage.locator(".rehearsal-asks")).toBeVisible();
  await page.evaluate(() => { (window as unknown as { frames: { next: boolean } }).frames.next = true; });
  await page.evaluate(() => window.scrollBy(0, 1));
  await expect.poll(() => page.evaluate(() => (window as unknown as { frames: { dropped: number } }).frames.dropped)).toBe(1);
  await readScene(page, "answer");
  await expect(stage.locator(".rehearsal-answers")).toBeVisible();
});

test("the sample is drawn, questioned and answered at each scene, on a phone and on a desktop (A8, #706)", async ({ page }) => {
  for (const [width, height] of [[375, 664], [390, 664], [1280, 800]] as const) {
    await page.setViewportSize({ width, height });
    await page.goto("/");
    const stage = page.locator(".story-stage");
    await expect(stage.locator(".story-tile")).toHaveCount(HOME_SHEETS);
    const tile = (selector: string) => stage.locator(`.story-tile${selector}`);
    /** A scene's card is whole: on screen, not cut, and clear of the copy and of the sample's sheets. */
    const whole = async (scene: string, selector: string) => {
      const card = stage.locator(selector);
      await expect(card, `${width}px ${scene}`).toBeVisible();
      const box = (await card.boundingBox())!;
      const copy = (await page.locator(`${sceneTop(scene)} .story-copy-inner`).boundingBox())!;
      expect(await card.evaluate((el) => el.scrollHeight - el.clientHeight), `${width}px ${scene} cut`).toBeLessThanOrEqual(1);
      expect(box.y >= 0 && box.y + box.height <= height, `${width}px ${scene} on screen`).toBe(true);
      expect(box.x >= copy.x + copy.width || box.y + box.height <= copy.y, `${width}px ${scene} over the copy`).toBe(true);
    };

    await readScene(page, "sample");
    await expect(tile('[data-tone="focus"]')).toHaveCount(10);
    await readScene(page, "question");
    await whole("question", ".rehearsal-asks");
    await readScene(page, "answer");
    await whole("answer", ".rehearsal-answers");
    await expect(tile('[data-status="missing"]')).toHaveCount(3);
    await readScene(page, "repeat");
    await whole("repeat", ".rehearsal-again");
    await expect(tile('[data-status="missing"]')).toHaveCount(0);
    // The last scene lays every sheet out by framework, on screen and clear of the copy.
    await readScene(page, "frameworks");
    const copy = (await page.locator(`${sceneTop("frameworks")} .story-copy-inner`).boundingBox())!;
    const boxes = await tile("").evaluateAll((els) => els.map((el) => { const b = el.getBoundingClientRect(); return [b.left, b.top, b.right, b.bottom] as const; }));
    for (const [left, top, right, bottom] of boxes) {
      expect(left >= 0 && right <= width && top >= 0 && bottom <= height, `${width}px sheet on screen`).toBe(true);
      expect(right <= copy.x || left >= copy.x + copy.width || bottom <= copy.y || top >= copy.y + copy.height, `${width}px sheet over the copy`).toBe(true);
    }
    await page.locator("#frameworks").evaluate((el) => window.scrollTo(0, el.getBoundingClientRect().top + window.scrollY));
    expect(await stage.evaluate((el) => el.getBoundingClientRect().bottom)).toBeLessThanOrEqual(1);
  }
});

test("a card over the stage is never cut on a short screen (#706)", async ({ page }) => {
  const cards = { "/": [["question", ".rehearsal-asks"], ["answer", ".rehearsal-answers"], ["repeat", ".rehearsal-again"]], "/ens": [["measure", ".story-card"]] } as const;
  test.setTimeout(120_000);
  await page.goto("/");
  await page.setViewportSize({ width: 1440, height: 800 });
  for (const [width, height] of [[320, 568], [360, 640], [375, 553], [1024, 600], [1280, 600]] as const) {
    await page.setViewportSize({ width, height });
    for (const [path, scenes] of Object.entries(cards)) {
      await page.goto(path);
      for (const [scene, selector] of scenes) {
        await readScene(page, scene);
        const card = page.locator(`.story-stage ${selector}`);
        const where = `${path} ${width}x${height} ${scene}`;
        await expect(card, where).toBeVisible();
        expect.soft(await card.evaluate((el) => el.scrollHeight - el.clientHeight), `${where} cut`).toBeLessThanOrEqual(1);
        const box = (await card.boundingBox())!;
        expect.soft(box.y >= 0 && box.y + box.height <= height, `${where} on screen`).toBe(true);
      }
    }
  }
});

test("the link to how it works lands on copy that can be read (A11)", async ({ page }) => {
  for (const [width, height] of [[360, 640], [1440, 900]] as const) {
    await page.setViewportSize({ width, height });
    await page.goto("/");
    await page.locator('.story-hero a[href="#how-it-works"]').click();
    await expect(page.locator("#how-it-works .story-tender-copy"), `${width} from the hero`).toHaveCSS("opacity", "1");
    await expect(page.locator("#sample-title")).toBeInViewport();
    await page.goto("/audit-rehearsal");
    await page.goto("/#how-it-works");
    await expect(page.locator("#how-it-works .story-tender-copy"), `${width} from another page`).toHaveCSS("opacity", "1");
  }
});

test("no text of the first scenes crosses a sheet, at any point of the scroll (A11)", async ({ page }) => {
  test.setTimeout(120_000);
  for (const [width, height] of [[360, 640], [390, 700], [1366, 650], [1440, 900]] as const) for (const path of ["/", "/ens"]) {
    await page.setViewportSize({ width, height });
    await page.goto(path);
    for (let screens = 0; screens <= 2.4; screens += 0.15) {
      await page.evaluate((y) => window.scrollTo(0, y), screens * height);
      await expect(page.locator(".story-stage")).toHaveAttribute("data-moving", "false");
      const crossed = await page.evaluate(() => {
        const seen = (el: Element | null): number => el ? Number(getComputedStyle(el).opacity) * seen(el.parentElement) : 1;
        const range = document.createRange();
        const sheets = [...document.querySelectorAll(".story-stage .story-tile")].filter((el) => seen(el) > 0.15).map((el) => el.getBoundingClientRect());
        return [...document.querySelectorAll(".story :is(h1, h2, a), .story p:not(.story-stage p)")].filter((el) => seen(el) > 0.15).filter((el) => {
          range.selectNodeContents(el);
          return [...range.getClientRects()].some((line) => sheets.some((s) => Math.min(line.right, s.right) - Math.max(line.left, s.left) > 3 && Math.min(line.bottom, s.bottom) - Math.max(line.top, s.top) > 3));
        }).map((el) => el.textContent!.slice(0, 40));
      });
      expect(crossed, `${path} ${width}x${height} at ${screens.toFixed(2)} screens`).toEqual([]);
    }
  }
});

test("the home's story moves sideways too, and nothing crosses the copy or another card on the way (A12, #868)", async ({ page }) => {
  test.setTimeout(120_000);
  for (const [width, height] of [[390, 760], [1280, 800]] as const) {
    await page.setViewportSize({ width, height });
    await page.goto("/");
    const film = await page.locator(".story-film").evaluate((el, by) => { const { top, bottom } = el.getBoundingClientRect(); return { from: top + scrollY - by, to: bottom + scrollY }; }, height * 0.4);
    const lefts = new Set<number>();
    for (let y = film.from; y <= film.to; y += height * 0.14) {
      await page.evaluate((top) => window.scrollTo(0, top), y);
      await expect(page.locator(".story-stage")).toHaveAttribute("data-moving", "false");
      const seen = await page.evaluate(() => {
        const opacity = (el: Element | null): number => el ? Number(getComputedStyle(el).opacity) * opacity(el.parentElement) : 1;
        const crosses = (a: DOMRect, b: DOMRect) => Math.min(a.right, b.right) - Math.max(a.left, b.left) > 3 && Math.min(a.bottom, b.bottom) - Math.max(a.top, b.top) > 3;
        const cards = [...document.querySelectorAll(".story-stage :is(.rehearsal-asks, .rehearsal-answers, .rehearsal-again)")].filter((el) => opacity(el) > 0.15).map((el) => el.getBoundingClientRect());
        // On a phone the copy leaves under the stage's ground, where nobody sees it.
        const under = document.querySelector(".story-ground")!.getBoundingClientRect().bottom;
        const range = document.createRange();
        const crossed = [...document.querySelectorAll(".story-film :is(h2, .story-copy p)")].filter((el) => {
          range.selectNodeContents(el);
          return [...range.getClientRects()].some((line) => line.bottom > under && cards.some((card) => crosses(line, card)));
        }).map((el) => el.textContent!.slice(0, 40));
        if (cards.some((a, i) => cards.slice(i + 1).some((b) => crosses(a, b)))) crossed.push("one card over another");
        if (document.documentElement.scrollWidth > innerWidth) crossed.push("the page scrolls sideways");
        return { crossed, lefts: cards.map((card) => Math.round(card.left)) };
      });
      expect(seen.crossed, `${width}x${height} at ${Math.round(y)}`).toEqual([]);
      for (const left of seen.lefts) lefts.add(left);
    }
    expect(Math.max(...lefts) - Math.min(...lefts), `${width}px travels sideways`).toBeGreaterThan(width * 0.5);
  }
});

test("the scenes can be read one after another while the story's script has not run (A12, #868)", async ({ page }) => {
  await page.route("**/*.js", (route) => route.abort());
  for (const [width, height] of [[390, 760], [1280, 800]] as const) {
    await page.setViewportSize({ width, height });
    await page.goto("/");
    const film = page.locator(".story-film");
    const { from, to } = await film.evaluate((el) => { const { top, bottom } = el.getBoundingClientRect(); return { from: top + scrollY, to: bottom + scrollY }; });
    for (let y = from; y < to; y += height * 0.25) {
      await page.evaluate((top) => window.scrollTo(0, top), y);
      const boxes = await film.locator("h2").evaluateAll((els) => els.map((el) => { const { top, bottom } = el.getBoundingClientRect(); return [top, bottom] as const; }));
      for (const [i, [, bottom]] of boxes.slice(0, -1).entries()) expect(boxes[i + 1]![0], `${width}px at ${Math.round(y)}`).toBeGreaterThanOrEqual(bottom);
    }
  }
});

test("copy that does not fit a short phone is read to its end before it passes (A12, #868)", async ({ page }) => {
  for (const [width, height] of [[320, 568], [360, 640], [375, 667]] as const) {
    await page.setViewportSize({ width, height });
    await page.goto("/");
    for (const scene of ["question", "answer"]) {
      const start = await page.locator(sceneTop(scene)).evaluate((el) => el.getBoundingClientRect().top + window.scrollY - innerHeight * 0.5);
      let read = false;
      for (let y = 0; y <= height * 0.75 && !read; y += height * 0.05) {
        await page.evaluate((top) => window.scrollTo(0, top), start + y);
        await expect(page.locator(".story-stage")).toHaveAttribute("data-moving", "false");
        const end = (await page.locator(`${sceneTop(scene)} .story-copy-inner > :last-child`).boundingBox())!;
        read = Math.abs(end.x) < width * 0.1 && end.y >= height * 0.5 && end.y + end.height <= height;
      }
      expect(read, `${width}x${height} ${scene}`).toBe(true);
    }
  }
});

test("the 73 measures follow their story on /ens, on a phone and on a desktop (#706)", async ({ page }) => {
  for (const [width, height] of [[390, 664], [1280, 800]] as const) {
    await page.setViewportSize({ width, height });
    await page.goto("/ens");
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

test("reduced motion, a very short screen and no scripting get both stories whole, still", async ({ page, browser }) => {
  const STORIES = { "/": ["sample", "question", "answer", "repeat", "frameworks"], "/ens": ["order", "category", "measure", "progress", "dossier"] };
  const still = async (target: Page, path: keyof typeof STORIES, where: string) => {
    await expect(target.locator(".story-stage"), where).toBeHidden();
    for (const scene of STORIES[path]) await expect(target.locator(`${sceneTop(scene)} .story-static`).first(), `${where} ${scene}`).toBeVisible();
    expect(await target.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth), where).toBe(0);
    const cut = await target.locator(".story-static .story-tile").evaluateAll((els) => els.filter((el) => el.scrollWidth > el.clientWidth + 1).map((el) => el.textContent));
    expect(cut, `${where} codes cut`).toEqual([]);
  };
  const context = await browser.newContext({ javaScriptEnabled: false, locale: "en-GB" });
  const plain = await context.newPage();
  for (const path of ["/", "/ens"] as const) {
    await page.emulateMedia({ reducedMotion: "reduce" });
    for (const width of [375, 1280]) {
      await page.setViewportSize({ width, height: 800 });
      await page.goto(path);
      await still(page, path, `${path} reduced ${width}`);
      if (path === "/ens") await expect(page.locator("[data-count]")).toHaveText("58");
      await expectPolished(page, `${path} reduced motion ${width}`);
    }
    await page.emulateMedia({ reducedMotion: "no-preference" });
    await page.setViewportSize({ width: 812, height: 375 });
    await page.goto(path);
    await still(page, path, `${path} landscape phone`);
    await plain.goto(path);
    await still(plain, path, `${path} without scripting`);
  }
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
