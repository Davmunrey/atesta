/**
 * The article a requirement code of an act names: "art33.1" is 33.1, "c3.art19" is 19 and
 * "art23.4a" is 23.4.a. Null for a code that names no article, which is then shown as it is.
 */
export function articleOf(code: string): string | null {
  const match = /(?:^|\.)art(\d+(?:\.\d+)*)([a-z])?$/.exec(code);
  return match ? [match[1], match[2]].filter(Boolean).join(".") : null;
}
