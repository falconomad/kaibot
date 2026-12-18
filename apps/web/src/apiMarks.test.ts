// The /api/marks serverless function (api/marks.ts) with fetch stubbed: no network, no keys.
// Stakeholder, 19 Nov 2026: "why the amounts on the dashboard are not updating in realtime". The function reads what the
// paper run holds, with the price of each stock now, so the page can mark the book between two closes.
// 1. Owner only: the caller's own session is checked with an owner-only RPC before anything else is read, on every
//    request, a cached answer included.
// 2. #835 (audit 3 O-3 / O-12): the held stocks come from the database (kb_runs, kb_book), never from the broker; the
//    one Alpaca call is a GET of the snapshots on the data host, with the DATA pair (ALPACA_DATA_KEY/SECRET), never
//    the trading pair.
// 3. At most one upstream window per 10 seconds per instance, never a retry, a hard timeout.
// 4. The answer is {available, as_of, positions: [{symbol, qty, price, prev_close}], spy} and nothing else.
// 5. SPY (stakeholder, 24 Nov 2026): its last trade and the close of the session before it, in the same snapshots
//    call; a SPY it cannot read never fails the positions.
import { afterEach, describe, expect, it, vi } from "vitest";
import { DATA_URL, KEEP_MS, MAX_CALLERS, MAX_HELD, MIN_GAP_MS, SNAPSHOTS_URL, TIMEOUT_MS, cacheFor, handle, newCache, snapshotsUrl, spyOf } from "../api/marks";

import SOURCE from "../api/marks.ts?raw";
import VERCEL from "../vercel.json";

const T0 = Date.parse("2026-11-19T17:40:00.000Z"); // Thursday 12:40 ET: the market is open
const SECRET = "data-secret-never-shown", KEYID = "PKDATAKEYID000";
const TRADING_SECRET = "trading-secret-never-read", TRADING_ID = "PKTRADINGID000";
const ENV = { VITE_SUPABASE_URL: "https://db.example.co", VITE_SUPABASE_PUBLISHABLE_KEY: "sb_publishable_test",
  ALPACA_DATA_KEY: KEYID, ALPACA_DATA_SECRET: SECRET,
  // the trading pair may still be in Vercel's environment until the owner removes it: it is never read
  ALPACA_API_KEY: TRADING_ID, ALPACA_SECRET: TRADING_SECRET, ALPACA_BASE_URL: "https://paper-api.alpaca.markets" };
const NONE = { available: false, as_of: null, positions: [] };

// The run's book as kb_book sends it (0028): one row per rule and stock; XOM held by two rules.
const pos = (rule: string, symbol: string, qty: number) => ({ rule, symbol, qty, avg_cost: 150, last: 160, mark: 160, opened_session: "2026-11-18" });
const BOOK = { run_id: 7, session: "2026-11-18", positions: [pos("trend_momentum", "ABBV", 5), pos("trend_momentum", "XOM", 12), pos("index_core", "XOM", 8)] };
const RUNS = [{ id: 9, kind: "backtest", status: "running" }, { id: 7, kind: "paper", status: "running" }, { id: 3, kind: "paper", status: "ended" }];
// A snapshot as the data host sends it (GET /v2/stocks/snapshots?symbols=...&feed=iex): the day's bar and the one before.
const bar = (t: string, c: number) => ({ t, o: c, h: c, l: c, c, v: 1000, n: 10, vw: c });
const snap = (p = 662.1, t = "2026-11-19T17:39:59.5Z", daily = bar("2026-11-19T05:00:00Z", 661), prev = bar("2026-11-18T05:00:00Z", 659.3)) => ({
  latestTrade: { t, x: "V", p, s: 100, c: ["@"], i: 1, z: "B" }, latestQuote: { t, ax: "V", ap: p + 0.01, as: 1, bx: "V", bp: p - 0.01, bs: 1 },
  minuteBar: bar("2026-11-19T17:39:00Z", p), dailyBar: daily, prevDailyBar: prev });
const SNAPS = { SPY: snap(), XOM: snap(158.68, "2026-11-19T17:39:58Z", bar("2026-11-19T05:00:00Z", 159), bar("2026-11-18T05:00:00Z", 160.58)),
  ABBV: snap(282.365, "2026-11-19T17:39:57Z", bar("2026-11-19T05:00:00Z", 283), bar("2026-11-18T05:00:00Z", 286.01)) };
// W6-5 (#1579): each stock carries its own last trade's time and the session its previous close closed
const MARKS = [{ symbol: "ABBV", qty: 5, price: 282.365, prev_close: 286.01, as_of: "2026-11-19T17:39:57.000Z", prev_session: "2026-11-18" },
  { symbol: "XOM", qty: 20, price: 158.68, prev_close: 160.58, as_of: "2026-11-19T17:39:58.000Z", prev_session: "2026-11-18" }];
const SPY = { price: 662.1, as_of: "2026-11-19T17:39:59.500Z", prev_close: 659.3, prev_session: "2026-11-18" };

type Call = { url: string; method: string; body: string | null; headers: Record<string, string>; signal: AbortSignal | null };
type Rpc = { status: number; code: string };
type Stub = { snaps?: unknown; status?: number; hang?: boolean; throws?: Error; owner?: Rpc;
  /** kb_me's answer (default: the owner); `noMe`: kb_me is missing (a database before 0045, PostgREST 404) */ me?: unknown; noMe?: boolean;
  runs?: unknown; runsErr?: Rpc; book?: unknown; bookErr?: Rpc; dbHang?: boolean };
function stub(o: Stub = {}) {
  const calls: Call[] = [];
  const f = (async (input: RequestInfo | URL, init?: RequestInit) => {
    const url = String(input), method = (init?.method ?? "GET").toUpperCase();
    calls.push({ url, method, body: init?.body ? String(init.body) : null, headers: (init?.headers ?? {}) as Record<string, string>, signal: init?.signal ?? null });
    const res = (v: unknown, status = 200) => new Response(JSON.stringify(v), { status, headers: { "content-type": "application/json" } });
    if (url.includes("/rest/v1/rpc/")) {
      if (o.owner) return res({ code: o.owner.code, message: "not authorised" }, o.owner.status);
      if (url.endsWith("/kb_me")) return o.noMe ? res({ code: "PGRST202", message: "Could not find the function public.kb_me" }, 404)
        : res(o.me !== undefined ? o.me : { owner: true, member: false, helper: false, name: null, can_invite: true });
      if (o.dbHang) return new Promise<Response>(() => {});
      if (url.endsWith("/kb_runs")) return o.runsErr ? res({ code: o.runsErr.code, message: "no" }, o.runsErr.status) : res(o.runs !== undefined ? o.runs : RUNS);
      if (url.endsWith("/kb_book")) return o.bookErr ? res({ code: o.bookErr.code, message: "no" }, o.bookErr.status) : res(o.book !== undefined ? o.book : BOOK);
    }
    if (url.includes("alpaca.markets")) {
      if (o.hang) return new Promise<Response>(() => {});
      if (o.throws) throw o.throws;
      return res(o.snaps !== undefined ? o.snaps : SNAPS, o.status ?? 200);
    }
    return res({ message: "not found" }, 404);
  }) as typeof fetch;
  return { f, calls, set: (next: Stub) => { for (const k of Object.keys(o)) delete (o as Record<string, unknown>)[k]; Object.assign(o, next); } };
}
const req = (init: { method?: string; auth?: string | null } = {}) => new Request("https://kaibo.example/api/marks", { method: init.method ?? "GET",
  headers: init.auth === null ? {} : { Authorization: init.auth ?? "Bearer eyJhbGciOi.user.jwt" } });

const anyAlpaca = (calls: Call[]) => calls.filter((c) => c.url.includes("alpaca.markets"));
const rpcs = (calls: Call[]) => calls.filter((c) => c.url.includes("/rest/v1/rpc/")).map((c) => c.url.split("/rpc/")[1]);
const symbolsOf = (c: Call) => new URL(c.url).searchParams.get("symbols")!.split(",");
/** Read-only and data-only: nothing but GET of the data host's snapshots on IEX with the data pair; never an order,
 *  never the trading account's host, never the trading pair. */
function readOnly(calls: Call[]) {
  for (const c of anyAlpaca(calls)) {
    expect(c.method).toBe("GET");
    expect(c.url.startsWith(`${SNAPSHOTS_URL}?symbols=`)).toBe(true);
    expect(new URL(c.url).searchParams.get("feed")).toBe("iex");
    expect(c.body).toBeNull();
    expect(JSON.stringify(c.headers)).not.toMatch(new RegExp(`${TRADING_ID}|${TRADING_SECRET}`));
  }
}
const all: Call[] = [];
afterEach(() => { readOnly(all); all.length = 0; vi.useRealTimers(); vi.restoreAllMocks(); });

/** One instance of the function: its own cache, its own clock, one stubbed network. */
function instance(o: Stub = {}, env: Record<string, string | undefined> = ENV) {
  const s = stub(o), cache = newCache();
  let t = T0;
  const get = async (r = req(), e = env) => {
    const before = s.calls.length;
    const resp = await handle(r, e, s.f, () => t, cache);
    all.push(...s.calls.slice(before));
    const text = await resp.text();
    return { resp, text, body: JSON.parse(text) };
  };
  return { get, calls: s.calls, set: s.set, at: (ms: number) => { t = T0 + ms; }, raw: (r = req()) => handle(r, env, s.f, () => t, cache) };
}

describe("GET /api/marks: who may ask", () => {
  it("takes GET only, and a signed-in caller only: nothing is called for anyone else", async () => {
    for (const method of ["POST", "PUT", "PATCH", "DELETE"]) {
      const i = instance();
      expect((await i.get(req({ method }))).resp.status).toBe(405);
      expect(i.calls).toHaveLength(0);
    }
    for (const auth of [null, "", "Basic abc", "Bearer ", "Bearer a b"]) {
      const i = instance();
      const r = await i.get(req({ auth }));
      expect(r.resp.status).toBe(401);
      expect(r.body).toEqual({ error: "sign in first" });
      expect(i.calls).toHaveLength(0);
    }
  });

  it("asks the owner-only RPC first, then the book, then one snapshots read; all RPCs with the caller's own JWT", async () => {
    const i = instance();
    const r = await i.get();
    expect(r.resp.status).toBe(200);
    expect(i.calls.map((c) => c.url)).toEqual(["https://db.example.co/rest/v1/rpc/kb_me", "https://db.example.co/rest/v1/rpc/kb_runs",
      "https://db.example.co/rest/v1/rpc/kb_book", snapshotsUrl(["SPY", "ABBV", "XOM"])]);
    for (const c of i.calls.slice(0, 3)) {
      expect(c.headers.Authorization).toBe("Bearer eyJhbGciOi.user.jwt");
      expect(c.headers.apikey).toBe("sb_publishable_test"); // no service-role key exists
      expect(c.method).toBe("POST");
      expect(c.signal).toBeInstanceOf(AbortSignal);
    }
    expect(i.calls[0].body).toBe("{}"); // kb_me takes nothing and only reads (#723)
    expect(JSON.parse(i.calls[2].body!)).toEqual({ p_run: 7, p_session: null }); // the newest running paper run
    // the check (4 s at most) and the window's reads (4 s at most, together) fit the function's limit
    expect(2 * TIMEOUT_MS).toBeLessThan((VERCEL as { functions: Record<string, { maxDuration: number }> }).functions["api/marks.ts"].maxDuration * 1000);
  });

  it("someone who is not the owner gets 403 and nothing else is read", async () => {
    const i = instance({ owner: { status: 403, code: "42501" } });
    const r = await i.get();
    expect(r.resp.status).toBe(403);
    expect(r.body).toEqual({ error: "not authorised" });
    expect(rpcs(i.calls)).toEqual(["kb_me"]);
    expect(anyAlpaca(i.calls)).toHaveLength(0);
  });

  it("#723: kb_me answers but not as the owner (a member, a helper, a stranger, a body of another shape): 403, nothing read", async () => {
    for (const me of [{ owner: false, member: true, helper: false, name: "Mia", can_invite: false }, { owner: false, helper: true },
      { owner: "true" }, { owner: 1 }, {}, null, [], [{ owner: true }], "owner"]) {
      const i = instance({ me });
      const r = await i.get();
      expect(r.resp.status, JSON.stringify(me)).toBe(403);
      expect(r.body).toEqual({ error: "not authorised" });
      expect(rpcs(i.calls)).toEqual(["kb_me"]);
      expect(anyAlpaca(i.calls)).toHaveLength(0);
    }
  });

  it("#723: kb_me missing (a database before 0045): the old check, kb_runs, decides", async () => {
    const ok = instance({ noMe: true });
    expect((await ok.get()).resp.status).toBe(200);
    expect(rpcs(ok.calls)).toEqual(["kb_me", "kb_runs", "kb_runs", "kb_book"]);
    const no = instance({ noMe: true, runsErr: { status: 403, code: "42501" } });
    expect((await no.get()).resp.status).toBe(403);
    expect(rpcs(no.calls)).toEqual(["kb_me", "kb_runs"]);
    expect(anyAlpaca(no.calls)).toHaveLength(0);
  });

  it("an expired or made-up session gets 401; a database that cannot be read gets 502; neither reaches Alpaca", async () => {
    const expired = instance({ owner: { status: 401, code: "PGRST301" } });
    expect((await expired.get()).resp.status).toBe(401);
    expect(anyAlpaca(expired.calls)).toHaveLength(0);
    const err = vi.spyOn(console, "error").mockImplementation(() => {});
    const down = instance({ owner: { status: 500, code: "XX000" } });
    const r = await down.get();
    expect(r.resp.status).toBe(502);
    expect(r.body).toEqual({ error: "the database could not be read" });
    expect(anyAlpaca(down.calls)).toHaveLength(0);
    expect(err).toHaveBeenCalled();
  });

  it("the owner check is made on every request: a cached answer is never served to anyone else", async () => {
    const i = instance();
    expect((await i.get()).body.available).toBe(true);
    i.at(1_000);
    i.set({ owner: { status: 403, code: "42501" } });
    const r = await i.get(req({ auth: "Bearer someone.else.jwt" }));
    expect(r.resp.status).toBe(403);
    expect(r.text).not.toContain("XOM");
    expect(rpcs(i.calls)).toEqual(["kb_me", "kb_runs", "kb_book", "kb_me"]);
    expect(i.calls[4].headers.Authorization).toBe("Bearer someone.else.jwt");
    expect(anyAlpaca(i.calls)).toHaveLength(1);
  });
});

describe("GET /api/marks: the answer", () => {
  it("is {available, as_of, positions:[{symbol, qty, price, prev_close, as_of, prev_session}], spy} with numbers, and nothing else", async () => {
    const i = instance();
    const r = await i.get();
    expect(r.body).toEqual({ available: true, as_of: "2026-11-19T17:40:00.000Z", positions: MARKS, spy: SPY });
    expect(Object.keys(r.body)).toEqual(["available", "as_of", "positions", "spy"]);
    expect(Object.keys(r.body.spy)).toEqual(["price", "as_of", "prev_close", "prev_session"]);
    expect(r.text).not.toMatch(/latestQuote|minuteBar|"ap"|"bp"/);
    for (const p of r.body.positions) expect(Object.keys(p)).toEqual(["symbol", "qty", "price", "prev_close", "as_of", "prev_session"]);
    // nothing else of the book: no cost, no rule, no run
    expect(r.text).not.toMatch(/avg_cost|rule|trend_momentum|run_id|opened_session/);
    expect(r.resp.headers.get("cache-control")).toBe("no-store"); // never kept by a CDN: it is the owner's alone
    expect(r.resp.headers.get("content-type")).toBe("application/json");
  });

  it("the held shares are the book's, summed per stock across rules: XOM 12 + 8 = 20", async () => {
    const r = await instance().get();
    expect(r.body.positions.find((p: { symbol: string }) => p.symbol === "XOM").qty).toBe(20);
  });

  it("the run is the newest paper run that is running or paused; none: nothing held, and SPY still read", async () => {
    const paused = instance({ runs: [{ id: 7, kind: "paper", status: "running" }, { id: 11, kind: "paper", status: "paused" }, { id: 12, kind: "paper", status: "scheduled" }] });
    await paused.get();
    expect(JSON.parse(paused.calls[2].body!)).toEqual({ p_run: 11, p_session: null });
    for (const runs of [[], [{ id: 3, kind: "paper", status: "ended" }], [{ id: 9, kind: "backtest", status: "running" }]]) {
      const i = instance({ runs });
      const r = await i.get();
      expect(r.body, JSON.stringify(runs)).toEqual({ available: true, as_of: "2026-11-19T17:40:00.000Z", positions: [], spy: SPY });
      expect(rpcs(i.calls)).toEqual(["kb_me", "kb_runs"]);
      expect(symbolsOf(anyAlpaca(i.calls)[0])).toEqual(["SPY"]);
    }
  });

  it("sends Alpaca one GET with the data pair, a timeout signal and no body; never the trading pair", async () => {
    const i = instance();
    await i.get();
    const [c] = anyAlpaca(i.calls);
    expect(c.url).toBe(`${DATA_URL}/v2/stocks/snapshots?symbols=SPY,ABBV,XOM&feed=iex`);
    expect(c.method).toBe("GET");
    expect(c.headers["APCA-API-KEY-ID"]).toBe(KEYID);
    expect(c.headers["APCA-API-SECRET-KEY"]).toBe(SECRET);
    expect(c.signal).toBeInstanceOf(AbortSignal);
    expect(c.body).toBeNull();
  });

  it("a book that holds nothing is an answer: available, with no positions", async () => {
    const r = await instance({ book: { ...BOOK, positions: [] } }).get();
    expect(r.body).toEqual({ available: true, as_of: "2026-11-19T17:40:00.000Z", positions: [], spy: SPY });
  });

  it("a previous close the snapshot does not give is null; a short position keeps its sign (the page refuses it); a sum of 0 is not held", async () => {
    const book = { positions: [pos("a", "NBIS", 3), pos("a", "TSLA", -2), pos("a", "KO", 4), pos("b", "KO", -4)] };
    const snaps = { SPY: snap(), NBIS: { ...snap(101.5), dailyBar: null, prevDailyBar: null }, TSLA: snap(400, "2026-11-19T17:39:00Z", bar("2026-11-19T05:00:00Z", 401), bar("2026-11-18T05:00:00Z", 410)) };
    const i = instance({ book, snaps });
    const r = await i.get();
    expect(r.body.positions).toEqual([{ symbol: "NBIS", qty: 3, price: 101.5, prev_close: null, as_of: "2026-11-19T17:39:59.500Z", prev_session: null },
      { symbol: "TSLA", qty: -2, price: 400, prev_close: 410, as_of: "2026-11-19T17:39:00.000Z", prev_session: "2026-11-18" }]);
    expect(symbolsOf(anyAlpaca(i.calls)[0])).toEqual(["SPY", "NBIS", "TSLA"]);
  });

  it("a held stock the snapshots do not answer, or a book row it cannot read, makes the whole answer unavailable: never a list with a holding missing", async () => {
    const warn = vi.spyOn(console, "warn").mockImplementation(() => {});
    const badSnaps: unknown[] = [
      { message: "forbidden" }, null, "[]", { SPY: snap(), XOM: SNAPS.XOM },
      { ...SNAPS, ABBV: { ...SNAPS.ABBV, latestTrade: { t: "2026-11-19T17:39:57Z", p: 0 } } },
      { ...SNAPS, XOM: null },
    ];
    for (const snaps of badSnaps) expect((await instance({ snaps }).get()).body, JSON.stringify(snaps).slice(0, 60)).toEqual(NONE);
    const badBooks: unknown[] = [
      null, [], { positions: null }, { positions: [pos("a", "XOM", Number.NaN)] }, { positions: [{ rule: "a", qty: 5 }] },
      { positions: [pos("a", "x".repeat(40), 5)] }, { positions: [pos("a", "AB@2026-11-05", 5)] },
      { positions: Array.from({ length: MAX_HELD + 1 }, (_, k) => pos("a", `S${k}`, 1)) },
    ];
    for (const book of badBooks) expect((await instance({ book }).get()).body, JSON.stringify(book).slice(0, 60)).toEqual(NONE);
    for (const runs of [null, { id: 7 }, "x"]) expect((await instance({ runs }).get()).body).toEqual(NONE);
    expect((await instance({ bookErr: { status: 500, code: "XX000" } }).get()).body).toEqual(NONE);
    expect(warn).toHaveBeenCalled();
  });
});

describe("GET /api/marks: the request budget", () => {
  it("one upstream window per 10 seconds per instance: every request inside the window gets the cached answer", async () => {
    expect(MIN_GAP_MS).toBe(10_000);
    const i = instance();
    const first = await i.get();
    for (const ms of [1, 500, 4_000, 9_999]) {
      i.at(ms);
      expect((await i.get()).body).toEqual(first.body); // the same prices and the same as_of: the page can tell their age
    }
    expect(anyAlpaca(i.calls)).toHaveLength(1);
    i.at(10_000);
    i.set({ snaps: { ...SNAPS, XOM: snap(159.1, "2026-11-19T17:40:09Z", bar("2026-11-19T05:00:00Z", 159), bar("2026-11-18T05:00:00Z", 160.58)) } });
    const next = await i.get();
    expect(next.body).toEqual({ available: true, as_of: "2026-11-19T17:40:10.000Z", positions: [MARKS[0], { symbol: "XOM", qty: 20, price: 159.1, prev_close: 160.58, as_of: "2026-11-19T17:40:09.000Z", prev_session: "2026-11-18" }], spy: SPY });
    expect(anyAlpaca(i.calls)).toHaveLength(2); // SPY in the same call: one Alpaca call per 10 s, no more
    expect(rpcs(i.calls).filter((n) => n === "kb_me")).toHaveLength(6); // the owner check is not cached
    expect(rpcs(i.calls).filter((n) => n === "kb_book")).toHaveLength(2); // the book is read once per window
  });

  it("requests that arrive together share one window", async () => {
    const i = instance();
    const answers = await Promise.all(Array.from({ length: 20 }, () => i.raw().then((r) => r.json())));
    all.push(...i.calls);
    expect(anyAlpaca(i.calls)).toHaveLength(1);
    expect(rpcs(i.calls).filter((n) => n === "kb_book")).toHaveLength(1);
    for (const a of answers) expect(a).toEqual({ available: true, as_of: "2026-11-19T17:40:00.000Z", positions: MARKS, spy: SPY });
  });

  it("a failed read is not tried again: unavailable until the window is over, then one new call", async () => {
    const warn = vi.spyOn(console, "warn").mockImplementation(() => {});
    for (const o of [{ status: 500 }, { status: 429 }, { status: 401 }, { throws: new TypeError("fetch failed") }] as Stub[]) {
      const i = instance(o);
      expect((await i.get()).body).toEqual(NONE);
      expect(anyAlpaca(i.calls)).toHaveLength(1);
      i.at(3_000);
      expect((await i.get()).body).toEqual(NONE);
      expect(anyAlpaca(i.calls)).toHaveLength(1);
      i.at(10_000);
      i.set({});
      expect((await i.get()).body.available).toBe(true);
      expect(anyAlpaca(i.calls)).toHaveLength(2);
    }
    expect(warn).toHaveBeenCalled();
  });

  it("after a good answer, a failed refresh serves that answer with its own as_of for 30 seconds, then nothing", async () => {
    vi.spyOn(console, "warn").mockImplementation(() => {});
    expect(KEEP_MS).toBe(30_000);
    const i = instance();
    const good = (await i.get()).body;
    i.set({ status: 503 });
    for (const ms of [10_000, 20_000, 30_000]) {
      i.at(ms);
      expect((await i.get()).body, String(ms)).toEqual(good); // as_of stays 17:40:00: the page sees it grow old
    }
    i.at(30_001);
    expect((await i.get()).body).toEqual(NONE);
    i.at(40_000);
    expect((await i.get()).body).toEqual(NONE);
    expect(anyAlpaca(i.calls)).toHaveLength(5); // 0, 10, 20, 30 and 40 s: never two inside one window
  });

  it("two minutes of requests every second cost 12 calls, with Alpaca up or down", async () => {
    vi.spyOn(console, "warn").mockImplementation(() => {});
    for (const o of [{}, { status: 500 }, { throws: new Error("boom") }] as Stub[]) {
      const i = instance(o);
      for (let s = 0; s < 120; s++) { i.at(s * 1000); await i.get(); }
      expect(anyAlpaca(i.calls)).toHaveLength(12);
      expect(anyAlpaca(i.calls).length).toBeLessThanOrEqual(120_000 / MIN_GAP_MS);
    }
  });

  it("a hard timeout: an Alpaca that never answers is given up after 4 seconds, once", async () => {
    vi.spyOn(console, "warn").mockImplementation(() => {});
    vi.useFakeTimers({ now: T0 });
    expect(TIMEOUT_MS).toBeLessThanOrEqual(5_000);
    const s = stub({ hang: true }), cache = newCache();
    let done: unknown = null;
    void handle(req(), ENV, s.f, Date.now, cache).then((r) => r.json()).then((b) => { done = b; });
    await vi.advanceTimersByTimeAsync(TIMEOUT_MS - 1);
    expect(done).toBeNull();
    await vi.advanceTimersByTimeAsync(1);
    expect(done).toEqual(NONE);
    expect(anyAlpaca(s.calls)).toHaveLength(1);
    expect(anyAlpaca(s.calls)[0].signal!.aborted).toBe(true);
    // and no second try inside the window
    await vi.advanceTimersByTimeAsync(2_000);
    expect(await (await handle(req(), ENV, s.f, Date.now, cache)).json()).toEqual(NONE);
    expect(anyAlpaca(s.calls)).toHaveLength(1);
    all.push(...s.calls);
  });

  it("the book read and the snapshots read share that one deadline: a database that hangs costs 4 seconds, not more, and no Alpaca call", async () => {
    vi.spyOn(console, "warn").mockImplementation(() => {});
    vi.useFakeTimers({ now: T0 });
    const s = stub({ dbHang: true }), cache = newCache();
    let done: unknown = null;
    void handle(req(), ENV, s.f, Date.now, cache).then((r) => r.json()).then((b) => { done = b; });
    await vi.advanceTimersByTimeAsync(TIMEOUT_MS);
    expect(done).toEqual(NONE);
    expect(rpcs(s.calls)).toEqual(["kb_me", "kb_runs"]);
    expect(s.calls[1].signal!.aborted).toBe(true);
    expect(anyAlpaca(s.calls)).toHaveLength(0);
    all.push(...s.calls);
  });
});

describe("GET /api/marks: where it cannot answer", () => {
  it("without the data pair (preview deployments, or before the owner sets it): {available:false}, cleanly, and no Alpaca call", async () => {
    for (const env of [{ ...ENV, ALPACA_DATA_KEY: undefined, ALPACA_DATA_SECRET: undefined }, { ...ENV, ALPACA_DATA_SECRET: "" }, { ...ENV, ALPACA_DATA_KEY: undefined }]) {
      const i = instance({}, env);
      const r = await i.get();
      expect(r.resp.status).toBe(200);
      expect(r.body).toEqual(NONE); // the trading pair is there in these envs, and is not used in its place
      expect(rpcs(i.calls)).toEqual(["kb_me"]); // still owner only: a stranger learns nothing about the deployment
      expect(anyAlpaca(i.calls)).toHaveLength(0);
    }
    const stranger = instance({ owner: { status: 403, code: "42501" } }, { ...ENV, ALPACA_DATA_KEY: undefined });
    expect((await stranger.get()).resp.status).toBe(403);
  });

  it("without the database's address: {available:false} and nothing is called", async () => {
    const i = instance({}, { ALPACA_DATA_KEY: KEYID, ALPACA_DATA_SECRET: SECRET });
    expect((await i.get()).body).toEqual(NONE);
    expect(i.calls).toHaveLength(0);
  });

  it("the address is the constant whatever ALPACA_BASE_URL says: the trading host is never asked", async () => {
    for (const base of ["https://api.alpaca.markets", "https://paper-api.alpaca.markets", "https://evil.example", undefined]) {
      const i = instance({}, { ...ENV, ALPACA_BASE_URL: base });
      expect((await i.get()).body.available).toBe(true);
      expect(anyAlpaca(i.calls).map((c) => new URL(c.url).origin)).toEqual([DATA_URL]);
    }
  });

  it("keys never appear in a response or a log line", async () => {
    const spies = (["log", "info", "warn", "error"] as const).map((k) => vi.spyOn(console, k).mockImplementation(() => {}));
    const outs = [await instance().get(), await instance({ status: 500 }).get(), await instance({ status: 401 }).get(),
      await instance({ throws: new Error(`request to ${SNAPSHOTS_URL} with ${SECRET} failed`) }).get(),
      await instance({ snaps: { message: SECRET } }).get(), await instance({ owner: { status: 500, code: "XX000" } }).get()];
    for (const o of outs) for (const k of [SECRET, KEYID, TRADING_SECRET, TRADING_ID]) expect(o.text).not.toContain(k);
    const logged = JSON.stringify(spies.map((s) => s.mock.calls));
    for (const k of [SECRET, KEYID, TRADING_SECRET, TRADING_ID]) expect(logged).not.toContain(k);
  });
});

describe("GET /api/marks: SPY now (stakeholder, 24 Nov 2026)", () => {
  it("its last trade, with the close of the session before that trade's: the day's bar once the day has traded", () => {
    expect(spyOf(snap())).toEqual(SPY);
  });
  it("before the day's first trade the day's bar is still the last session's: that one is the previous close", () => {
    // Monday 09:30:01 ET, the last IEX trade is Friday's: dailyBar = Friday, prevDailyBar = Thursday
    const s = spyOf(snap(655, "2026-11-20T20:59:59Z", bar("2026-11-20T05:00:00Z", 655.5), bar("2026-11-19T05:00:00Z", 661)));
    expect(s).toEqual({ price: 655, as_of: "2026-11-20T20:59:59.000Z", prev_close: 661, prev_session: "2026-11-19" });
    // the bars in either order, a holiday between them: the newest session before the trade's
    const h = spyOf(snap(600, "2026-11-27T15:00:00Z", bar("2026-11-25T05:00:00Z", 590), bar("2026-11-27T05:00:00Z", 599)));
    expect(h).toMatchObject({ prev_close: 590, prev_session: "2026-11-25" });
  });
  it("no bar before the trade's session (or unreadable bars): prev_close and prev_session are null", () => {
    for (const [d, p] of [[bar("2026-11-19T05:00:00Z", 661), null], [null, null], [{ t: "x", c: 1 }, { t: "2026-11-18T05:00:00Z", c: "n/a" }],
      [bar("2026-11-19T05:00:00Z", 661), bar("2026-11-18T05:00:00Z", 0)]] as unknown[][]) {
      const body = { ...snap(), dailyBar: d, prevDailyBar: p };
      expect(spyOf(body)).toMatchObject({ price: 662.1, prev_close: null, prev_session: null });
    }
  });
  it("a snapshot without a usable last trade cannot be read", () => {
    for (const body of [null, {}, { message: "forbidden" }, { ...snap(), latestTrade: null }, { ...snap(), latestTrade: { t: "2026-11-19T17:39:59Z", p: 0 } },
      { ...snap(), latestTrade: { t: "soon", p: 662 } }, { ...snap(), latestTrade: { t: "2026-11-19T17:39:59Z", p: "x" } }])
      expect(() => spyOf(body)).toThrow();
  });

  it("a SPY the snapshots do not answer never touches the positions: spy is null", async () => {
    const warn = vi.spyOn(console, "warn").mockImplementation(() => {});
    for (const snaps of [{ ...SNAPS, SPY: undefined }, { ...SNAPS, SPY: { message: "x" } }, { ...SNAPS, SPY: { ...snap(), latestTrade: null } }]) {
      const r = await instance({ snaps }).get();
      expect(r.body).toEqual({ available: true, as_of: "2026-11-19T17:40:00.000Z", positions: MARKS, spy: null });
    }
    expect(JSON.stringify(warn.mock.calls)).toContain("SPY read failed");
  });

  it("after a good SPY, a failed one keeps the last with its own as_of (the page judges its age); never retried inside a window", async () => {
    vi.spyOn(console, "warn").mockImplementation(() => {});
    const i = instance();
    expect((await i.get()).body.spy).toEqual(SPY);
    i.at(10_000);
    i.set({ snaps: { ...SNAPS, SPY: null } });
    const r = await i.get();
    expect(r.body.as_of).toBe("2026-11-19T17:40:10.000Z");
    expect(r.body.spy).toEqual(SPY); // as_of 17:39:59.5: 10.5 s old now, and the page will drop it at 30 s
    i.at(15_000);
    await i.get();
    expect(anyAlpaca(i.calls)).toHaveLength(2);
  });

  it("a book read that fails is unavailable, whatever SPY says: SPY alone is never an answer (it is kept for the next one)", async () => {
    vi.spyOn(console, "warn").mockImplementation(() => {});
    const i = instance({ bookErr: { status: 500, code: "XX000" } });
    expect((await i.get()).body).toEqual(NONE);
    expect(symbolsOf(anyAlpaca(i.calls)[0])).toEqual(["SPY"]);
  });
});

describe("api/marks.ts cannot place, change or cancel an order, and holds no trading pair (#835)", () => {
  const code = SOURCE.replace(/\/\*[\s\S]*?\*\//g, "").replace(/^\s*\/\/.*$/gm, "").replace(/\s\/\/ .*$/gm, "");
  it("the source names one Alpaca address: the data host's snapshots", () => {
    expect(code).toContain(`const DATA_URL = "https://data.alpaca.markets"`);
    expect(code).toContain("const SNAPSHOTS_URL = `${DATA_URL}/v2/stocks/snapshots`");
    expect(code.match(/alpaca\.markets/g)).toHaveLength(1);
    // Alpaca's one path, and the database's RPC path
    expect(code.match(/\/v\d[\w/]*/g)).toEqual(["/v2/stocks/snapshots", "/v1/rpc/"]);
    expect(code).toContain("const url = snapshotsUrl(symbols);");
  });
  it("no order endpoint string exists in the file, nor the account's, nor the positions', nor another host's", () => {
    expect(code).not.toMatch(/orders?\b/i);
    expect(code).not.toMatch(/\/v2\/(orders|account|watchlists|assets|positions)/);
    expect(code).not.toMatch(/(paper-)?api\.alpaca\.markets/);
  });
  it("the trading pair's names are not read: only the data pair", () => {
    expect(code).not.toMatch(/ALPACA_API_KEY|ALPACA_SECRET|ALPACA_API_SECRET|ALPACA_BASE_URL/);
    expect(code).toContain("env.ALPACA_DATA_KEY");
    expect(code).toContain("env.ALPACA_DATA_SECRET");
  });
  it("Alpaca is sent GET and nothing else; the one POST is the database's RPC", () => {
    expect(code).not.toMatch(/DELETE|PATCH|PUT/);
    expect(code.match(/method: "[A-Z]+"/g)).toEqual(['method: "GET"', 'method: "POST"']);
    expect(code).toMatch(/f\(url, \{ method: "GET"/);
    expect(code).toMatch(/\/rest\/v1\/rpc\/\$\{fn\}`, \{ method: "POST"/);
    expect(code.match(/\bf\(/g)).toHaveLength(2); // two places call the network: those two
  });
  it("never retries in a loop: the only loops walk the answers", () => {
    expect(code).not.toMatch(/\bwhile\s*\(|\bfor\s*\(\s*;;|retry|attempt/i);
  });
});

describe("vercel.json", () => {
  const cfg = VERCEL as { rewrites: { source: string }[]; functions: Record<string, { maxDuration: number }> };
  it("lists the function, with a short limit, and the SPA rewrite does not catch it", () => {
    expect(cfg.functions["api/marks.ts"].maxDuration).toBeLessThanOrEqual(10);
    expect(new RegExp(`^${cfg.rewrites[0].source}$`).test("/api/marks")).toBe(false);
  });
});

// X7-7 (#1681): inside the 10 s window an answer goes back only to the account it was read for (as api/extended.ts).
describe("one cache per caller", () => {
  it("by the session's user id; an unreadable token has its own; at most MAX_CALLERS kept", () => {
    const tok = (sub: string) => `Bearer h.${btoa(JSON.stringify({ sub })).replace(/=+$/, "")}.s`;
    const m = new Map();
    const a = cacheFor(tok("u1"), m), b = cacheFor(tok("u2"), m);
    expect(a).not.toBe(b);
    expect(cacheFor(tok("u1"), m)).toBe(a);
    expect(cacheFor("Bearer abc.def.ghi", m)).not.toBe(a);
    for (let i = 0; i < MAX_CALLERS + 3; i++) cacheFor(tok(`x${i}`), m);
    expect(m.size).toBe(MAX_CALLERS);
  });
  it("the route uses the caller's cache when none is given", () => {
    expect(SOURCE).toContain("cache ?? cacheFor(auth)");
    expect(SOURCE).not.toMatch(/const CACHE = newCache\(\)/);
  });
});

describe("W6-5 (#1579): each held stock's own trade time", () => {
  it("a stock that last traded yesterday says so: its as_of is yesterday's trade and its previous close the day before", async () => {
    const snaps = { ...SNAPS, ABBV: snap(282.365, "2026-11-18T20:59:00Z", bar("2026-11-18T05:00:00Z", 283), bar("2026-11-17T05:00:00Z", 280)) };
    const r = await instance({ snaps }).get();
    expect(r.body.positions[0]).toEqual({ symbol: "ABBV", qty: 5, price: 282.365, prev_close: 280, as_of: "2026-11-18T20:59:00.000Z", prev_session: "2026-11-17" });
    // the answer's own as_of stays the time of the read: the page tests each price by the price's own time
    expect(r.body.as_of).toBe("2026-11-19T17:40:00.000Z");
  });
});
