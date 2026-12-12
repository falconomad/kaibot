// Audit 4, W4-14 (#1267): a session missing from the record (no close for Wed 2 Dec 2026) was drawn as if the line
// ran straight through it. The chart now says which trading days in view have no close. A trading day is a weekday
// that is not one of the NYSE's regular holidays below; a one-off closure (a national day of mourning) is not known
// here and would read as missing, which is said as "no close in the record", true either way.

const iso = (d: Date) => d.toISOString().slice(0, 10);
const utc = (y: number, m: number, d: number) => new Date(Date.UTC(y, m - 1, d));
/** The `n`th weekday `wd` (0 Sunday) of month `m`; n = -1 for the last. */
function nth(y: number, m: number, wd: number, n: number): Date {
  if (n > 0) { const first = utc(y, m, 1); return utc(y, m, 1 + ((wd - first.getUTCDay() + 7) % 7) + 7 * (n - 1)); }
  const last = utc(y, m + 1, 0);
  return utc(y, m, last.getUTCDate() - ((last.getUTCDay() - wd + 7) % 7));
}
/** Easter Sunday (Gregorian, anonymous algorithm). */
export function easter(y: number): Date {
  const a = y % 19, b = Math.floor(y / 100), c = y % 100, d = Math.floor(b / 4), e = b % 4, f = Math.floor((b + 8) / 25);
  const g = Math.floor((b - f + 1) / 3), h = (19 * a + b - d - g + 15) % 30, i = Math.floor(c / 4), k = c % 4;
  const l = (32 + 2 * e + 2 * i - h - k) % 7, m = Math.floor((a + 11 * h + 22 * l) / 451);
  return utc(y, Math.floor((h + l - 7 * m + 114) / 31), ((h + l - 7 * m + 114) % 31) + 1);
}
/** A fixed-date holiday as the NYSE observes it: Saturday to Friday, Sunday to Monday. */
function observed(d: Date): Date {
  const wd = d.getUTCDay();
  return wd === 6 ? new Date(d.getTime() - 86_400_000) : wd === 0 ? new Date(d.getTime() + 86_400_000) : d;
}

const cache = new Map<number, Set<string>>();
/** The NYSE's regular full-day holidays of `y`, "YYYY-MM-DD". */
export function nyseHolidays(y: number): Set<string> {
  const hit = cache.get(y);
  if (hit) return hit;
  const days = [nth(y, 1, 1, 3), nth(y, 2, 1, 3), new Date(easter(y).getTime() - 2 * 86_400_000), nth(y, 5, 1, -1),
    observed(utc(y, 7, 4)), nth(y, 9, 1, 1), nth(y, 11, 4, 4), observed(utc(y, 12, 25))];
  const ny = utc(y, 1, 1);
  if (ny.getUTCDay() !== 6) days.push(observed(ny));  // New Year's Day on a Saturday is not moved to the Friday before
  if (y >= 2022) days.push(observed(utc(y, 6, 19)));
  const out = new Set(days.map(iso));
  cache.set(y, out);
  return out;
}

export const isTradingDay = (s: string): boolean => {
  const d = new Date(`${s.slice(0, 10)}T00:00:00Z`), wd = d.getUTCDay();
  return wd !== 0 && wd !== 6 && !nyseHolidays(d.getUTCFullYear()).has(s.slice(0, 10));
};

/** The trading days strictly between consecutive `sessions` (ascending "YYYY-MM-DD") that have no row. */
export function missingSessions(sessions: readonly string[]): string[] {
  const out: string[] = [];
  for (let i = 1; i < sessions.length; i++) {
    let t = new Date(`${sessions[i - 1].slice(0, 10)}T00:00:00Z`).getTime() + 86_400_000;
    const end = new Date(`${sessions[i].slice(0, 10)}T00:00:00Z`).getTime();
    for (let n = 0; t < end && n < 400; t += 86_400_000, n++) { const s = iso(new Date(t)); if (isTradingDay(s)) out.push(s); }
  }
  return out;
}

/** "No close in the record for Dec 2, 2026: the line joins the days either side." */
export function missingNote(missing: readonly string[], day: (s: string) => string): string | null {
  if (!missing.length) return null;
  const shown = missing.slice(-3).map(day).join(", ");
  return missing.length === 1 ? `No close in the record for ${shown}: the line joins the days either side.`
    : `No close in the record for ${missing.length} trading days (${missing.length > 3 ? "latest " : ""}${shown}): the line joins the days either side.`;
}
