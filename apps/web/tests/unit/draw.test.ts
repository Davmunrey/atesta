import { expect, it } from "vitest";
import { draw, newSeed } from "@/lib/draw";

const CODES = "op.acc.1 op.acc.2 op.exp.1 op.exp.2 op.exp.3 mp.info.1 org.1 org.2".split(" ");

it("draws as the server does: packages/core/tests/test_rehearsal.py holds the same example (issue 824)", async () => {
  expect(await draw(CODES, 5, "seed-1")).toEqual(["org.2", "op.acc.1", "mp.info.1", "op.exp.3", "org.1"]);
  expect(await draw([...CODES].reverse(), 5, "seed-1")).toEqual(await draw(CODES, 5, "seed-1")); // the order they come in changes nothing
});

it("takes them all when asked for more, and a code without a group is its own", async () => {
  expect((await draw(["A", "B"], 9, "x")).sort()).toEqual(["A", "B"]);
});

it("makes a new seed each time", () => {
  expect(newSeed()).toMatch(/^[0-9a-f]{16}$/);
  expect(newSeed()).not.toBe(newSeed());
});
