// P7-9 (#1640), X7-6 (#1681): /api/logo fetches one fixed upstream image per request, server-side, and passes on only a
// small raster image; nothing else is ever fetched or served.
import { describe, expect, it, vi } from "vitest";
import { CACHE_FOUND, CACHE_MISS, MAX_BYTES, handle, newLimits, upstreamFor } from "../api/logo";
import VERCEL from "../vercel.json";

const req = (q: string, init: RequestInit = {}) => new Request(`https://kaibo.example/api/logo${q}`, init);
const img = (bytes = 10, type = "image/png", status = 200) => new Response(new Uint8Array(bytes), { status, headers: { "content-type": type } });

describe("upstreamFor: one fixed source per request", () => {
  it("builds the three sources from validated values only", () => {
    const u = (q: string) => upstreamFor(new URLSearchParams(q));
    expect(u("t=apple.com")).toBe("https://cdn.tickerlogos.com/apple.com");
    expect(u("f=AAPL")).toBe("https://static2.finnhub.io/file/publicdatany/finnhubimage/stock_logo/AAPL.png");
    expect(u("f=942959080056&h=9")).toBe("https://static9.finnhub.io/file/publicdatany/finnhubimage/stock_logo/942959080056.png");
    expect(u("m=BRK.B")).toBe("https://financialmodelingprep.com/image-stock/BRK.B.png");
    for (const q of ["", "t=", "t=localhost", "t=1.2.3.4", "t=evil.com/x", "t=a.com&m=AAPL", "t=a.com&t=b.com", "f=../x", "f=AAPL&h=3",
      "h=9", "m=aapl", "m=TOOLONG", "url=https://evil.com", "t=a.com&x=1", "t=EVIL.COM"]) expect(u(q), q).toBeNull();
  });
});

describe("the route", () => {
  it("passes on a found raster image with a 30-day immutable cache and its own sandbox", async () => {
    const f = vi.fn(async () => img(64));
    const r = await handle(req("?t=apple.com"), f, newLimits());
    expect(f).toHaveBeenCalledWith("https://cdn.tickerlogos.com/apple.com", expect.anything());
    expect(r.status).toBe(200);
    expect(r.headers.get("content-type")).toBe("image/png");
    expect(r.headers.get("cache-control")).toBe(CACHE_FOUND);
    expect(r.headers.get("content-security-policy")).toBe("default-src 'none'; sandbox");
    expect(r.headers.get("x-content-type-options")).toBe("nosniff");
    expect((await r.arrayBuffer()).byteLength).toBe(64);
  });
  it("a bad request fetches nothing", async () => {
    const f = vi.fn(async () => img());
    for (const q of ["", "?t=evil", "?url=https://x.com/a.png"]) expect((await handle(req(q), f, newLimits())).status).toBe(400);
    expect((await handle(req("?t=a.com", { method: "POST" }), f, newLimits())).status).toBe(405);
    expect(f).not.toHaveBeenCalled();
  });
  it("never passes on SVG, HTML or a big file; a missing logo is a 404 kept a day; an upstream error is not cached", async () => {
    for (const r of [img(10, "image/svg+xml"), img(10, "text/html"), img(MAX_BYTES + 1), img(0), img(10, "image/png", 404)]) {
      const a = await handle(req("?m=AAPL"), async () => r, newLimits());
      expect(a.status).toBe(404);
      expect(a.headers.get("cache-control")).toBe(CACHE_MISS);
      expect(a.body).toBeNull();
    }
    for (const f of [async () => img(10, "image/png", 503), async () => { throw new TypeError("network"); }]) {
      const a = await handle(req("?m=AAPL"), f as never, newLimits());
      expect(a.status).toBe(502);
      expect(a.headers.get("cache-control")).toBe("no-store");
    }
  });
  it("limits each caller", async () => {
    const lim = newLimits({ perIp: 2, upstream: 100 });
    const f = async () => img();
    const r = (n: number) => handle(req("?m=AAPL", { headers: { "x-real-ip": "1.1.1.1" } }), f, lim, n);
    expect((await r(0)).status).toBe(200);
    expect((await r(1)).status).toBe(200);
    expect((await r(2)).status).toBe(429);
  });
  it("is a function of its own in vercel.json", () => {
    expect((VERCEL as { functions: Record<string, { maxDuration: number }> }).functions["api/logo.ts"].maxDuration).toBe(10);
  });
});
