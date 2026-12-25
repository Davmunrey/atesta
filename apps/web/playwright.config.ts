import { defineConfig, devices } from "@playwright/test";

/**
 * e2e against the real API and Postgres with the fake Cognito (web-shell spec). The static
 * export is served by @atesta/ui/scripts/serve.mjs, which adds the headers CloudFront adds.
 * Needs: `pnpm build` first and ATESTA_E2E_ADMIN_URL (a Postgres superuser URL). HTTPS, as in
 * production: Safari's engine stores no Secure cookie from plain HTTP, so nobody could sign in.
 */
const admin = process.env.ATESTA_E2E_ADMIN_URL ?? "postgresql+psycopg://postgres@localhost:5432/postgres";
const appDb = new URL(admin);
appDb.username = "atesta_app";
appDb.password = "e2e-only";
appDb.pathname = "/atesta_e2e";
const repo = "../..";

// The ENS journey, from sign-in to the dossier: what WebKit (Safari's engine) and Firefox run on
// every pull request. E2E_ALL=1, as the weekly run sets it, gives them every file (#617).
const JOURNEY = /(shell|late-answers|keyboard|self-assessment|framework|routines|suppliers|report|dossier)\.spec\.ts$/;
const others = process.env.E2E_ALL === "1" ? {} : { testMatch: JOURNEY };

export default defineConfig({
  testDir: "tests/e2e",
  // Spec files run side by side against one API and database: each test signs up its own people and
  // organizations. Tests of one file stay in order unless the file opts into parallel mode (#590).
  fullyParallel: false,
  workers: 4, // the CPUs of a CI runner
  retries: 0,
  // Per test. The accessibility journeys take 28 to 29 s in WebKit and Firefox on a normal CI runner,
  // and runners vary by 40 %, so Playwright's default of 30 s failed them at random (#649).
  timeout: 60_000,
  reporter: "list",
  use: {
    ignoreHTTPSErrors: true, // the certificate serve.mjs makes at start
    locale: "en-GB",
    baseURL: "https://localhost:3000",
    trace: "off",
    screenshot: "only-on-failure", // CI keeps it, so a failure seen once can be explained (#652)
  },
  projects: [
    {
      name: "chromium",
      use: { launchOptions: process.env.PW_CHROMIUM_PATH ? { executablePath: process.env.PW_CHROMIUM_PATH } : {} },
    },
    { name: "webkit", ...others, use: { ...devices["Desktop Safari"], locale: "en-GB" } },
    { name: "firefox", ...others, use: { ...devices["Desktop Firefox"], locale: "en-GB" } },
  ],
  webServer: [
    {
      command: "uv run python apps/api/devtools/fake_cognito.py",
      cwd: repo,
      url: "http://localhost:9000/.well-known/jwks.json",
      reuseExistingServer: false,
    },
    {
      command: `uv run python apps/api/devtools/prepare_e2e_db.py '${admin}' && uv run uvicorn atesta_api.main:app --port 8000`,
      cwd: repo,
      url: "http://localhost:8000/health",
      reuseExistingServer: false,
      timeout: 120_000,
      env: {
        ATESTA_ENV: "local",
        ATESTA_DATABASE_URL: appDb.toString(),
        ATESTA_DB_SSLMODE: "disable",
        ATESTA_COGNITO_REGION: "eu-south-2",
        ATESTA_COGNITO_USER_POOL_ID: "local",
        ATESTA_COGNITO_APP_CLIENT_ID: "local-web",
        ATESTA_COGNITO_DOMAIN: "localhost:9000",
        ATESTA_COGNITO_ISSUER: "http://localhost:9000",
        ATESTA_COGNITO_BASE_URL: "http://localhost:9000",
        ATESTA_WEB_ORIGIN: "https://localhost:3000",
        ATESTA_WEB_BASE_URL: "https://localhost:3000",
        ATESTA_SESSION_KEY: Buffer.from(crypto.getRandomValues(new Uint8Array(32))).toString("base64"),
        ATESTA_NOTIFICATIONS_KEY: Buffer.from(crypto.getRandomValues(new Uint8Array(32))).toString("base64"),
        ATESTA_DOSSIER_KEY: Buffer.from(crypto.getRandomValues(new Uint8Array(32))).toString("base64"),
        // Sign-in for agents (mcp-oauth spec), with one synthetic approved client.
        ATESTA_MCP_REMOTE: "1",
        ATESTA_MCP_RESOURCE_URL: "https://mcp.example.test/mcp",
        ATESTA_MCP_OAUTH_CLIENTS: "e2e-agent=Test agent",
        // AI drafts (ai-drafts spec), written by the stand-in below: no model and no provider.
        ATESTA_AI_URL: "http://localhost:9200/v1",
        ATESTA_AI_KEY: "local",
        ATESTA_AI_MODEL: "stand-in",
        ATESTA_AI_PRICE_IN: "1",
        ATESTA_AI_PRICE_OUT: "1",
        ATESTA_AI_MONTHLY_LIMIT: "1",
      },
    },
    {
      command: "uv run python apps/api/devtools/fake_ai.py",
      cwd: repo,
      url: "http://localhost:9200/",
      reuseExistingServer: false,
    },
    {
      command: "node node_modules/@atesta/ui/scripts/serve.mjs",
      url: "https://localhost:3000/",
      reuseExistingServer: false,
      ignoreHTTPSErrors: true,
      env: { TLS: "1", NO_REFERRER: "/invite,/training,/report,/unsubscribe,/supplier-questionnaire,/evidence" },
    },
  ],
});
