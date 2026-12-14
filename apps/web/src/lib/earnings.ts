// "Upcoming earnings" on Home (kb_upcoming_earnings, migration 0054): the next earnings reports of the stocks the paper
// run holds, within 30 days. DISPLAY ONLY: the engine never reads this calendar (decision 20: a pre-earnings filter
// needs its pre-registered test to pass gate v3.1 and the stakeholder's approval first).
//
// Source: Alpha Vantage's EARNINGS_CALENDAR, fetched once a day by scripts/fetch_av_earnings.py. Its free key is for
// personal, non-commercial use, so the database answers the owner only, and the card says where the data comes from.
// Untrusted values: every field is checked here and rendered as text only.
//
// Third audit, W-6 (28 Nov 2026): with nothing to list the card said "No earnings reports for your holdings in the next
// 30 days." while the calendar had no row at all for five of the six stocks held. An empty answer has two causes that
// must never read the same:
// - the calendar HAS a date for the stock and it is later than the window: "no report in the next 30 days", known;
// - the calendar gave NO date for the stock: not known. That is missing data, never an all-clear.
// The card tells them apart without a new database function: it asks kb_upcoming_earnings for its longest window
// (LOOKAHEAD_DAYS, the function's own limit and about as far as the source's three-month calendar reaches), lists the
// reports of the next WINDOW_DAYS, and compares the rest with the stocks the page already knows are held (kb_book,
// loaded by Home). A held stock with a later date is named as clear; one with no row is named as "no calendar data".
// Worded as what this card was given, so it stays true if the table holds a date further out than the function returns.
import { supa } from "./api";
import { dateWord } from "./fmt";

export interface UpcomingReport {
  symbol: string; reportDate: string; daysUntil: number;
  /** "before market" / "after market" when the calendar says; null otherwise (the card omits it) */
  time: "pre-market" | "post-market" | null;
  estimate: number | null; currency: string | null;
  /** #1224 (migration 0075): where the row comes from; rows before 0075 carry none and are Alpha Vantage's */
  source: CalendarSource;
}
export interface Upcoming { today: string; fetchedAt: string | null; items: UpcomingReport[] }

/** #1224 (audit 4, W4-10): Alpha Vantage's free calendar lists only part of the S&P 500, so the data job fills the held
 *  stocks it lacks from Finnhub's free calendar and the database keeps the source per row (migration 0075). */
export type CalendarSource = "alphavantage" | "finnhub";
export const SOURCE_NAME: Record<CalendarSource, string> = { alphavantage: "Alpha Vantage", finnhub: "Finnhub" };

/** The card lists the reports of the next 30 days. */
export const WINDOW_DAYS = 30;
/** What the card asks the database for: kb_upcoming_earnings' longest window (migration 0054 clamps p_days to 1..90). */
export const LOOKAHEAD_DAYS = 90;
/** Data older than this gets a muted "last updated" note. */
export const STALE_MS = 2 * 24 * 3_600_000;
export const SOURCE_TEXT = "Data: Alpha Vantage";

/** The card's footer: the sources of the rows it was given ("Data: Alpha Vantage and Finnhub"); Alpha Vantage alone
 *  when no row names another (the calendar's own source before 0075). */
export function sourceText(items: readonly UpcomingReport[]): string {
  const used = new Set<CalendarSource>(items.map((r) => r.source));
  if (!used.size) return SOURCE_TEXT;
  const names = (["alphavantage", "finnhub"] as const).filter((k) => used.has(k)).map((k) => SOURCE_NAME[k]);
  return `Data: ${names.join(" and ")}`;
}

/** A row's own source note, only when the card mixes sources: "Finnhub" on the rows that are not Alpha Vantage's. */
export function rowSourceText(r: UpcomingReport, items: readonly UpcomingReport[]): string | null {
  return r.source !== "alphavantage" && items.some((x) => x.source !== r.source) ? SOURCE_NAME[r.source] : null;
}
/** The calendar has never been fetched: nothing is known, about any stock. */
export const NOT_LOADED_TEXT = "The earnings calendar has not been loaded yet, so no report dates are known.";
/** The page could not say which stocks are held: the card can list dates, and cannot say what is missing. */
export const HELD_UNKNOWN_TEXT = `No report dates were listed for the next ${WINDOW_DAYS} days. This card could not read your holdings, so it cannot say whether the calendar covers them.`;
export const NOTHING_HELD_TEXT = "No stocks are held, so there are no reports to list.";
export const TIME_LABEL = { "pre-market": "before market", "post-market": "after market" } as const;

const SYMBOL = /^[A-Z][A-Z0-9.-]{0,9}$/;
const DAY = /^\d{4}-\d{2}-\d{2}$/;

const finite = (v: unknown): number | null => {
  const n = v === null || v === undefined || v === "" ? NaN : Number(v);
  return Number.isFinite(n) ? n : null;
};

export function parseReport(x: unknown): UpcomingReport | null {
  if (!x || typeof x !== "object") return null;
  const r = x as Record<string, unknown>;
  const symbol = typeof r.symbol === "string" && SYMBOL.test(r.symbol) ? r.symbol : null;
  const reportDate = typeof r.report_date === "string" && DAY.test(r.report_date) ? r.report_date : null;
  const days = finite(r.days_until);
  if (!symbol || !reportDate || days === null || days < 0 || !Number.isInteger(days)) return null;
  const time = r.report_time === "pre-market" || r.report_time === "post-market" ? r.report_time : null;
  const currency = typeof r.currency === "string" && /^[A-Z]{3}$/.test(r.currency) ? r.currency : null;
  const source: CalendarSource = r.source === "finnhub" ? "finnhub" : "alphavantage";
  return { symbol, reportDate, daysUntil: days, time, estimate: finite(r.estimate), currency, source };
}

/** kb_upcoming_earnings' answer -> the card's data, soonest first; null when it cannot be read at all. */
export function parseUpcoming(data: unknown): Upcoming | null {
  if (!data || typeof data !== "object") return null;
  const d = data as Record<string, unknown>;
  const items = Array.isArray(d.items) ? d.items.map(parseReport).filter((r): r is UpcomingReport => r !== null) : [];
  items.sort((a, b) => a.daysUntil - b.daysUntil || a.symbol.localeCompare(b.symbol));
  const t = typeof d.fetched_at === "string" ? Date.parse(d.fetched_at) : NaN;
  return { today: typeof d.today === "string" ? d.today : "", fetchedAt: Number.isFinite(t) ? new Date(t).toISOString() : null, items };
}

// ---------------------------------------------------------------- what the calendar covers (W-6)

export interface Coverage {
  /** the stocks held, as the page knows them; null when it does not (the book is not read) */
  held: string[] | null;
  /** the reports of the next WINDOW_DAYS: the card's list */
  soon: UpcomingReport[];
  /** held stocks whose next report in the calendar is after the window (their earliest date): known, and not soon */
  later: UpcomingReport[];
  /** held stocks the calendar gave no date for: not known */
  unlisted: string[];
}

/** `held`: the symbols of the book's positions (undefined or null: not read). A stock counts once. */
export function coverage(d: Upcoming, held?: readonly string[] | null): Coverage {
  const soon = d.items.filter((r) => r.daysUntil <= WINDOW_DAYS);
  if (!held) return { held: null, soon, later: [], unlisted: [] };
  const mine = [...new Set(held.filter((s) => SYMBOL.test(s)))].sort();
  const next = new Map<string, UpcomingReport>();
  for (const r of d.items) if (!next.has(r.symbol)) next.set(r.symbol, r); // items are soonest first
  const later = mine.flatMap((s) => { const r = next.get(s); return r && r.daysUntil > WINDOW_DAYS ? [r] : []; });
  return { held: mine, soon, later, unlisted: mine.filter((s) => !next.has(s)) };
}

const shortDate = (iso: string) => dateWord(iso); // #1328
const listed = (xs: string[], max = 8) => (xs.length > max ? `${xs.slice(0, max).join(", ")} and ${xs.length - max} more` : xs.join(", "));

/** What the calendar does say when nothing is due: "No report in the next 30 days for PFE (2 Feb)." Null when the
 *  list has rows, when the holdings are not known, or when the calendar has a later date for none of them. */
export function clearText(c: Coverage): string | null {
  if (c.soon.length || !c.held || !c.later.length) return null;
  const head = `No report in the next ${WINDOW_DAYS} days for`;
  if (c.later.length === c.held.length && c.held.length > 4) return `${head} your ${c.held.length} holdings.`;
  return `${head} ${listed(c.later.map((r) => `${r.symbol} (${shortDate(r.reportDate)})`))}.`;
}

/** What it does not say: "Report dates not listed in the calendar for 5 of your 6 holdings: ABBV, APA, BBY, BIIB, TMO.
 *  A report may be near." (#883: a held stock without a row is named as not listed, never cleared.) Null when the
 *  calendar gave a date for every stock held, or the holdings are not known. */
export function missingText(c: Coverage): string | null {
  if (!c.held || !c.unlisted.length) return null;
  const n = c.unlisted.length, m = c.held.length;
  const whose = m === 1 ? "the stock you hold" : n === m ? `your ${m} holdings` : `${n} of your ${m} holdings`;
  return `${n === 1 ? "Report date" : "Report dates"} not listed in the calendar for ${whose}: ${listed(c.unlisted)}. A report may be near.`;
}

/** "today", "tomorrow", "in 5 days". */
export const untilText = (n: number) => (n <= 0 ? "today" : n === 1 ? "tomorrow" : `in ${n} days`);

/** "Thu 28 Jan" (the report date is a calendar day: no time zone shift). */
export const dateText = (iso: string) => dateWord(iso); // #1328

/** "Est. EPS $2.35" (other currencies by code); null without an estimate. */
export function estimateText(r: UpcomingReport): string | null {
  if (r.estimate === null) return null;
  const v = r.estimate.toFixed(2);
  return `Est. EPS ${!r.currency || r.currency === "USD" ? `$${v}` : `${v} ${r.currency}`}`;
}

/** The muted "last updated" note when the calendar is older than STALE_MS (or has never been fetched). */
export function staleText(fetchedAt: string | null, now: number): string | null {
  if (!fetchedAt) return null;
  const age = now - Date.parse(fetchedAt);
  if (age <= STALE_MS) return null;
  return `Last updated ${dateWord(fetchedAt)}`;
}

/** null before migration 0054 (the card shows nothing); any other error is thrown. */
export async function fetchUpcoming(): Promise<Upcoming | null> {
  const { data, error } = await supa.rpc("kb_upcoming_earnings", { p_days: LOOKAHEAD_DAYS });
  if (error) {
    if (error.code === "PGRST202" || error.code === "42883" || /could not find the function|does not exist/i.test(error.message ?? "")) return null;
    throw Object.assign(new Error(error.message), { code: error.code });
  }
  return parseUpcoming(data);
}
