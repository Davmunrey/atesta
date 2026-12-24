import { expect, it } from "vitest";
import { articleOf } from "@/lib/legal-reference";

// An internal code never stands for a legal article (issue 662).
it.each([["art33.1", "33.1"], ["c3.art19", "19"], ["art23.4a", "23.4.a"], ["art34", "34"], ["op.exp.7", null], ["Artículo 5", null], ["part2", null]])(
  "reads %s as %s", (code, article) => expect(articleOf(code)).toBe(article));
