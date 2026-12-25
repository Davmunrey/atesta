import AxeBuilder from "@axe-core/playwright";
import { type Page, expect } from "@playwright/test";

/**
 * The polish bar shared by every Atesta web app's e2e specs (ui-polish spec; ADR-017): no axe violation of
 * any impact, nothing scrolls sideways (inside table regions too), no interface text under 13 px,
 * standalone targets 44 px on a phone, no text squeezed to a letter per line.
 */
/** Waits until no animation or transition runs: a control fading in (180ms opacity) is not its final contrast. */
export async function settled(page: Page) {
  // Finite, time-based animations only: scroll timelines rest with the reader, and the landing's
  // marquee loops by design behind its own pause button (landing-legal amendment A2).
  // Motion a script drives is in no list, so its element says so itself: `data-moving`, "true" from
  // the server on, which also covers a page that has not started it yet (#651).
  await page.waitForFunction(() => document.getAnimations().every((a) => a.playState !== "running"
    || a.timeline !== document.timeline || a.effect?.getTiming().iterations === Infinity)
    && [...document.querySelectorAll('[data-moving="true"]')].every((el) => !el.checkVisibility()));
}

export async function expectPolished(page: Page, where: string) {
  // From the top: elsewhere the sticky bar covers part of whatever is under it, and axe counts that
  // control as too small. Two frames later the page has heard of the scroll (#656).
  await page.evaluate(async () => {
    window.scrollTo({ top: 0, behavior: "instant" });
    await new Promise((resolve) => requestAnimationFrame(() => requestAnimationFrame(resolve)));
  });
  await settled(page);
  const { violations } = await new AxeBuilder({ page }).withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa", "wcag22aa"]).analyze();
  expect(violations.map((v) => `${v.id}: ${v.nodes.map((n) => n.target.join(" ")).join(", ")}`), where).toEqual([]);
  const found = await page.evaluate(() => {
    const issues: string[] = [];
    const width = document.documentElement.clientWidth;
    if (document.documentElement.scrollWidth > width) issues.push(`page ${document.documentElement.scrollWidth} > ${width}`);
    for (const region of document.querySelectorAll<HTMLElement>("main .table-region")) {
      if (region.scrollWidth > region.clientWidth + 1) issues.push(`table region ${region.getAttribute("aria-label")} scrolls sideways`);
    }
    const visible = (el: Element) => { const r = el.getBoundingClientRect(); return r.width > 0 && r.height > 0 && getComputedStyle(el).visibility !== "hidden"; };
    for (const el of document.querySelectorAll("body *")) {
      const own = [...el.childNodes].some((n) => n.nodeType === Node.TEXT_NODE && n.textContent!.trim() !== "");
      // A column left with no width prints its value one letter per line, and neither axe nor the scroll check sees it (#692). Its box can be 0 wide.
      const box = el.getBoundingClientRect(), size = parseFloat(getComputedStyle(el).fontSize);
      if (own && el.checkVisibility() && el.closest("svg") === null && box.width < size * 1.5 && box.height > size * 6) {
        issues.push(`text squeezed to a letter per line: ${el.tagName.toLowerCase()} "${el.textContent!.trim().slice(0, 30)}"`);
      }
      if (own && visible(el) && el.closest("svg") === null && parseFloat(getComputedStyle(el).fontSize) < 13) {
        issues.push(`text under 13px: ${el.tagName.toLowerCase()} "${el.textContent!.trim().slice(0, 30)}"`);
      }
    }
    if (width < 600) {
      const standalone = "main a:not(p a):not(li > span a):not(td a), main button, main summary, main select, main input:not([type=checkbox]):not([type=radio]), header button";
      for (const el of document.querySelectorAll<HTMLElement>(standalone)) {
        const r = el.getBoundingClientRect();
        if (visible(el) && getComputedStyle(el).display !== "inline" && r.height < 43.5) issues.push(`target under 44px: ${el.tagName.toLowerCase()} "${(el.textContent || el.getAttribute("aria-label") || "").trim().slice(0, 30)}" ${Math.round(r.height)}px`);
      }
    }
    return issues;
  });
  expect(found, where).toEqual([]);
}
