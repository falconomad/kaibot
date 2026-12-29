const usd = new Intl.NumberFormat("en-US", { style: "currency", currency: "USD", minimumFractionDigits: 2, maximumFractionDigits: 2 });

export const money = (v: number | null | undefined) => (v === null || v === undefined ? "—" : usd.format(v));
/** 1, -1 or 0: the sign of an amount as it is written. Less than half a cent is $0.00, which has none. */
export const moneySign = (v: number): -1 | 0 | 1 => (usd.format(Math.abs(v)) === "$0.00" ? 0 : v > 0 ? 1 : -1);
export const signedMoney = (v: number | null | undefined) =>
  v === null || v === undefined ? "—" : ["−", "", "+"][moneySign(v) + 1] + usd.format(Math.abs(v));
export const pct = (v: number, digits = 2) => { const a = Math.abs(v).toFixed(digits); return (+a ? v > 0 ? "+" : "−" : "") + a + "%"; };
export const px = (v: number | null | undefined) => (v === null || v === undefined ? "—" : "$" + v.toFixed(2));
export const tone = (v: number | null | undefined) => (!v ? "flat" : v > 0 ? "gain" : "loss");

// #1328 (UI-10, audit 5 section 5.14): one way to write a date and a clock time on every page.
// - A date is "Fri 11 Dec"; the year is added only when it is not this year ("Mon 4 Jan 2027"). Same words in every
//   browser locale (the formatters below name their locale and zone).
// - A clock time is the viewer's own time first, then New York's: "21:50 (15:50 ET)". A viewer whose clock is New
//   York's sees "15:50 ET". Every time on screen says its zone.
// - Shares are spelled out with the right singular: "1 share", "9 shares".
/** The New York date of a moment, "2026-12-28". */
export const etDay = (t: Date | number) => new Intl.DateTimeFormat("en-CA", { timeZone: "America/New_York" }).format(t);
const etTime = new Intl.DateTimeFormat("en-GB", { timeZone: "America/New_York", hour: "2-digit", minute: "2-digit", hourCycle: "h23" });
const ET_ZONE = "America/New_York";
const viewerZone = () => { try { return Intl.DateTimeFormat().resolvedOptions().timeZone || "UTC"; } catch { return "UTC"; } };
/** A formatter is slow to make (a page of times made over a hundred, each time it was drawn) and safe to keep. */
const kept = new Map<string, Intl.DateTimeFormat>();
function gb(zone: string, kind: "day" | "clock" | "dayClock"): Intl.DateTimeFormat {
  let f = kept.get(kind + zone);
  if (!f) {
    const at = { hour: "2-digit", minute: "2-digit", hourCycle: "h23" } as const;
    f = new Intl.DateTimeFormat("en-GB", { timeZone: zone, ...(kind === "day" ? { weekday: "short", day: "numeric", month: "short", year: "numeric" } as const
      : kind === "clock" ? at : { ...at, day: "2-digit" } as const) });
    kept.set(kind + zone, f);
  }
  return f;
}
const sameClock = (zone: string, at: Date) =>
  gb(zone, "dayClock").format(at) === gb(ET_ZONE, "dayClock").format(at);
const parts = (d: Date, zone: string) => Object.fromEntries(gb(zone, "day").formatToParts(d).map((p) => [p.type, p.value]));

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
  const own = gb(zone, "clock").format(d);
  return `${own} (${et} ET)`;
}
/** The viewer's own clock time alone ("16:16"); New York's with its zone for a viewer there ("10:16 ET"). */
export const ownTime = (iso: string) => clock(iso).replace(/ \(.*\)$/, "");
/** "1 share", "9 shares"; a fraction keeps up to four decimals. */
export const shares = (n: number) => `${Number.isInteger(n) ? n : Number(n.toFixed(4))} ${n === 1 ? "share" : "shares"}`;

export const timeEt = (iso: string) => etTime.format(new Date(iso));
/** Kept for its callers: the same as `clock`. */
export const timeBoth = (iso: string) => clock(iso);
/** A timestamp's day in New York, as `dateWord`. */
export const dateEt = (iso: string) => dateWord(iso);
/** A calendar day (YYYY-MM-DD), as `dateWord`. */
export const day = (isoDate: string) => dateWord(isoDate);

export const R = (pnl: number | null, risk: number | null) =>
  pnl === null || !risk ? "—" : (pnl >= 0 ? "+" : "−") + Math.abs(pnl / risk).toFixed(1) + "R";
/** The time of day here, always in 24 hours ("18:40"): one clock on every page (audit 8, W8-14), also after
 *  travelling with the page open (R26-APP-1). Of another day with its day: "Fri 1 Jan, 01:30" (R61-PHONE-2). */
export const atClock = (ms: number) => {
  const z = viewerZone(), at = gb(z, "clock").format(ms), of = gb(z, "day"), p = parts(new Date(ms), z);
  return of.format(ms) === of.format(Date.now()) ? at : `${p.weekday} ${p.day} ${p.month}, ${at}`;
};
