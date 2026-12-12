// Audit 4, W4-12 (#1226): the SPY line is SPY's price only. Each stored `spy_ret` is the raw close ratio, and no data
// the dashboard reads carries SPY's dividends (the ledger's `dividends` are the pot's own). The pot's dividends are in
// the pot, so on SPY's ex-dividend day the benchmark drops by a dividend its holder still gets, and the pot looks
// better than it is. Until a total-return SPY is stored, the line says it is price only, and on an ex-dividend day in
// view a footnote says what that day's drop is.
//
// SPY goes ex-dividend on the third Friday of March, June, September and December (its trust's schedule); when that
// Friday is a market holiday (Good Friday, Juneteenth) it is the trading day before.

export const SPY_PRICE_ONLY = "SPY's price only: its dividends, paid four times a year, are not added to this line. The pot's own dividends are in the pot.";

const iso = (d: Date) => d.toISOString().slice(0, 10);

/** Easter Sunday of `y` (Gregorian, anonymous algorithm), as a UTC date. */
function easter(y: number): Date {
  const a = y % 19, b = Math.floor(y / 100), c = y % 100, d = Math.floor(b / 4), e = b % 4, f = Math.floor((b + 8) / 25);
  const g = Math.floor((b - f + 1) / 3), h = (19 * a + b - d - g + 15) % 30, i = Math.floor(c / 4), k = c % 4;
  const l = (32 + 2 * e + 2 * i - h - k) % 7, m = Math.floor((a + 11 * h + 22 * l) / 451);
  const month = Math.floor((h + l - 7 * m + 114) / 31), day = ((h + l - 7 * m + 114) % 31) + 1;
  return new Date(Date.UTC(y, month - 1, day));
}

/** SPY's ex-dividend day in quarter-month `month` (3, 6, 9, 12) of `y`, "YYYY-MM-DD". */
export function spyExDividend(y: number, month: number): string {
  const first = new Date(Date.UTC(y, month - 1, 1));
  const firstFriday = 1 + ((5 - first.getUTCDay() + 7) % 7);
  const third = new Date(Date.UTC(y, month - 1, firstFriday + 14));
  const goodFriday = new Date(easter(y).getTime() - 2 * 86_400_000);
  const holiday = iso(third) === iso(goodFriday) || (month === 6 && third.getUTCDate() === 19 && y >= 2022);
  return iso(holiday ? new Date(third.getTime() - 86_400_000) : third);
}

/** True when `session` ("YYYY-MM-DD") is SPY's ex-dividend day. */
export function isSpyExDividend(session: string): boolean {
  const y = Number(session.slice(0, 4)), m = Number(session.slice(5, 7));
  return m % 3 === 0 && Number.isInteger(y) && spyExDividend(y, m) === session.slice(0, 10);
}

/** The latest of `sessions` that is SPY's ex-dividend day, or null. */
export function lastSpyExDividend(sessions: readonly string[]): string | null {
  for (let i = sessions.length - 1; i >= 0; i--) if (isSpyExDividend(sessions[i])) return sessions[i].slice(0, 10);
  return null;
}

/** The footnote for an ex-dividend day in view: "SPY went ex-dividend on Fri 18 Dec: ...". */
export function spyDividendNote(session: string, day: (s: string) => string): string {
  return `SPY went ex-dividend on ${day(session)}: its line drops by the dividend that day, which an SPY holder still gets. `
    + "This line is price only, so that day the pot looks that much better against it than it is.";
}
