import { describe, expect, it } from "vitest";
import { entrance, filmOffset, flipped, tipped, tumble, WIDE } from "@/components/landing/stage-layout";

const sheets = Array.from({ length: 80 }, (_, i) => i);

describe("the movements of the stories (landing-legal A12)", () => {
  it("brings the sheets in from several sides, never across the copy", () => {
    const desktop = sheets.map((i) => entrance(i, { width: 1280, height: 800 }));
    // The copy is on the left: from the right, from above and from below.
    expect(desktop.filter((e) => e.x > 200).length).toBeGreaterThan(20);
    expect(desktop.some((e) => e.y > 200) && desktop.some((e) => e.y < -200)).toBe(true);
    expect(Math.min(...desktop.map((e) => e.x))).toBeGreaterThan(-WIDE / 4);
    // On a phone the copy is above: from both sides and from below.
    const phone = sheets.map((i) => entrance(i, { width: 390, height: 760 }));
    expect(phone.some((e) => e.x > 80) && phone.some((e) => e.x < -80)).toBe(true);
    expect(Math.min(...phone.map((e) => e.y))).toBeGreaterThan(0);
  });

  it("turns a sheet in the air and leaves it flat at both ends", () => {
    for (const i of sheets) for (const end of [0, 1]) {
      const { x, y, near } = tumble(i, end);
      expect(x).toBeCloseTo(0);
      expect(y).toBeCloseTo(0);
      expect(near).toBeCloseTo(1);
    }
    expect(sheets.some((i) => Math.abs(tumble(i, 0.5).x) > 40)).toBe(true);
  });

  it("changes a sheet's face while it is edge on, so its code never reads backwards", () => {
    expect([flipped(0), flipped(1)].map(Math.abs)).toEqual([0, 0]);
    expect(Math.abs(flipped(0.499))).toBeGreaterThan(89);
    expect(Math.abs(flipped(0.5))).toBe(90);
    for (let t = 0; t <= 1; t += 0.05) expect(Math.abs(flipped(t))).toBeLessThanOrEqual(90);
  });

  it("never shows the back of a sheet that turns over while it flies", () => {
    for (const i of sheets) for (let flight = 0; flight <= 1; flight += 0.05) for (let turn = 0; turn <= 1; turn += 0.05) {
      expect(Math.abs(tipped(tumble(i, flight).x, flipped(turn)))).toBeLessThanOrEqual(90);
      expect(Math.abs(tumble(i, flight).y)).toBeLessThan(90);
    }
  });

  it("keeps two scenes of the film exactly one screen apart", () => {
    for (let p = 2; p <= 3; p += 0.1) expect(filmOffset(3, p) - filmOffset(2, p)).toBeCloseTo(1);
    expect([filmOffset(2, 2), filmOffset(3, 2), filmOffset(4, 2), filmOffset(2, 4)]).toEqual([0, 1, 1, -1]);
  });
});
