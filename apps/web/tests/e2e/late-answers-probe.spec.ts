import { expect, test } from "@playwright/test";

// Temporary (#709): what the browser does with a click it loses. Removed before the pull request.
for (const kind of ["record-use", "audit-questions"]) test(`probe ${kind}`, async ({ page }) => {
  await page.goto("/app");
  await page.waitForURL(/localhost:9000/);
  await page.locator("input[name=email]").fill(`late-${crypto.randomUUID()}@example.test`);
  await page.locator("input[name=code]").fill("123456");
  await page.getByRole("button").click();
  await expect(page.getByLabel("Nombre de la organización")).toBeVisible();
  const made = await page.request.post("/api/v1/orgs", { data: { name: "Organización puntual" }, headers: { Origin: "https://localhost:3000" } });
  const org = (await made.json()).id as string;
  await page.addInitScript(() => {
    const log: string[] = []; (window as unknown as { log: string[] }).log = log;
    let pressed: Element | null = null;
    const say = (s: string) => log.push(`${Math.round(performance.now())} ${s}`);
    const name = (n: EventTarget | null) => n instanceof Element ? `${n.tagName}.${n.className}`.slice(0, 60) : String(n);
    for (const type of ["pointerdown", "mousedown", "mousemove", "dragstart", "selectstart", "pointercancel", "pointerup", "mouseup", "click", "auxclick", "contextmenu", "blur", "close", "cancel", "resize", "scroll"])
      window.addEventListener(type, (e) => {
        if (type === "mousedown") pressed = e.target as Element;
        const m = e as MouseEvent;
        const box = pressed?.getBoundingClientRect();
        say(`${type} ${name(e.target)} at=${m.clientX},${m.clientY} button=${m.button} detail=${m.detail} pressedConnected=${pressed?.isConnected} box=${box ? [box.x, box.y, box.width, box.height].map(Math.round).join(",") : "-"}`);
      }, true);
    new MutationObserver((all) => { for (const m of all) for (const [w, list] of [["+", m.addedNodes], ["-", m.removedNodes]] as const) for (const n of list) if (n instanceof Element) say(`${w} ${name(n)} in ${name(m.target)}`); })
      .observe(document, { subtree: true, childList: true });
  });
  let release = () => {};
  const gate = new Promise<void>((resolve) => { release = resolve; });
  await page.route(new RegExp(`/${kind}$`), async (route) => { await gate; await route.continue(); });
  await page.goto(`/app/suppliers?org=${org}`);
  const open = page.getByRole("button", { name: "Nuevo proveedor" });
  await expect(open).toBeVisible();
  const before = (await open.boundingBox())!;
  const [x, y] = [before.x + before.width / 2, before.y + before.height / 2];
  let tries = 0;
  await expect(async () => {
    tries += 1;
    await page.mouse.move(x - 1, y);
    await page.mouse.move(x, y);
    const seen = await open.evaluate((node, [px, py]) => ({ hover: node.matches(":hover"), laidOut: node.contains(document.elementFromPoint(px!, py!)) }), [x, y]);
    if (!seen.hover) console.log(`OUTRUN ${kind} try=${tries} laidOut=${seen.laidOut}`);
    expect(seen.hover).toBe(true);
  }).toPass({ timeout: 5000 });
  if (tries > 1) console.log(`SAVED ${kind} after ${tries} tries`);
  await page.mouse.down();
  release();
  await expect(page.getByRole("link", { name: "Informe mensual" })).toBeVisible();
  await expect(page.getByText(/^Más registros/)).toBeVisible();
  const after = (await open.boundingBox())!;
  await page.mouse.up();
  try { await expect(page.getByRole("dialog", { name: "Nuevo proveedor" })).toBeVisible(); }
  catch (error) {
    const log = await page.evaluate(() => (window as unknown as { log: string[] }).log);
    console.log(`LOST ${kind} before=${JSON.stringify(before)} after=${JSON.stringify(after)}\n${log.slice(-70).join("\n")}\nMAIN ${(await page.locator("body").innerText()).slice(0, 1500)}\nLOSTEND`);
    throw error;
  }
});
