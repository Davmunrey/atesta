/**
 * The text of a policy (written-policies spec): headings, lists, bold and paragraphs, and gaps
 * `[[like this]]` that only the customer can fill. It is untrusted text (rule 5): it becomes data
 * here and React text on screen, never HTML.
 */
export type Inline = { kind: "text" | "bold" | "gap"; text: string };
export type Block =
  | { kind: "heading"; level: 1 | 2 | 3; content: Inline[] }
  | { kind: "bullets"; items: Inline[][] }
  | { kind: "steps"; start: number; items: Inline[][] }
  | { kind: "paragraph"; content: Inline[] };

const GAP = /\[\[([^[\]\n]*)\]\]/g;

function inline(text: string): Inline[] {
  const out: Inline[] = [];
  let at = 0;
  for (const match of text.matchAll(/\[\[([^[\]\n]*)\]\]|\*\*([^*\n]+)\*\*/g)) {
    if (match.index > at) out.push({ kind: "text", text: text.slice(at, match.index) });
    // A gap inside bold stays visible as a gap: bold text is read again for gaps only.
    if (match[1] !== undefined) out.push({ kind: "gap", text: match[1].trim() });
    else if (match[2]!.includes("[[")) out.push(...inline(match[2]!));
    else out.push({ kind: "bold", text: match[2]! });
    at = match.index + match[0].length;
  }
  if (at < text.length) out.push({ kind: "text", text: text.slice(at) });
  return out;
}

export function parsePolicy(text: string): Block[] {
  const blocks: Block[] = [];
  let paragraph: string[] = [];
  const flush = () => {
    if (paragraph.length) blocks.push({ kind: "paragraph", content: inline(paragraph.join("\n")) });
    paragraph = [];
  };
  let open = false; // the previous line belongs to the same list
  for (const line of text.split("\n")) {
    const heading = /^(#{1,3})\s+(.+)$/.exec(line);
    const bullet = /^\s*[-*]\s+(.+)$/.exec(line);
    const step = /^\s*(\d{1,4})[.)]\s+(.+)$/.exec(line);
    const last = blocks.at(-1);
    if (heading) { flush(); blocks.push({ kind: "heading", level: heading[1]!.length as 1 | 2 | 3, content: inline(heading[2]!) }); open = false; }
    else if (bullet) {
      flush();
      if (open && last?.kind === "bullets") last.items.push(inline(bullet[1]!));
      else blocks.push({ kind: "bullets", items: [inline(bullet[1]!)] });
      open = true;
    } else if (step) {
      flush();
      if (open && last?.kind === "steps") last.items.push(inline(step[2]!));
      else blocks.push({ kind: "steps", start: Number(step[1]), items: [inline(step[2]!)] });
      open = true;
    } else if (line.trim() === "") { flush(); open = false; }
    else { paragraph.push(line); open = false; }
  }
  flush();
  return blocks;
}

/** Every occurrence of each named gap, replaced by its value; an empty value leaves the gap. */
export function fillGaps(text: string, values: Record<string, string>): string {
  return text.replace(GAP, (whole, name: string) => (Object.hasOwn(values, name.trim()) && values[name.trim()]!.trim()) || whole);
}

/** The next version label: 1.0 first, then one minor step past the highest number in use. */
export function nextVersion(used: string[]): string {
  const numbers = used.map((v) => /^(\d{1,6})\.(\d{1,6})$/.exec(v)).filter((m) => m !== null).map((m) => [Number(m[1]), Number(m[2])] as const);
  if (numbers.length === 0) return used.length === 0 ? "1.0" : "";
  const [major, minor] = numbers.reduce((a, b) => (b[0] > a[0] || (b[0] === a[0] && b[1] > a[1]) ? b : a));
  return `${major}.${minor + 1}`;
}

export type Change = { kind: "added" | "removed"; text: string } | { kind: "same"; count: number };
const COMPARE_LIMIT = 4_000_000; // cells of the comparison table: about 2,000 changed lines a side

/** The lines removed and added between two texts, in order; null when they are too long to compare. */
export function changedLines(before: string, after: string): Change[] | null {
  const lines = (text: string) => text.split("\n").filter((l) => l.trim() !== "");
  const a = lines(before);
  const b = lines(after);
  let head = 0;
  while (head < a.length && head < b.length && a[head] === b[head]) head++;
  let tail = 0;
  while (tail < a.length - head && tail < b.length - head && a[a.length - 1 - tail] === b[b.length - 1 - tail]) tail++;
  const x = a.slice(head, a.length - tail);
  const y = b.slice(head, b.length - tail);
  if ((x.length + 1) * (y.length + 1) > COMPARE_LIMIT) return null;
  // Longest common subsequence from the end, so the walk below reads forwards.
  const width = y.length + 1;
  const table = new Uint16Array((x.length + 1) * width);
  for (let i = x.length - 1; i >= 0; i--) for (let j = y.length - 1; j >= 0; j--) {
    table[i * width + j] = x[i] === y[j] ? table[(i + 1) * width + j + 1]! + 1 : Math.max(table[(i + 1) * width + j]!, table[i * width + j + 1]!);
  }
  const out: Change[] = [];
  const same = (count: number) => {
    const last = out.at(-1);
    if (count === 0) return;
    if (last?.kind === "same") last.count += count;
    else out.push({ kind: "same", count });
  };
  same(head);
  let i = 0;
  let j = 0;
  while (i < x.length || j < y.length) {
    if (i < x.length && j < y.length && x[i] === y[j]) { same(1); i++; j++; }
    else if (i < x.length && (j === y.length || table[(i + 1) * width + j]! >= table[i * width + j + 1]!)) out.push({ kind: "removed", text: x[i++]! });
    else out.push({ kind: "added", text: y[j++]! });
  }
  same(tail);
  return out;
}
