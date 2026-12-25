import type { RehearsalDocument, RehearsalQuestion } from "./api/rehearsals";
import { isoToday } from "./today";

export type DocumentMeasure = RehearsalDocument["requirements"][number];
/** What an objection stops at in a measure's page: its declaration, a control's result or one of its pieces of evidence. */
export type Sentence = { at: "declaration" } | { at: "result"; control: number } | { at: "evidence"; control: number; piece: number };
export type MarginNote = { number: number; question: RehearsalQuestion; sentence: Sentence };

const DECLARATION: Sentence = { at: "declaration" };

function pieceOf(measure: DocumentMeasure, is: (e: DocumentMeasure["controls"][number]["evidence"][number]) => boolean): Sentence {
  for (const [control, c] of measure.controls.entries()) {
    const piece = c.evidence.findIndex(is);
    if (piece >= 0) return { at: "evidence", control, piece };
  }
  return DECLARATION;
}

/** The sentence that a question objects to (queue spec, part 3), or null when no sentence of the page says it. */
function sentenceOf({ kind, detail }: RehearsalQuestion, measure: DocumentMeasure): Sentence | null {
  switch (kind) {
    case "unanswered": case "gap_without_plan": return DECLARATION;
    case "review_says_no": case "review_expired": case "check_fails": {
      const control = measure.controls.findIndex((c) => c.key === detail.control_key);
      return control < 0 ? DECLARATION : { at: "result", control };
    }
    // The page is of today and the objection of the day it was raised: a piece that came later, or that only the
    // assessment cites, is not what was objected to, so the objection goes to the declaration.
    case "no_evidence": {
      const control = measure.controls.findIndex((c) => c.evidence.length === 0);
      return control < 0 || measure.has_evidence ? DECLARATION : { at: "evidence", control, piece: 0 };
    }
    case "only_words": return pieceOf(measure, (e) => e.reference_url === null && e.file_name === null);
    // The API names the day in Madrid.
    case "old_evidence": return pieceOf(measure, (e) => e.scan_status !== "threats_found" && isoToday(new Date(e.collected_at)) === detail.on);
    default: return null;
  }
}

/** The page's order: the declaration, then each control with its result before its evidence. */
const place = (s: Sentence) => s.at === "declaration" ? [-1, 0, 0] : [s.control, s.at === "result" ? 0 : 1, s.at === "evidence" ? s.piece : 0];

/** The objections with a sentence to stand beside, numbered in reading order, and the rest. */
export function readMargin(questions: RehearsalQuestion[], measure: DocumentMeasure): { notes: MarginNote[]; rest: RehearsalQuestion[] } {
  const found = questions.map((question) => ({ question, sentence: sentenceOf(question, measure) }));
  const placed = found.filter((f): f is { question: RehearsalQuestion; sentence: Sentence } => f.sentence !== null);
  placed.sort((a, b) => { const [x, y] = [place(a.sentence), place(b.sentence)]; return x[0]! - y[0]! || x[1]! - y[1]! || x[2]! - y[2]!; });
  return { notes: placed.map((p, i) => ({ number: i + 1, ...p })), rest: found.filter((f) => f.sentence === null).map((f) => f.question) };
}
