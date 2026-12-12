const usd = new Intl.NumberFormat("en-US", { style: "currency", currency: "USD", minimumFractionDigits: 2, maximumFractionDigits: 2 });

export const money = (v: number | null | undefined) => (v === null || v === undefined ? "—" : usd.format(v));
export const signedMoney = (v: number | null | undefined) =>
  v === null || v === undefined ? "—" : (v > 0 ? "+" : v < 0 ? "−" : "") + usd.format(Math.abs(v));
export const pct = (v: number, digits = 2) => (v > 0 ? "+" : v < 0 ? "−" : "") + Math.abs(v).toFixed(digits) + "%";
export const px = (v: number | null | undefined) => (v === null || v === undefined ? "—" : "$" + v.toFixed(2));
export const tone = (v: number | null | undefined) => (!v ? "flat" : v > 0 ? "gain" : "loss");

// #1328 (UI-10, audit 5 section 5.14): one way to write a date and a clock time on every page.
// - A date is "Fri 11 Dec"; the year is added only when it is not this year ("Mon 4 Jan 2027"). Same words in every
//   browser locale (the formatters below name their locale and zone).
// - A clock time is the viewer's own time first, then New York's: "21:50 (15:50 ET)". A viewer whose clock is New
//   York's sees "15:50 ET". Every time on screen says its zone.
// - Shares are spelled out with the right singular: "1 share", "9 shares".
const etTime = new Intl.DateTimeFormat("en-GB", { timeZone: "America/New_York", hour: "2-digit", minute: "2-digit", hourCycle: "h23" });
const ET_ZONE = "America/New_York";
const viewerZone = () => { try { return Intl.DateTimeFormat().resolvedOptions().timeZone || "UTC"; } catch { return "UTC"; } };
const sameClock = (zone: string, at: Date) =>
  new Intl.DateTimeFormat("en-GB", { timeZone: zone, hour: "2-digit", minute: "2-digit", day: "2-digit", hourCycle: "h23" }).format(at)
  === new Intl.DateTimeFormat("en-GB", { timeZone: ET_ZONE, hour: "2-digit", minute: "2-digit", day: "2-digit", hourCycle: "h23" }).format(at);
const parts = (d: Date, zone: string) => Object.fromEntries(new Intl.DateTimeFormat("en-GB", { timeZone: zone, weekday: "short", day: "numeric",
  month: "short", year: "numeric" }).formatToParts(d).map((p) => [p.type, p.value]));

let yearNow: () => Date = () => new Date();
/** Tests only (src/test-setup.ts): which year counts as "this year", so a fixture's date reads the same in any year. */
export const setYearClock = (f: () => Date) => { yearNow = f; };
/** "Fri 11 Dec" (year only when it is not this year). A YYYY-MM-DD is a calendar day (a session); a timestamp is
 *  read as New York's day, the market's. */
export function dateWord(v: string | Date, now: Date = yearNow()): string {
  const plain = typeof v === "string" && /^\d{4}-\d{2}-\d{2}$/.test(v);
  const d = plain ? new Date(`${v}T12:00:00Z`) : new Date(v);
  if (Number.isNaN(d.getTime())) return typeof v === "string" ? v : "";
  const p = parts(d, plain ? "UTC" : ET_ZONE), y = parts(now, ET_ZONE).year;
  return `${p.weekday} ${p.day} ${p.month}${p.year !== y ? ` ${p.year}` : ""}`;
}
/** "21:50 (15:50 ET)": the viewer's clock first, then New York's; "15:50 ET" for a viewer on New York's clock.
 *  `zone` for tests (the viewer's zone otherwise). */
export function clock(iso: string | Date, zone: string = viewerZone()): string {
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return "";
  const et = etTime.format(d);
  if (sameClock(zone, d)) return `${et} ET`;
  const own = new Intl.DateTimeFormat("en-GB", { timeZone: zone, hour: "2-digit", minute: "2-digit", hourCycle: "h23" }).format(d);
  return `${own} (${et} ET)`;
}
/** "1 share", "9 shares"; a fraction keeps up to four decimals. */
export const shares = (n: number) => `${Number.isInteger(n) ? n : Number(n.toFixed(4))} ${n === 1 ? "share" : "shares"}`;

/** New York's clock only ("15:50"), for a place that writes the zone itself. Prefer `clock`. */
export const timeEt = (iso: string) => etTime.format(new Date(iso));
/** Kept for its callers: the same as `clock`. */
export const timeBoth = (iso: string) => clock(iso);
/** A timestamp's day in New York, as `dateWord`. */
export const dateEt = (iso: string) => dateWord(iso);
/** A calendar day (YYYY-MM-DD), as `dateWord`. */
export const day = (isoDate: string) => dateWord(isoDate);

export const R = (pnl: number | null, risk: number | null) =>
  pnl === null || !risk ? "—" : (pnl >= 0 ? "+" : "−") + Math.abs(pnl / risk).toFixed(1) + "R";

export const EXIT_LABEL: Record<string, string> = {
  stop: "stop hit", target: "target reached", trail: "trailing stop", time: "time exit 15:55", moc: "market-on-close", manual: "closed by you",
};
