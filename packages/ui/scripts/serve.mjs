/**
 * Stand-in for CloudFront in e2e (web-shell and infra specs): serves an app's static export,
 * routes /api and /auth to its API, and adds the security headers the response headers policy
 * adds. Shared by every Atesta web app (ADR-017). Usage, from the app's directory:
 * node node_modules/@atesta/ui/scripts/serve.mjs   (PORT 3000, API_ORIGIN http://127.0.0.1:8000,
 * NO_REFERRER: comma-separated path prefixes sent with Referrer-Policy no-referrer,
 * TLS=1: HTTPS with a certificate made at start. Safari stores no Secure cookie from plain HTTP,
 * not even on localhost, so nobody could sign in there.)
 */
import { execFileSync } from "node:child_process";
import { mkdtempSync, readFileSync, rmSync } from "node:fs";
import { request as forward, createServer as createHttpServer } from "node:http";
import { createServer as createHttpsServer } from "node:https";
import { tmpdir } from "node:os";
import { extname, join, normalize } from "node:path";

const ROOT = process.cwd();
const OUT = join(ROOT, "out");
const API = new URL(process.env.API_ORIGIN ?? "http://127.0.0.1:8000");
const { policy } = JSON.parse(readFileSync(join(ROOT, "csp-policy.json"), "utf8"));
const NO_REFERRER = (process.env.NO_REFERRER ?? "").split(",").filter(Boolean);
const TLS = process.env.TLS === "1";
const TYPES = { ".html": "text/html; charset=utf-8", ".js": "text/javascript", ".css": "text/css", ".txt": "text/plain; charset=utf-8", ".svg": "image/svg+xml", ".ico": "image/x-icon", ".woff2": "font/woff2" };

function securityHeaders(path) {
  return {
    "content-security-policy": policy,
    // Over TLS it asks for nothing (max-age=0): a host's HSTS covers all its ports, and Safari would
    // then open the fake identity provider on localhost:9000 over HTTPS, which it does not speak.
    "strict-transport-security": TLS ? "max-age=0" : "max-age=63072000; includeSubDomains; preload",
    "x-content-type-options": "nosniff",
    "referrer-policy": NO_REFERRER.some((p) => path.startsWith(p)) ? "no-referrer" : "same-origin",
  };
}

function resolveFile(path) {
  const clean = normalize(decodeURIComponent(path)).replace(/^(\.\.[/\\])+/, "");
  for (const candidate of [clean, `${clean}.html`, join(clean, "index.html")]) {
    try {
      return { body: readFileSync(join(OUT, candidate)), type: TYPES[extname(candidate)] ?? "application/octet-stream" };
    } catch {}
  }
  return null;
}

function selfSigned() {
  const dir = mkdtempSync(join(tmpdir(), "atesta-tls-"));
  try {
    const [key, cert] = [join(dir, "key.pem"), join(dir, "cert.pem")];
    execFileSync("openssl", ["req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "1", "-keyout", key, "-out", cert,
      "-subj", "/CN=localhost", "-addext", "subjectAltName=DNS:localhost"], { stdio: "ignore" });
    return { key: readFileSync(key), cert: readFileSync(cert) };
  } finally {
    rmSync(dir, { recursive: true, force: true });
  }
}

function serve(req, res) {
  const { pathname } = new URL(req.url, "http://localhost");
  if (pathname.startsWith("/api/") || pathname.startsWith("/auth/")) {
    // A new connection each time: the API ends an idle one after 5 seconds, and a request sent on it just then is lost.
    const upstream = forward({ host: API.hostname, port: API.port, method: req.method, path: req.url, headers: req.headers, agent: false }, (answer) => {
      res.writeHead(answer.statusCode ?? 502, answer.headers);
      answer.pipe(res);
    });
    upstream.on("error", () => res.writeHead(502).end());
    req.pipe(upstream);
    return;
  }
  const found = resolveFile(pathname === "/" ? "/index.html" : pathname);
  const file = found ?? resolveFile("/404.html");
  res.writeHead(found ? 200 : 404, { ...securityHeaders(pathname), "content-type": file?.type ?? "text/plain" });
  res.end(file?.body ?? "");
}

const server = TLS ? createHttpsServer(selfSigned(), serve) : createHttpServer(serve);
server.keepAliveTimeout = 120_000; // the same between the browser and here: no test is idle that long
server.listen(Number(process.env.PORT ?? 3000));
