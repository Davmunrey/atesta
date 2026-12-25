import { existsSync, readdirSync } from "node:fs";
import { resolve } from "node:path";
import type { NextConfig } from "next";
import { PHASE_DEVELOPMENT_SERVER } from "next/constants";

const API = process.env.ATESTA_API_URL ?? "http://localhost:8000";

/** Logos kept out of git: the build lists what is there, so a missing one is never requested. */
const LOCAL_LOGOS = resolve(import.meta.dirname, "public/connector-logos/local");
const localLogos = () => existsSync(LOCAL_LOGOS) ? readdirSync(LOCAL_LOGOS).filter((f) => /^[a-z0-9_-]+\.(svg|png)$/.test(f)) : [];

/**
 * Production is a static export; CloudFront routes /api and /auth to the API (infra spec).
 * The dev server keeps the same single origin by rewriting those paths to the local API.
 */
export default async function config(phase: string): Promise<NextConfig> {
  const shared: NextConfig = {
    reactStrictMode: true,
    images: { unoptimized: true },
    // `next dev` would write its own agent instructions into AGENTS.md; ADR-013 vendors those.
    agentRules: false,
    devIndicators: false,
    env: { CONNECTOR_LOGO_FILES: localLogos().join(",") },
    // The shared UI set ships as TypeScript source (ADR-017); Next compiles it with the app.
    transpilePackages: ["@atesta/ui"],
  };
  if (phase !== PHASE_DEVELOPMENT_SERVER) return { ...shared, output: "export" };
  return {
    ...shared,
    rewrites: async () => [
      { source: "/api/:path*", destination: `${API}/api/:path*` },
      { source: "/auth/:path*", destination: `${API}/auth/:path*` },
    ],
  };
}
