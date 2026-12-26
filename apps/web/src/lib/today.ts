/** What day it is, asked in one place (issue 676). In Spain, as the API reads it: the UTC day is still
 *  yesterday until 01:00, or 02:00 in summer. */
export const isoToday = (at = new Date()): string => at.toLocaleDateString("sv-SE", { timeZone: "Europe/Madrid" });

/** The date `days` later, both as "2026-12-25". */
export function addDays(iso: string, days: number): string {
  const day = new Date(`${iso}T00:00:00Z`);
  day.setUTCDate(day.getUTCDate() + days);
  return day.toISOString().slice(0, 10);
}

/** The value of a datetime-local input for a moment, in the browser's time zone. */
export function localInput(at: Date): string {
  return new Date(at.getTime() - at.getTimezoneOffset() * 60_000).toISOString().slice(0, 16);
}
