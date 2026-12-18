// #1070: the /api/extended function (api/extended.ts) with fetch stubbed: no network, no keys.
// - Owner only, before anything else.
// - Keys: #835's data pair only. Without it the answer is unavailable and Alpaca is not asked; the trading pair is never
//   read or sent, even when it is in the environment.
// - Only outside the regular session: inside it, and on the weekend, Alpaca is never asked.
// - The held stocks come from the database (kb_runs, kb_book), never from the broker's positions.
// - One GET of the data host's snapshots with feed=sip; a 403 there (the subscription) falls back to delayed_sip once,
//   and only delayed_sip for the next hour. Never anything but a GET to that one address.
// - At most one upstream read a minute per instance; the answer is {available, as_of, window, feed, prints}.
import { describe, expect, it } from "vitest";
import { EXCLUDED_CONDITIONS, MAX_CALLERS, MIN_GAP_MS, SNAPSHOTS_URL, cacheFor, handle, newCache, printsOf, snapshotsUrl, windowNow, windowStart } from "../api/extended";
import { extWindow } from "../api/_extsession";
import SOURCE from "../api/extended.ts?raw";
import VERCEL from "../vercel.json";

const OVERNIGHT = Date.parse("2026-12-08T08:12:00Z"); // Tuesday 03:12 ET
const AFTER = Date.parse("2026-12-07T23:42:00Z"); // Monday 18:42 ET
const PRE = Date.parse("2026-12-08T13:05:00Z"); // Tuesday 08:05 ET
const REGULAR = Date.parse("2026-12-08T17:40:00Z"); // Tuesday 12:40 ET
const SATURDAY = Date.parse("2026-12-12T17:00:00Z");
const ENV = { VITE_SUPABASE_URL: "https://db.example.co", VITE_SUPABASE_PUBLISHABLE_KEY: "sb_publishable_test",
  ALPACA_DATA_KEY: "DATAKEY", ALPACA_DATA_SECRET: "DATASECRET" };
/** The real paper run's trading pair (#835): it may sit in the environment, and this route never reads or sends it. */
const TRADING = { ALPACA_API_KEY: "PKTRADINGKEY00", ALPACA_SECRET: "trading-secret-never-sent", ALPACA_API_SECRET: "trading-secret-2" };
const BOOK = { run_id: 7, session: "2026-12-07", positions: [
  { rule: "trend_momentum", symbol: "XOM", qty: 20, mark: 160.62 }, { rule: "other", symbol: "XOM", qty: 5, mark: 160.62 },
  { rule: "trend_momentum", symbol: "ABBV", qty: 5, mark: 286.01 }] };
const trade = (p: number, t: string) => ({ latestTrade: { t, x: "D", p, s: 10, c: ["@", "T"], i: 1, z: "A" }, latestQuote: { ap: p + 0.05, bp: p - 0.05 } });
const SNAPS = { ABBV: trade(287.1, "2026-12-08T08:11:30Z"), XOM: trade(161.2, "2026-12-08T08:05:00.25Z") };

type Call = { url: string; method: string; headers: Record<string, string> };
function stub(o: { sip?: number; owner?: boolean; snaps?: unknown; runs?: unknown } = {}) {
  const calls: Call[] = [];
  const f = (async (input: RequestInfo | URL, init?: RequestInit) => {
    const url = String(input), method = (init?.method ?? "GET").toUpperCase();
    calls.push({ url, method, headers: (init?.headers ?? {}) as Record<string, string> });
    const res = (v: unknown, status = 200) => new Response(JSON.stringify(v), { status, headers: { "content-type": "application/json" } });
    if (url.endsWith("/kb_me")) return res({ owner: o.owner ?? true });
    if (url.endsWith("/kb_runs")) return res(o.runs ?? [{ id: 6, kind: "paper", status: "ended" }, { id: 7, kind: "paper", status: "running" }]);
    if (url.endsWith("/kb_book")) return res(BOOK);
    if (url.includes("feed=sip") && o.sip) return res({ message: "subscription does not permit querying recent SIP data" }, o.sip);
    return res(o.snaps ?? SNAPS);
  }) as typeof fetch;
  return { f, calls, alpaca: () => calls.filter((c) => c.url.includes("alpaca.markets")) };
}
const req = (method = "GET") => new Request("https://kaibot.test/api/extended", { method, headers: { authorization: "Bearer abc.def.ghi" } });
const body = async (r: Response) => r.json() as Promise<Record<string, unknown>>;

describe("the windows", () => {
  it("labels pre-market, after hours and overnight, and none in the regular session or on the weekend", () => {
    expect(extWindow(PRE)).toBe("pre");
    expect(extWindow(AFTER)).toBe("after");
    expect(extWindow(OVERNIGHT)).toBe("overnight");
    expect(extWindow(Date.parse("2026-12-07T01:30:00Z"))).toBe("overnight"); // Sunday 20:30 ET
    expect(extWindow(REGULAR)).toBeNull();
    expect(extWindow(SATURDAY)).toBeNull();
    expect(extWindow(Date.parse("2026-12-12T01:30:00Z"))).toBeNull(); // Friday 20:30 ET: no overnight into Saturday
  });
});

describe("GET /api/extended", () => {
  it("overnight: the book's stocks from the database, one snapshots GET with feed=sip, each stock's latest trade", async () => {
    const s = stub();
    const r = await handle(req(), ENV, s.f, () => OVERNIGHT, newCache());
    expect(await body(r)).toEqual({ available: true, as_of: new Date(OVERNIGHT).toISOString(), window: "overnight", feed: "sip",
      prints: [{ symbol: "ABBV", price: 287.1, at: "2026-12-08T08:11:30.000Z" }, { symbol: "XOM", price: 161.2, at: "2026-12-08T08:05:00.250Z" }] });
    expect(s.alpaca()).toEqual([expect.objectContaining({ url: `${SNAPSHOTS_URL}?symbols=ABBV,XOM&feed=sip`, method: "GET" })]);
    expect(s.calls.some((c) => c.url.includes("/v2/positions") || c.url.includes("paper-api"))).toBe(false);
    expect(s.calls.find((c) => c.url.endsWith("/kb_book"))).toBeTruthy();
  });

  it("the regular session and the weekend: Alpaca is never asked", async () => {
    for (const t of [REGULAR, SATURDAY]) {
      const s = stub();
      expect(await body(await handle(req(), ENV, s.f, () => t, newCache()))).toEqual({ available: true, as_of: null, window: null, feed: null, prints: [] });
      expect(s.alpaca()).toEqual([]);
    }
  });

  it("a 403 on SIP (the subscription) falls back to delayed_sip once, then only delayed_sip for the hour", async () => {
    const s = stub({ sip: 403 }), c = newCache();
    let t = AFTER;
    const a = await body(await handle(req(), ENV, s.f, () => t, c));
    expect(a.feed).toBe("delayed_sip");
    expect(s.alpaca().map((x) => x.url.split("feed=")[1])).toEqual(["sip", "delayed_sip"]);
    t += MIN_GAP_MS;
    await handle(req(), ENV, s.f, () => t, c);
    expect(s.alpaca().map((x) => x.url.split("feed=")[1])).toEqual(["sip", "delayed_sip", "delayed_sip"]);
  });

  it("is gentle: at most one upstream read a minute per instance", async () => {
    // #1269 D4-9: the prints must be pre-market's own (after 04:00 ET), or they are not shown under that label
    const s = stub({ snaps: { ABBV: trade(287.1, "2026-12-08T12:59:00Z"), XOM: trade(161.2, "2026-12-08T13:01:00Z") } }), c = newCache();
    let t = PRE;
    await Promise.all([handle(req(), ENV, s.f, () => t, c), handle(req(), ENV, s.f, () => t, c)]);
    t += 30_000;
    expect((await body(await handle(req(), ENV, s.f, () => t, c))).prints).toHaveLength(2); // served from memory
    expect(s.alpaca()).toHaveLength(1);
    t += 30_000;
    await handle(req(), ENV, s.f, () => t, c);
    expect(s.alpaca()).toHaveLength(2);
  });

  it("owner only; GET only: nothing is read otherwise", async () => {
    const s = stub({ owner: false });
    expect((await handle(req(), ENV, s.f, () => OVERNIGHT, newCache())).status).toBe(403);
    expect((await handle(req("POST"), ENV, s.f, () => OVERNIGHT, newCache())).status).toBe(405);
    expect(s.alpaca()).toEqual([]);
  });

  it("keys: the data pair is what Alpaca's data host gets, and no key goes anywhere else", async () => {
    const s = stub();
    const a = await body(await handle(req(), { ...ENV, ...TRADING }, s.f, () => OVERNIGHT, newCache()));
    expect(a.available).toBe(true);
    expect(s.alpaca()).toHaveLength(1);
    expect(s.alpaca()[0].headers["APCA-API-KEY-ID"]).toBe("DATAKEY");
    expect(s.alpaca()[0].headers["APCA-API-SECRET-KEY"]).toBe("DATASECRET");
    for (const c of s.calls.filter((x) => !x.url.includes("alpaca.markets"))) expect(JSON.stringify(c.headers)).not.toMatch(/DATAKEY|DATASECRET/);
  });

  it("keys: no data pair (or half of it) is unavailable and Alpaca is not asked, even with the trading pair set", async () => {
    const { ALPACA_DATA_KEY: _k, ALPACA_DATA_SECRET: _s, ...noData } = ENV;
    for (const env of [{ ...noData, ...TRADING }, { ...ENV, ...TRADING, ALPACA_DATA_SECRET: "" }, { ...ENV, ...TRADING, ALPACA_DATA_KEY: undefined }]) {
      const s = stub();
      const a = await body(await handle(req(), env, s.f, () => OVERNIGHT, newCache()));
      expect(a).toEqual({ available: false, as_of: null, window: null, feed: null, prints: [] });
      expect(s.alpaca()).toEqual([]);
    }
  });

  it("keys: the trading pair is never read or sent", async () => {
    const s = stub();
    await handle(req(), { ...ENV, ...TRADING }, s.f, () => OVERNIGHT, newCache());
    expect(JSON.stringify(s.calls)).not.toMatch(/PKTRADINGKEY00|trading-secret/);
    expect(SOURCE).not.toMatch(/ALPACA_API_KEY|ALPACA_SECRET|ALPACA_API_SECRET|ALPACA_BASE_URL/);
  });

  it("no running paper run: nothing held, Alpaca not asked", async () => {
    const s = stub({ runs: [{ id: 6, kind: "paper", status: "ended" }] });
    expect((await body(await handle(req(), ENV, s.f, () => OVERNIGHT, newCache()))).prints).toEqual([]);
    expect(s.alpaca()).toEqual([]);
  });

  it("a stock without a readable trade has no print; the file holds one Alpaca address, no order endpoint", () => {
    expect(printsOf({ XOM: { latestTrade: { p: "x" } }, ABBV: SNAPS.ABBV }, ["ABBV", "XOM"]).map((p) => p.symbol)).toEqual(["ABBV"]);
    expect(snapshotsUrl(["BRK.B"], "sip")).toBe(`${SNAPSHOTS_URL}?symbols=BRK.B&feed=sip`);
    expect(SOURCE).not.toMatch(/\/v2\/orders|\/v2\/positions|method: "(POST|DELETE|PATCH|PUT)", signal, *\n?\s*headers: \{ "APCA/);
    expect((VERCEL.functions as Record<string, { maxDuration: number }>)["api/extended.ts"].maxDuration).toBeLessThanOrEqual(10);
  });
});

// #1269 D4-9 (audit 4, for area W): a latest trade only under the label of its own window, only a priced trade, and one
// cache per caller.
describe("D4-9: the latest trade belongs to the window it is shown in", () => {
  it("the window's start: 04:00 pre-market, the close after hours, 20:00 the evening before overnight", () => {
    expect(new Date(windowStart(PRE)!).toISOString()).toBe("2026-12-08T09:00:00.000Z");      // 04:00 ET (EST)
    expect(new Date(windowStart(AFTER)!).toISOString()).toBe("2026-12-07T21:00:00.000Z");    // 16:00 ET
    expect(new Date(windowStart(OVERNIGHT)!).toISOString()).toBe("2026-12-08T01:00:00.000Z"); // Mon 20:00 ET
    expect(new Date(windowStart(Date.parse("2026-12-08T02:30:00Z"))!).toISOString()).toBe("2026-12-08T01:00:00.000Z"); // 21:30 ET
    expect(windowStart(REGULAR)).toBeNull();
    expect(windowStart(SATURDAY)).toBeNull();
  });

  it("the regular session's last print is not shown as pre-market; a future or excluded trade is not shown", () => {
    const since = windowStart(PRE)!;
    const snaps = {
      XOM: trade(160.62, "2026-12-07T20:59:59Z"),                                   // Monday's last regular print
      ABBV: trade(287.1, "2026-12-08T12:59:00Z"),                                    // pre-market
      MA: trade(510, "2026-12-08T14:30:00Z"),                                        // after the clock: not read
      TMO: { latestTrade: { t: "2026-12-08T13:00:00Z", p: 520, c: ["@", "Z"] } },     // sold out of sequence
      V: { latestTrade: { t: "2026-12-08T13:01:00Z", p: 330, c: ["@", "T", "I"] } },  // form T odd lot: kept
    };
    const syms = ["ABBV", "MA", "TMO", "V", "XOM"];
    expect(printsOf(snaps, syms, since, PRE).map((p) => p.symbol)).toEqual(["ABBV", "V"]);
    expect(printsOf(snaps, syms, null, PRE)).toEqual([]);   // no window: nothing
    expect(printsOf(snaps, syms).map((p) => p.symbol)).toEqual(["ABBV", "MA", "V", "XOM"]); // without a window: as before, conditions still read
    expect(["Z", "U", "4", "9", "W"].every((c) => EXCLUDED_CONDITIONS.has(c))).toBe(true);
    expect(["@", "T", "I", "F"].some((c) => EXCLUDED_CONDITIONS.has(c))).toBe(false);
  });

  it("through the route: a stock with no trade in the window has no print", async () => {
    const s = stub({ snaps: { ABBV: trade(287.1, "2026-12-08T12:59:00Z"), XOM: trade(160.62, "2026-12-07T20:59:59Z") } });
    const a = await body(await handle(req(), ENV, s.f, () => PRE, newCache()));
    expect((a.prints as { symbol: string }[]).map((p) => p.symbol)).toEqual(["ABBV"]);
  });

  it("one cache per caller, by the session's user id; at most MAX_CALLERS kept", () => {
    const tok = (sub: string) => `Bearer h.${btoa(JSON.stringify({ sub })).replace(/=+$/, "")}.s`;
    const m = new Map();
    const a = cacheFor(tok("u1"), m), b = cacheFor(tok("u2"), m);
    expect(a).not.toBe(b);
    expect(cacheFor(tok("u1"), m)).toBe(a);
    expect(cacheFor("Bearer abc.def.ghi", m)).not.toBe(a);   // unreadable token: its own cache
    for (let i = 0; i < MAX_CALLERS + 3; i++) cacheFor(tok(`x${i}`), m);
    expect(m.size).toBe(MAX_CALLERS);
  });
});

describe("W6-35 (#1599): the server's window follows the NYSE calendar", () => {
  it("an early close (24 Dec 2026, 13:00 ET): after hours from 13:00, not 16:00", () => {
    expect(windowNow(Date.parse("2026-12-24T18:30:00Z"))).toBe("after"); // 13:30 ET
    expect(windowNow(Date.parse("2026-12-24T17:30:00Z"))).toBeNull();    // 12:30 ET, the session
  });
  it("a weekday holiday (Christmas): no pre-market or after hours; the overnight session still counts", () => {
    expect(windowNow(Date.parse("2026-12-25T12:00:00Z"))).toBeNull();    // 07:00 ET
    expect(windowNow(Date.parse("2026-12-25T22:00:00Z"))).toBeNull();    // 17:00 ET
    expect(windowNow(Date.parse("2026-11-27T02:00:00Z"))).toBe("overnight"); // Thanksgiving, 21:00 ET: the overnight session
  });
});
