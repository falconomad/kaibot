// #797: "Upcoming earnings" on Home (lib/earnings.ts, components/UpcomingEarnings.tsx, migration 0054). Display only.
import { describe, expect, it, vi } from "vitest";
import { renderToStaticMarkup } from "react-dom/server";
import { EarningsCard } from "./components/UpcomingEarnings";
import linesSrc from "./components/Lines.tsx?raw";
import earningsSrc from "./lib/earnings.ts?raw";
import liveSrc from "./pages/Home.tsx?raw";
import { HELD_UNKNOWN_TEXT, LOOKAHEAD_DAYS, NOTHING_HELD_TEXT, NOT_LOADED_TEXT, SOURCE_TEXT, STALE_MS, WINDOW_DAYS, clearText, coverage, dateText, estimateText, missingText,
  parseUpcoming, rowSourceText, sourceText, staleText, untilText, type Upcoming } from "./lib/earnings";

vi.mock("./lib/api", () => import("./pages/testkit-api"));

const NOW = Date.parse("2026-11-27T12:00:00Z");
const RAW = {
  today: "2026-11-27", source: "alphavantage", fetched_at: "2026-11-27T01:00:05Z",
  items: [
    { symbol: "MSFT", report_date: "2026-12-02", days_until: 5, report_time: "post-market", estimate: "3.1", currency: "USD" },
    { symbol: "AAPL", report_date: "2026-11-28", days_until: 1, report_time: null, estimate: null, currency: "USD" },
    { symbol: "<b>x</b>", report_date: "2026-11-29", days_until: 2 },          // not a symbol: dropped
    { symbol: "NVDA", report_date: "soon", days_until: 3 },                     // not a date: dropped
    { symbol: "SAP", report_date: "2026-12-10", days_until: 13, report_time: "pre-market", estimate: 1.5, currency: "EUR" },
  ],
};

describe("parsing kb_upcoming_earnings", () => {
  it("keeps valid rows only, soonest first, numbers from strings, unknown time as null", () => {
    const d = parseUpcoming(RAW)!;
    expect(d.items.map((r) => r.symbol)).toEqual(["AAPL", "MSFT", "SAP"]);
    expect(d.items[1]).toEqual({ symbol: "MSFT", reportDate: "2026-12-02", daysUntil: 5, time: "post-market", estimate: 3.1, currency: "USD", source: "alphavantage" });
    expect(d.items[0].time).toBeNull();
    expect(d.fetchedAt).toBe("2026-11-27T01:00:05.000Z");
    expect(parseUpcoming(null)).toBeNull();
    expect(parseUpcoming({ items: "x" })!.items).toEqual([]);
  });
  it("words", () => {
    expect([untilText(0), untilText(1), untilText(5)]).toEqual(["today", "tomorrow", "in 5 days"]);
    expect(dateText("2026-12-02")).toBe("Wed 2 Dec");
    const [aapl, msft, sap] = parseUpcoming(RAW)!.items;
    expect([estimateText(aapl), estimateText(msft), estimateText(sap)]).toEqual([null, "Est. EPS $3.10", "Est. EPS 1.50 EUR"]);
  });
  it("a 'last updated' note only when the data is older than two days", () => {
    expect(staleText("2026-11-27T01:00:00Z", NOW)).toBeNull();
    expect(staleText(new Date(NOW - STALE_MS + 1000).toISOString(), NOW)).toBeNull();
    expect(staleText("2026-11-24T01:00:00Z", NOW)).toBe("Last updated Mon 23 Nov");
    expect(staleText(null, NOW)).toBeNull();
  });
});

describe("#1224: the source of each row (migration 0075: Finnhub fills what Alpha Vantage lacks)", () => {
  const mixed = parseUpcoming({ ...RAW, sources: ["alphavantage", "finnhub"], items: [
    { symbol: "MA", report_date: "2026-11-29", days_until: 2, report_time: "pre-market", source: "finnhub" },
    { symbol: "V", report_date: "2026-12-01", days_until: 4, source: "alphavantage" },
    { symbol: "TMO", report_date: "2026-12-03", days_until: 6, source: "yahoo" },  // unknown source: Alpha Vantage's, as before 0075
  ] })!;
  it("reads the source per row and names every source used in the footer", () => {
    expect(mixed.items.map((r) => r.source)).toEqual(["finnhub", "alphavantage", "alphavantage"]);
    expect(sourceText(mixed.items)).toBe("Data: Alpha Vantage and Finnhub");
    expect(sourceText(parseUpcoming(RAW)!.items)).toBe(SOURCE_TEXT);   // rows before 0075 carry no source
    expect(sourceText([])).toBe(SOURCE_TEXT);
    expect(sourceText(mixed.items.slice(0, 1))).toBe("Data: Finnhub");
  });
  it("marks a Finnhub row only when the list mixes sources", () => {
    expect(rowSourceText(mixed.items[0], mixed.items)).toBe("Finnhub");
    expect(rowSourceText(mixed.items[1], mixed.items)).toBeNull();
    expect(rowSourceText(mixed.items[0], mixed.items.slice(0, 1))).toBeNull();
    const html = renderToStaticMarkup(<EarningsCard data={mixed} held={["MA", "V", "TMO"]} now={NOW} />);
    expect(html).toContain("in 2 days · before market · Finnhub");
    expect(html).toContain("Data: Alpha Vantage and Finnhub");
  });
});

describe("the card", () => {
  it("lists symbol, date, days until, the time only when known, the estimate, and the source", () => {
    const html = renderToStaticMarkup(<EarningsCard data={parseUpcoming(RAW)!} now={NOW} />);
    expect(html).toContain("Upcoming earnings");
    expect(html).toContain("AAPL");
    expect(html).toContain("tomorrow</span>");                // AAPL: no time, so nothing after "tomorrow"
    expect(html).toContain("in 5 days · after market");
    expect(html).toContain("in 13 days · before market");
    expect(html).toContain("Est. EPS $3.10");
    expect(html).toContain(SOURCE_TEXT);
    expect(html).not.toContain("Last updated");
    expect(html).not.toContain("<b>x</b>");
  });
  it("the muted note when the data is old", () => {
    const html = renderToStaticMarkup(<EarningsCard data={{ today: "2026-11-27", fetchedAt: "2026-11-20T01:00:00Z", items: [] }} held={[]} now={NOW} />);
    expect(html).toContain("Last updated Thu 19 Nov");
  });
  it("is in the lazy Lines chunk, for the owner only, behind its own error boundary, with the holdings Home has loaded", () => {
    expect(linesSrc).toContain('viewer === "owner" && earnings && <ErrorBoundary name="Upcoming earnings"><UpcomingEarnings held={held} />');
    expect(liveSrc).toContain("held={book ? [...book.positions, ...book.now?.bought ?? []].map((p) => p.symbol) : undefined}");
  });
});

// Third audit, W-6 (28 Nov 2026): the calendar held 70 symbols from one fetch, five of the six stocks held had no row,
// and the card said "No earnings reports for your holdings in the next 30 days." An empty answer is two different
// things: a date later than the window (known), or no date at all (not known). The card says which, by name.
describe("W-6: no report in the next 30 days is not the same as no calendar data", () => {
  const HELD = ["ABBV", "APA", "BBY", "BIIB", "PFE", "TMO"];
  const row = (symbol: string, report_date: string, days_until: number) => ({ symbol, report_date, days_until, report_time: null, estimate: null, currency: "USD" });
  const answer = (items: unknown[], fetched_at: string | null = "2026-11-27T10:40:39Z") => parseUpcoming({ today: "2026-11-27", source: "alphavantage", fetched_at, items })!;
  // the live answer of 28 Nov 2026, asked for 90 days: only PFE has a row (2 Feb 2027)
  const LIVE = answer([row("PFE", "2027-02-02", 67)]);
  const card = (d: Upcoming, held?: string[] | null) => renderToStaticMarkup(<EarningsCard data={d} held={held} now={NOW} />);
  const says = (html: string) => [...html.matchAll(/<p class="er-empty"[^>]*>([^<]*)<\/p>/g)].map((m) => m[1].replace(/&#x27;/g, "'"));

  it("the live case: PFE is known and later; the other five have no calendar data, by name", () => {
    const c = coverage(LIVE, HELD);
    expect(c.soon).toEqual([]);
    expect(c.later.map((r) => r.symbol)).toEqual(["PFE"]);
    expect(c.unlisted).toEqual(["ABBV", "APA", "BBY", "BIIB", "TMO"]);
    expect(clearText(c)).toBe("No report in the next 30 days for PFE (Tue 2 Feb 2027).");
    expect(missingText(c)).toBe("Report dates not listed in the calendar for 5 of your 6 holdings: ABBV, APA, BBY, BIIB, TMO. A report may be near.");
    const html = card(LIVE, HELD);
    expect(says(html)).toEqual([clearText(c), missingText(c)]);
    expect(html).not.toContain("<ul");
    // the audit's acceptance test: a held stock the calendar lacks is named, and the all-clear is never printed
    for (const s of c.unlisted) expect(html).toContain(s);
    // #883's "Done when": the held stock the calendar lacks is named as "not listed"
    expect(html).toMatch(/not listed in the calendar for 5 of your 6 holdings: ABBV, APA, BBY, BIIB, TMO\./);
    expect(html).not.toMatch(/No earnings reports/);
  });
  it("the old all-clear is gone from the code (its comment says what it was)", () => {
    const code = earningsSrc.split("\n").filter((l) => !/^\s*(\/\/|\*|\/\*)/.test(l)).join("\n");
    expect(code).not.toMatch(/No earnings reports/);
    expect(code).not.toMatch(/EMPTY_TEXT/);
  });
  it("every holding has a later date: then, and only then, 'no report in the next 30 days' for all of them", () => {
    const all = answer(HELD.map((s, i) => row(s, "2027-01-20", 54 + i)));
    const c = coverage(all, HELD);
    expect(clearText(c)).toBe("No report in the next 30 days for your 6 holdings.");
    expect(missingText(c)).toBeNull();
    expect(says(card(all, HELD))).toEqual(["No report in the next 30 days for your 6 holdings."]);
    const two = answer([row("PFE", "2027-02-02", 67), row("TMO", "2027-01-28", 62)]);
    expect(says(card(two, ["PFE", "TMO"]))).toEqual(["No report in the next 30 days for PFE (Tue 2 Feb 2027), TMO (Thu 28 Jan 2027)."]);
  });
  it("no holding has a row at all: no calendar data for any of them, and nothing reads as clear", () => {
    const c = coverage(answer([]), HELD);
    expect(clearText(c)).toBeNull();
    expect(missingText(c)).toBe("Report dates not listed in the calendar for your 6 holdings: ABBV, APA, BBY, BIIB, PFE, TMO. A report may be near.");
    expect(says(card(answer([]), HELD))).toEqual([missingText(c)]);
    expect(missingText(coverage(answer([]), ["TMO"]))).toBe("Report date not listed in the calendar for the stock you hold: TMO. A report may be near.");
  });
  it("a report inside the window is listed, and the stocks without data are still named under the list", () => {
    const d = answer([row("BBY", "2026-12-03", 6), row("PFE", "2027-02-02", 67)]);
    const html = card(d, HELD);
    expect(html).toContain("<ul");
    expect(html).toContain("in 6 days");
    expect(html).not.toContain("2 Feb"); // the list is the next 30 days; PFE's later date is not a row
    expect(says(html)).toEqual(["Report dates not listed in the calendar for 4 of your 6 holdings: ABBV, APA, BIIB, TMO. A report may be near."]);
  });
  it("the window: day 30 is listed, day 31 is 'later'; the card asks the database for its longest window", () => {
    const d = answer([row("PFE", "2026-12-27", 30), row("TMO", "2026-12-28", 31)]);
    const c = coverage(d, ["PFE", "TMO"]);
    expect([c.soon.map((r) => r.symbol), c.later.map((r) => r.symbol), c.unlisted]).toEqual([["PFE"], ["TMO"], []]);
    expect([WINDOW_DAYS, LOOKAHEAD_DAYS]).toEqual([30, 90]);
    expect(earningsSrc).toContain('supa.rpc("kb_upcoming_earnings", { p_days: LOOKAHEAD_DAYS })');
  });
  it("a stock with two rows counts by its next report; a holding counts once", () => {
    const d = answer([row("PFE", "2027-02-02", 67), row("PFE", "2027-02-20", 85)]);
    const c = coverage(d, ["PFE", "PFE"]);
    expect([c.held, c.later.length, c.later[0].reportDate]).toEqual([["PFE"], 1, "2027-02-02"]);
  });
  it("the holdings not read: dates can be listed, and the card says it cannot tell what is missing", () => {
    expect(says(card(LIVE))).toEqual([HELD_UNKNOWN_TEXT]);
    expect(says(card(LIVE, null))).toEqual([HELD_UNKNOWN_TEXT]);
    expect(HELD_UNKNOWN_TEXT).toBe("No report dates were listed for the next 30 days. This card could not read your holdings, so it cannot say whether the calendar covers them.");
    // with a report inside the window the list speaks for itself
    expect(says(card(answer([row("BBY", "2026-12-03", 6)])))).toEqual([]);
  });
  it("nothing held; and a calendar that was never fetched", () => {
    expect(says(card(answer([]), []))).toEqual([NOTHING_HELD_TEXT]);
    expect(NOTHING_HELD_TEXT).toBe("No stocks are held, so there are no reports to list.");
    const never = answer([], null);
    expect(never.fetchedAt).toBeNull();
    expect(says(card(never, HELD))).toEqual([NOT_LOADED_TEXT]);
    expect(NOT_LOADED_TEXT).toBe("The earnings calendar has not been loaded yet, so no report dates are known.");
  });
  it("long lists stay short: the first eight names, then how many more", () => {
    const many = Array.from({ length: 12 }, (_, i) => `S${String.fromCharCode(65 + i)}`);
    expect(missingText(coverage(answer([]), many))).toBe("Report dates not listed in the calendar for your 12 holdings: SA, SB, SC, SD, SE, SF, SG, SH and 4 more. A report may be near.");
  });
});
