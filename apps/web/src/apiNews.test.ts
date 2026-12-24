// GET /api/news (api/news.ts) with fetch stubbed: no network, no keys. Owner only before anything else; the data pair only;
// one GET to one address, at most once in 5 minutes; big companies, no routine lines, at most two stories each.
import { describe, expect, it, vi } from "vitest";
import { KEEP_MS, MAIN, MAX_ITEMS, MIN_GAP_MS, NEWS_URL, handle, newCache, storiesOf } from "../api/news";
import SOURCE from "../api/news.ts?raw";
import VERCEL from "../vercel.json";
import { fetchHeadlines, parseMarketNews } from "./lib/headlines";

const rpc = vi.hoisted(() => vi.fn());
vi.mock("./lib/api", () => ({ supa: { rpc } }));

const NOW = Date.parse("2026-12-23T13:30:00Z");
const ENV = { VITE_SUPABASE_URL: "https://db.example.co", VITE_SUPABASE_PUBLISHABLE_KEY: "sb_publishable_test", ALPACA_DATA_KEY: "DATAKEY", ALPACA_DATA_SECRET: "DATASECRET" };
const TRADING = { ALPACA_API_KEY: "PKTRADINGKEY00", ALPACA_SECRET: "trading-secret-never-sent" };
const story = (o: Record<string, unknown> = {}) => ({ id: 1, symbols: ["TSLA"], headline: "Tesla Receives German Approval to Acquire Assets of EMAG", source: "fiscal.ai",
  url: "https://example.com/a", created_at: "2026-12-23T11:32:00Z", ...o });
function stub(o: { owner?: boolean; me?: number; news?: () => Response } = {}) {
  const calls: { url: string; method: string; headers: Record<string, string> }[] = [];
  const f = (async (input: RequestInfo | URL, init?: RequestInit) => {
    calls.push({ url: String(input), method: init?.method ?? "GET", headers: init?.headers as Record<string, string> });
    if (String(input).endsWith("/kb_me")) return new Response(JSON.stringify({ owner: o.owner ?? true }), { status: o.me ?? 200 });
    return o.news?.() ?? new Response(JSON.stringify({ news: [story()] }));
  }) as typeof fetch;
  return { f, alpaca: () => calls.filter((c) => c.url.includes("alpaca")), calls };
}
const req = (method = "GET", auth: string | null = "Bearer a.b.c") => new Request("https://kaibo.example/api/news", { method, headers: auth ? { authorization: auth } : {} });

describe("GET /api/news", () => {
  it("the owner gets the stories; one GET, with the data pair and never the trading pair", async () => {
    const s = stub(), r = await handle(req(), { ...ENV, ...TRADING }, s.f, () => NOW, newCache());
    expect(await r.json()).toEqual({ available: true, as_of: new Date(NOW).toISOString(), items: [{ id: 1, symbols: ["TSLA"], headline: "Tesla Receives German Approval to Acquire Assets of EMAG",
      from: "fiscal.ai", url: "https://example.com/a", created_at: "2026-12-23T11:32:00.000Z" }] });
    expect(s.alpaca()).toHaveLength(1);
    expect(s.alpaca()[0]).toMatchObject({ method: "GET", headers: { "APCA-API-KEY-ID": "DATAKEY" } });
    expect(s.alpaca()[0].url.startsWith(`${NEWS_URL}?symbols=AAPL,`)).toBe(true);
    expect(JSON.stringify(s.calls)).not.toMatch(/PKTRADING|trading-secret/);
    expect(SOURCE).not.toMatch(/env\.ALPACA_(API|SECRET)|paper-api|\/v2\/(orders|positions)/);
  });
  it("nobody else: no session 401, a member 403, the wrong method 405; Alpaca is never asked, not even from memory", async () => {
    const c = newCache();
    await handle(req(), ENV, stub().f, () => NOW, c);
    for (const [r, o, status] of [[req("GET", null), {}, 401], [req(), { owner: false }, 403], [req(), { me: 401 }, 401], [req(), { me: 500 }, 502], [req("POST"), {}, 405]] as const) {
      const s = stub(o), a = await handle(r, ENV, s.f, () => NOW, c);
      expect(a.status).toBe(status);
      expect(await a.text()).not.toContain("Tesla");
      expect(s.alpaca()).toEqual([]);
    }
  });
  it("without the data pair: not available, nothing asked", async () => {
    const s = stub();
    expect(await (await handle(req(), { ...ENV, ALPACA_DATA_KEY: undefined }, s.f, () => NOW, newCache())).json()).toMatchObject({ available: false, items: [] });
    expect(s.alpaca()).toEqual([]);
  });
  it("at most one read in 5 minutes, shared; a failure keeps the last good answer for an hour, then says so", async () => {
    const c = newCache(), s = stub();
    let t = NOW;
    await Promise.all([handle(req(), ENV, s.f, () => t, c), handle(req(), ENV, s.f, () => t, c)]);
    t += MIN_GAP_MS - 1;
    await handle(req(), ENV, s.f, () => t, c);
    expect(s.alpaca()).toHaveLength(1);
    const bad = stub({ news: () => new Response("{}", { status: 429 }) });
    t = NOW + MIN_GAP_MS;
    expect(await (await handle(req(), ENV, bad.f, () => t, c)).json()).toMatchObject({ available: true, as_of: new Date(NOW).toISOString() });
    await handle(req(), ENV, bad.f, () => t, c);
    expect(bad.alpaca()).toHaveLength(1);
    t = NOW + KEEP_MS + 1;
    expect(await (await handle(req(), ENV, bad.f, () => t, c)).json()).toMatchObject({ available: false });
  });
  it("is a function of its own with a time limit", () => {
    expect((VERCEL.functions as Record<string, { maxDuration: number }>)["api/news.ts"].maxDuration).toBe(10);
  });
});

describe("which stories", () => {
  it("main companies only, no routine lines, each headline once, two a company, newest first, at most 20", () => {
    const many = MAIN.map((s, i) => story({ id: 100 + i, symbols: [s], headline: `${s} does something`, created_at: "2026-12-22T10:00:00Z" }));
    const out = storiesOf({ news: [
      story({ id: 2, headline: "Older Tesla story", created_at: "2026-12-23T10:00:00Z" }), story(), story({ id: 3 }),
      story({ id: 4, headline: "Oldest Tesla story", created_at: "2026-12-23T09:00:00Z" }),
      story({ id: 5, symbols: ["WIHL"], headline: "Wihlborgs Divests Community Property" }),
      ...["JPMorgan Adjusts Tesla Price Target to $385", "Erste Group Upgrades Broadcom to Buy Rating", "JPMorgan Reports Increase in Voting Rights in Intertek"].map((headline, i) => story({ id: 6 + i, symbols: ["JPM"], headline })),
      story({ id: 9, symbols: ["NVDA"], headline: "A week old", created_at: "2026-12-16T10:00:00Z" }), null, story({ id: 10, created_at: "soon" }), ...many] }, NOW);
    expect(out.slice(0, 2).map((x) => x.headline)).toEqual(["Tesla Receives German Approval to Acquire Assets of EMAG", "Older Tesla story"]);
    expect(out).toHaveLength(MAX_ITEMS);
    expect(out.map((x) => x.id).filter((i) => i < 100)).toEqual([1, 2]);
    expect(() => storiesOf({ message: "no" }, NOW)).toThrow();
  });
});

describe("the page", () => {
  const market = { available: true, items: [{ id: 1, symbols: ["TSLA"], headline: "<b>Tesla</b>", from: "fiscal.ai", url: "javascript:alert(1)", created_at: "2026-12-23T11:32:00Z" }] };
  it("shows the main news with its real source; owner only, text and link checked again", () => {
    expect(parseMarketNews(market, "owner")).toEqual([expect.objectContaining({ headline: "<b>Tesla</b>", from: "fiscal.ai", url: null, licence: "owner_only", focus: false })]);
    expect(parseMarketNews(market, "other")).toEqual([]);
    expect(parseMarketNews({ available: false, items: [] }, "owner")).toEqual([]);
  });
  it("without it, the engine's headlines as before", async () => {
    rpc.mockResolvedValue({ data: { items: [{ id: 7, symbols: ["GILD"], headline: "Gilead", source: "alpaca_benzinga", licence: "owner_only", created_at: "2026-12-23T11:00:00Z" }] }, error: null });
    expect((await fetchHeadlines("owner", async () => market))!.items.map((h) => h.id)).toEqual([1]);
    expect(rpc).not.toHaveBeenCalled();
    for (const no of [async () => null, async () => ({ available: true, items: [] }), async () => { throw new Error("offline"); }])
      expect((await fetchHeadlines("owner", no))!.items.map((h) => h.id)).toEqual([7]);
    rpc.mockClear();
    const never = vi.fn(async () => market);
    await fetchHeadlines("other", never);
    expect(never).not.toHaveBeenCalled();
  });
});
