/** The day a moment falls on for the reader, "YYYY-MM-DD": the same one the page writes in words. */
export function localDay(moment: string, timeZone: string | undefined): string {
  const parts = Object.fromEntries(new Intl.DateTimeFormat("en", { timeZone, year: "numeric", month: "2-digit", day: "2-digit" }).formatToParts(new Date(moment)).map((p) => [p.type, p.value]));
  return `${parts.year}-${parts.month}-${parts.day}`;
}
