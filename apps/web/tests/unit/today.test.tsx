// @vitest-environment jsdom
import { readFileSync, readdirSync } from "node:fs";
import { join } from "node:path";
import { cleanup } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { CampaignState } from "@/components/training-view";
import { addDays, isoToday } from "@/lib/today";
import { renderWithProviders } from "./render";

afterEach(() => { cleanup(); vi.useRealTimers(); });

describe("today", () => {
  it("changes at midnight in Spain, in winter and in summer", () => {
    expect(isoToday(new Date("2026-12-24T22:59:00Z"))).toBe("2026-12-24");
    expect(isoToday(new Date("2026-12-24T23:30:00Z"))).toBe("2026-12-25"); // 00:30
    expect(isoToday(new Date("2026-07-01T22:30:00Z"))).toBe("2026-07-02"); // 00:30
  });

  it("adds days across months, years and the change of hour", () => {
    expect(addDays("2026-12-31", 1)).toBe("2027-01-01");
    expect(addDays("2026-10-24", 2)).toBe("2026-10-26");
    expect(addDays("2028-02-28", 1)).toBe("2028-02-29");
  });

  it("a campaign that closed the day before shows as ended half an hour after midnight", () => {
    const campaign = { closes_on: "2026-12-24", closed_at: null, acknowledged: 1, people: 3 } as unknown as Parameters<typeof CampaignState>[0]["campaign"];
    const at = (now: string) => { vi.useFakeTimers({ toFake: ["Date"], now: new Date(now) }); renderWithProviders(<CampaignState campaign={campaign} />); const shown = document.body.textContent; cleanup(); return shown; };
    expect(at("2026-12-24T22:30:00Z")).not.toBe(at("2026-12-24T23:30:00Z"));
  });

  it("is worked out nowhere else", () => {
    const files = readdirSync("src", { recursive: true, encoding: "utf8" }).filter((f) => /\.tsx?$/.test(f) && !f.endsWith("lib/today.ts"));
    const own = /\.toISOString\(\)\.(slice\(0, ?10\)|split|substring)|"sv-SE"|"en-CA"|getUTCDate\(\) [+-]/;
    expect(files.filter((f) => own.test(readFileSync(join("src", f), "utf8")))).toEqual([]);
  });
});
