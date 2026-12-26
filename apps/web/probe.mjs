// Throwaway: does the browser drop a press made as soon as a page opens (#729)?
import http from "node:http";
import { Worker } from "node:worker_threads";
import pw from "@playwright/test";
const name = process.env.BROWSER ?? "chromium", N = Number(process.env.N ?? 120);
const form = `<!doctype html><meta charset=utf-8><body><div id=r>Loading</div><script>
window.L=[];for(const k of ["mousedown","mouseup","click"])addEventListener(k,e=>L.push(k+":"+e.target.tagName),true);
fetch("/api").then(()=>{document.getElementById("r").innerHTML='<form><input name=n><button>Create</button></form>';
document.querySelector("form").onsubmit=e=>{e.preventDefault();document.title="sent"}})</script>`;
const serve = (port, body) => http.createServer((q, s) => { s.setHeader("content-type", "text/html"); s.end(q.url === "/api" ? "{}" : body); }).listen(port);
serve(4101, `<!doctype html><form action="http://127.0.0.1:4102/"><button>Go</button></form>`); serve(4102, form);
const busy = Number(process.env.BUSY ?? 6);
for (let i = 0; i < busy; i++) new Worker("for(;;){const t=Date.now();while(Date.now()-t<50);Atomics.wait(new Int32Array(new SharedArrayBuffer(4)),0,0,10)}", { eval: true });
const T = "dom.input_events.security.minNumTicks", M = "dom.input_events.security.minTimeElapsedInMS";
const variants = name === "firefox" ? { default: {}, off: { [T]: 0, [M]: 0 }, shipped: { [T]: 3, [M]: 100 } } : { default: undefined };
for (const [label, firefoxUserPrefs] of Object.entries(variants)) {
  const b = await pw[name].launch({ firefoxUserPrefs, executablePath: process.env.PW_CHROMIUM_PATH });
  let lost = 0; const seen = {};
  for (let i = 0; i < N; i++) {
    const c = await b.newContext(), p = await c.newPage();
    await p.goto("http://localhost:4101/"); await p.getByRole("button").click();
    await p.waitForURL(/4102/, { timeout: 3000 }).catch(() => {});
    if (!p.url().includes("4102")) { seen["first press lost"] = (seen["first press lost"] ?? 0) + 1; await c.close(); continue; }
    await p.locator("input[name=n]").fill("x"); await p.getByRole("button", { name: "Create" }).click();
    const ok = await p.waitForFunction(() => document.title === "sent", null, { timeout: 1500 }).then(() => true, () => false);
    if (!ok) { lost++; const l = JSON.stringify(await p.evaluate(() => [window.L, document.activeElement.tagName])); seen[l] = (seen[l] ?? 0) + 1; }
    await c.close();
  }
  console.log(`PROBE ${name} ${b.version()} ${label}: lost ${lost} of ${N}`, JSON.stringify(seen)); await b.close();
}
process.exit(0);
