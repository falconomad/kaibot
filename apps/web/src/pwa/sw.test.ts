// M13 4.7 (#481): the service worker keeps the app shell and nothing else. The worker's text (as the build writes it)
// is run here against a stand-in for the browser's worker scope, so each rule can be seen: what is stored at install,
// what an old build's store becomes, and above all what is NEVER answered from or put into the store: the data API,
// sign-in, prices, /api/*, anything that is not a GET.
import { describe, expect, it } from "vitest";
import indexHtml from "../../index.html?raw";
import { afterEach, vi } from "vitest";
import { CACHE_PREFIX, LOGO_CACHE, LOGO_DAYS, LOGO_MAX, LOGO_PATH, SHELL_FONTS, SW_PATH, type Output, shellFiles, shellPlan, shellVersion, swSource } from "./sw";

const ORIGIN = "https://kaibo.example";
const OUTPUTS = ["index.html", "manifest.webmanifest", "assets/index-AbC12345.js", "assets/index-ZyX98765.css", "assets/Safety-Qq11Ww22.js",
  "assets/react-CozFcNv-.js", "assets/outfit-latin-400-normal-AAAA1111.woff2", "sw.js"];
const FILES = shellFiles(OUTPUTS);

type Res = { ok: boolean; type: string; status: number; body: string; headers: { get(k: string): string | null }; clone(): Res; text(): Promise<string> };
const res = (body: string, type = "text/javascript", status = 200, kind = "basic"): Res => {
  const r: Res = { ok: status < 400, type: kind, status, body, headers: { get: (k) => (k.toLowerCase() === "content-type" ? type : null) },
    clone: () => r, text: async () => body };
  return r;
};

/** A worker scope with a network the test controls. `net(url)` answers a request, or throws when offline. */
function boot(src: string, net: (url: string) => Res, stores = new Map<string, Map<string, Res>>()) {
  const handlers: Record<string, (e: unknown) => void> = {};
  const asked: string[] = [];
  const flags = { skipped: false, claimed: false };
  // this site's files by path; another host's (the logo bucket) by full URL, query included, as Cache Storage keys them
  const path = (k: unknown) => {
    const u = typeof k === "string" ? k : (k as { url: string }).url;
    if (u.startsWith("/")) return u;
    const x = new URL(u);
    return x.origin === ORIGIN ? x.pathname + x.search : u;
  };
  const fresh: string[] = [];
  const fetch = async (req: unknown) => {
    const u = typeof req === "string" ? req : (req as { url: string }).url;
    asked.push(u);
    if (typeof req !== "string" && (req as { cache?: string }).cache === "reload") fresh.push(u);
    return net(u);
  };
  const open = async (name: string) => {
    if (!stores.has(name)) stores.set(name, new Map());
    const m = stores.get(name)!;
    return {
      match: async (k: unknown) => m.get(path(k)),
      put: async (k: unknown, v: Res) => { m.delete(path(k)); m.set(path(k), v); },   // a put goes to the end, as in Cache Storage
      delete: async (k: unknown) => m.delete(path(k)),
      keys: async () => [...m.keys()].map((url) => ({ url: url.startsWith("/") ? ORIGIN + url : url })),
      addAll: async (reqs: unknown[]) => { for (const r of reqs) { const got = await fetch(r); if (!got.ok) throw new Error(`precache ${path(r)}`); m.set(path(r), got); } },
    };
  };
  const caches = { open, keys: async () => [...stores.keys()], delete: async (k: string) => stores.delete(k) };
  const self = { location: { origin: ORIGIN }, addEventListener: (t: string, f: (e: unknown) => void) => { handlers[t] = f; },
    skipWaiting: async () => { flags.skipped = true; }, clients: { claim: async () => { flags.claimed = true; } } };
  class Req { url: string; cache?: string; constructor(u: string, o?: { cache?: string }) { this.url = u; this.cache = o?.cache; } }
  const Resp = Object.assign(function (this: unknown, body: string) { return res(body, "text/plain"); }, { error: () => res("", "", 0, "error") });
  new Function("self", "caches", "fetch", "Request", "Response", "URL", src)(self, caches, fetch, Req, Resp, URL);
  const lifecycle = async (t: "install" | "activate") => { let p: Promise<unknown> = Promise.resolve(); handlers[t]({ waitUntil: (x: Promise<unknown>) => { p = x; } }); await p; };
  /** Null: the worker left the request alone (the browser goes to the network as if there were no worker). */
  const get = async (url: string, o: { method?: string; mode?: string } = {}) => {
    let p: Promise<Res> | null = null;
    handlers.fetch({ request: { url: url.startsWith("/") ? ORIGIN + url : url, method: o.method ?? "GET", mode: o.mode ?? "cors" }, respondWith: (x: Promise<Res>) => { p = x; } });
    return p === null ? null : await (p as Promise<Res>);
  };
  const message = async (data: unknown) => { let p: Promise<unknown> = Promise.resolve(); handlers.message({ data, waitUntil: (x: Promise<unknown>) => { p = x; } }); await p; };
  return { lifecycle, get, message, asked, stores, flags, fresh };
}

const online = (url: string) => (new URL(url, ORIGIN).pathname === "/" ? res("<html>shell</html>", "text/html") : res(`code of ${new URL(url, ORIGIN).pathname}`));
const offline = () => { throw new TypeError("Failed to fetch"); };
const NAME = CACHE_PREFIX + shellVersion(FILES);

describe("the app shell's file list", () => {
  it("is the page, every script and stylesheet the build made, and the fonts index.html preloads; nothing else", () => {
    expect(FILES).toEqual(["/", "/assets/Safety-Qq11Ww22.js", "/assets/index-AbC12345.js", "/assets/index-ZyX98765.css", "/assets/react-CozFcNv-.js", ...SHELL_FONTS]);
    const preloaded = [...indexHtml.matchAll(/<link rel="preload" href="([^"]+)" as="font"/g)].map((m) => m[1]);
    expect(SHELL_FONTS).toEqual(preloaded);
    expect(FILES.some((f) => /api|manifest|sw\.js|supabase/.test(f))).toBe(false);
    expect(SW_PATH).toBe("sw.js"); // at the site's root, so it may serve the whole site
  });

  it("a new build has a new store name; the same build the same one", () => {
    expect(shellVersion(FILES)).toMatch(/^[0-9a-f]{8}$/);
    expect(shellVersion(FILES)).toBe(shellVersion([...FILES]));
    expect(shellVersion(shellFiles([...OUTPUTS, "assets/More-Nn33Mm44.js"]))).not.toBe(shellVersion(FILES));
  });
});

// P7-5 (#1636): install stores only what the first screen needs; the tab pages come when the page is idle; retired and
// rarely opened pages are stored the first time they are opened.
const chunk = (fileName: string, o: Partial<Output> = {}): Output => ({ fileName, type: "chunk", imports: [], facadeModuleId: null, ...o });
const css = (...f: string[]) => ({ importedCss: new Set(f) });
const BUNDLE: Output[] = [
  chunk("assets/index-AbC12345.js", { isEntry: true, imports: ["assets/react-CozFcNv-.js", "assets/api-Aa.js"], viteMetadata: css("assets/index-ZyX98765.css") }),
  chunk("assets/react-CozFcNv-.js"), chunk("assets/api-Aa.js"),
  { fileName: "assets/index-ZyX98765.css", type: "asset" },
  chunk("assets/Positions-Pp.js", { facadeModuleId: "/app/src/pages/Positions.tsx", imports: ["assets/Sheet-Ss.js", "assets/api-Aa.js"], viteMetadata: css("assets/Positions-Pp.css") }),
  chunk("assets/Sheet-Ss.js"), { fileName: "assets/Positions-Pp.css", type: "asset" },
  chunk("assets/Safety-Qq11Ww22.js", { facadeModuleId: "/app/src/pages/Safety.tsx", imports: ["assets/Sheet-Ss.js"] }),
  chunk("assets/Strategy-Rr.js", { facadeModuleId: "/app/src/pages/Strategy.tsx", imports: ["assets/Retired-Xx.js"] }),
  chunk("assets/Retired-Xx.js"), chunk("assets/FineTune-Ff.js", { facadeModuleId: "/app/src/pages/FineTune.tsx" }),
  chunk("assets/Onboarding-Oo.js", { facadeModuleId: "/app/src/pages/Onboarding.tsx" }),
  { fileName: "index.html", type: "asset" }, { fileName: "manifest.webmanifest", type: "asset" },
];

describe("the precache plan (P7-5)", () => {
  it("first: the page, the entry and its static imports with their CSS, the fonts", () => {
    expect(shellPlan(BUNDLE).first).toEqual(["/", "/assets/api-Aa.js", "/assets/index-AbC12345.js", "/assets/index-ZyX98765.css", "/assets/react-CozFcNv-.js", ...SHELL_FONTS]);
  });
  it("later: the tab pages and what they import, nothing of first; never the retired pages or a rarely opened one", () => {
    const { later } = shellPlan(BUNDLE);
    expect(later).toEqual(["/assets/Positions-Pp.css", "/assets/Positions-Pp.js", "/assets/Safety-Qq11Ww22.js", "/assets/Sheet-Ss.js"]);
    expect(later.some((f) => /Strategy|FineTune|Retired|Onboarding/.test(f))).toBe(false);
  });
  it("install stores the first list only; a 'warm' message fetches the later list, skipping what is stored or not code", async () => {
    const { first, later } = shellPlan(BUNDLE);
    const w = boot(swSource(first, later), (u) => (u.includes("Sheet") ? res("<html>", "text/html") : online(u)));
    await w.lifecycle("install");
    const name = CACHE_PREFIX + shellVersion([...first, ...later]);
    expect([...w.stores.get(name)!.keys()]).toEqual(first);
    expect(w.asked.some((u) => later.includes(u))).toBe(false);
    await w.lifecycle("activate");
    await w.message({ type: "something-else" });
    expect(w.asked.some((u) => later.includes(u))).toBe(false);
    await w.message({ type: "warm" });
    expect([...w.stores.get(name)!.keys()]).toEqual([...first, "/assets/Positions-Pp.css", "/assets/Positions-Pp.js", "/assets/Safety-Qq11Ww22.js"]);
    const n = w.asked.length;
    await w.message({ type: "warm" });
    expect(w.asked.length - n).toBe(1); // only the one that was not stored (the host answered it with a page)
    // a retired page is still stored on first use
    expect((await w.get("/assets/Strategy-Rr.js"))?.body).toBe("code of /assets/Strategy-Rr.js");
    expect(w.stores.get(name)!.has("/assets/Strategy-Rr.js")).toBe(true);
  });
  it("offline while warming: stops, stores nothing broken", async () => {
    const { first, later } = shellPlan(BUNDLE);
    let up = true;
    const w = boot(swSource(first, later), (u) => { if (!up) throw new TypeError("Failed to fetch"); return online(u); });
    await w.lifecycle("install");
    up = false;
    await w.message({ type: "warm" });
    expect([...w.stores.get(CACHE_PREFIX + shellVersion([...first, ...later]))!.keys()]).toEqual(first);
  });
});

describe("the service worker", () => {
  it("install stores the shell, the page fetched fresh; activate deletes an older build's store and nothing that is not the app's", async () => {
    const stores = new Map([[`${CACHE_PREFIX}old00000`, new Map([["/", res("old")]])], ["someone-elses", new Map<string, Res>()]]);
    const w = boot(swSource(FILES), online, stores);
    await w.lifecycle("install");
    expect([...w.stores.get(NAME)!.keys()]).toEqual(FILES);
    expect(w.fresh).toEqual(["/"]); // the page past the browser's own cache; hashed files may come from it
    expect(w.flags.skipped).toBe(true);
    await w.lifecycle("activate");
    expect([...w.stores.keys()].sort()).toEqual([NAME, "someone-elses"].sort());
    expect(w.flags.claimed).toBe(true);
  });

  it("a file of the shell that cannot be fetched fails the install (the old worker stays)", async () => {
    const w = boot(swSource(FILES), (u) => (u.includes("Safety") ? res("", "text/html", 404) : online(u)));
    await expect(w.lifecycle("install")).rejects.toThrow(/precache/);
    expect(w.flags.skipped).toBe(false);
  });

  it("NEVER touches the data: another host, /api/*, and anything that is not a GET pass straight through", async () => {
    const w = boot(swSource(FILES), online);
    await w.lifecycle("install");
    const before = w.asked.length;
    for (const [url, o] of [
      ["https://abc.supabase.co/rest/v1/rpc/kb_overview", { method: "POST" }],
      ["https://abc.supabase.co/rest/v1/rpc/kb_health", {}],
      ["https://abc.supabase.co/auth/v1/token?grant_type=refresh_token", { method: "POST" }],
      ["https://abc.supabase.co/auth/v1/user", {}],
      ["https://cdn.tickerlogos.com.evil.example/apple.com", {}],
      ["http://cdn.tickerlogos.com/apple.com", {}],
      ["https://cdn.tickerlogos.com/apple.com", { method: "POST" }],
      ["https://financialmodelingprep.com/image-stock/AAPL.png", {}],
      ["https://static2.finnhub.io/file/publicdatany/finnhubimage/stock_logo/AAPL.png", {}],
      ["/intel", { mode: "navigate" }],
      ["/intel/", { mode: "navigate" }],
      ["/api/marks", {}],
      ["/api/summary?symbol=AAPL", {}],
      ["/api/check-ticker", { method: "POST" }],
      ["/api/logo-domain?symbol=AAPL", {}],
      ["/api/logo?t=apple.com", { method: "POST" }],
      ["https://cdn.tickerlogos.com/apple.com", {}],
      ["/assets/index-AbC12345.js", { method: "POST" }],
      ["/manifest.webmanifest?v=k2", {}],
      ["/icons/icon-192.png", {}],
      ["/favicon.ico?v=k1", {}],
    ] as [string, { method?: string; mode?: string }][]) expect(await w.get(url, o), url).toBeNull();
    expect(w.asked.length).toBe(before); // the worker made no request of its own for them
    expect([...w.stores.get(NAME)!.keys()]).toEqual(FILES); // and stored nothing new
  });

  it("a page opens from the network; offline, the stored page answers for any route, and the data still cannot", async () => {
    let net: (u: string) => Res = online;
    const w = boot(swSource(FILES), (u) => net(u));
    await w.lifecycle("install");
    net = (u) => res(`<html>fresh ${new URL(u).pathname}</html>`, "text/html");
    expect((await w.get("/positions", { mode: "navigate" }))!.body).toBe("<html>fresh /positions</html>");
    expect(w.stores.get(NAME)!.get("/")!.body).toBe("<html>shell</html>"); // a navigation is never stored
    expect(w.stores.get(NAME)!.has("/positions")).toBe(false);
    net = offline;
    expect((await w.get("/positions", { mode: "navigate" }))!.body).toBe("<html>shell</html>");
    expect((await w.get("/health", { mode: "navigate" }))!.body).toBe("<html>shell</html>");
    expect(await w.get("/api/marks")).toBeNull(); // the page's own request then fails: "You seem to be offline"
  });

  it("W6-12 (#1598): a very slow navigation gets the stored page after 4 s instead of a blank screen", async () => {
    vi.useFakeTimers();
    try {
      let net: (u: string) => Res = online;
      const w = boot(swSource(FILES), (u) => net(u));
      await w.lifecycle("install");
      net = () => new Promise<never>(() => {}) as never;
      const p = w.get("/positions", { mode: "navigate" });
      await vi.advanceTimersByTimeAsync(4001);
      expect((await p)!.body).toBe("<html>shell</html>");
    } finally { vi.useRealTimers(); }
  });

  it("the app's files answer from the store; a page chunk of an older build is stored on first use", async () => {
    let net: (u: string) => Res = online;
    const w = boot(swSource(FILES), (u) => net(u));
    await w.lifecycle("install");
    net = offline;
    expect((await w.get("/assets/index-AbC12345.js"))!.body).toBe("code of /assets/index-AbC12345.js");
    expect((await w.get("/fonts/outfit-core-400-normal.woff2"))!.ok).toBe(true);
    net = online;
    expect((await w.get("/assets/Tape-Old00001.js"))!.body).toBe("code of /assets/Tape-Old00001.js");
    net = offline;
    expect((await w.get("/assets/Tape-Old00001.js"))!.body).toBe("code of /assets/Tape-Old00001.js");
  });

  it("the host's page in place of a missing script, or an error, is passed on and never stored", async () => {
    const w = boot(swSource(FILES), online);
    await w.lifecycle("install");
    const w2 = boot(swSource(FILES), () => res("<html>shell</html>", "text/html; charset=utf-8"), w.stores);
    expect((await w2.get("/assets/Gone-Xx00Yy11.js"))!.body).toBe("<html>shell</html>");
    expect(w.stores.get(NAME)!.has("/assets/Gone-Xx00Yy11.js")).toBe(false);
    const w3 = boot(swSource(FILES), () => res("nope", "text/javascript", 500), w.stores);
    expect((await w3.get("/assets/Err-Xx00Yy11.js"))!.status).toBe(500);
    expect(w.stores.get(NAME)!.has("/assets/Err-Xx00Yy11.js")).toBe(false);
  });

  it("the host never lets a browser keep an old worker: /sw.js is served with no-cache (vercel.json)", async () => {
    const vercel = (await import("../../vercel.json")).default as { headers: { source: string; headers: { key: string; value: string }[] }[] };
    expect(vercel.headers.find((h) => h.source === `/${SW_PATH}`)?.headers).toContainEqual({ key: "Cache-Control", value: "no-cache" });
  });

  it("the worker's text names no host and no key: it knows only this site's paths", () => {
    const src = swSource(FILES);
    expect(src).not.toMatch(/supabase|https?:\/\/|apikey|token/i);
    expect(src.match(/[a-z0-9-]+(\.[a-z0-9-]+)*\.(com|co|io|net|org|app)\b/g)).toBeNull(); // P7-9: not even the logo CDN
    expect(src).toContain('url.pathname.startsWith("/api/")');
  });
});

// Logos (owner, 14 Dec 2026): the logo images are kept in their own bucket, cache-first, across app restarts. P7-9 (#1640):
// they come from this site's own /api/logo now; the browser asks no logo host itself.
describe("the logo bucket (this site's /api/logo only)", () => {
  const DAY = 864e5;
  const LOGO = (d: string) => `${LOGO_PATH}?t=${d}`;
  const nameOf = (u: string) => new URL(u, ORIGIN).searchParams.get("t") ?? "";
  const png = (d: string, status = 200, kind = "cors") => res(status === 200 ? `png of ${d}` : "", "image/png", status, kind);
  /** A worker whose network answers logos from `answer`, counting each request. */
  async function logoWorker(answer: (url: string) => Res = (u) => png(nameOf(u))) {
    let net: (u: string) => Res = online;
    const w = boot(swSource(FILES), (u) => net(u));
    await w.lifecycle("install");
    net = (u) => (u.includes(`${LOGO_PATH}?`) ? answer(u) : online(u));
    const logoAsks = () => w.asked.filter((u) => u.includes(`${LOGO_PATH}?`)).length;
    const bucket = () => w.stores.get(LOGO_CACHE) ?? new Map<string, Res>();
    const logos = () => [...bucket().keys()].filter((k) => !k.includes("kb-stored"));
    return { w, logoAsks, bucket, logos, setNet: (f: (u: string) => Res) => { net = f; } };
  }
  afterEach(() => { vi.useRealTimers(); });

  it("a miss goes to the network and is stored with its stamp; a hit is answered from the bucket without asking", async () => {
    const { w, logoAsks, bucket, logos } = await logoWorker();
    expect((await w.get(LOGO("apple.com")))!.body).toBe("png of apple.com");
    expect(logoAsks()).toBe(1);
    expect(logos()).toEqual([LOGO("apple.com")]);
    expect(bucket().get(`${LOGO("apple.com")}&kb-stored=`)!.body).toMatch(new RegExp(`^\\d+ ${LOGO_DAYS * DAY}$`));
    expect((await w.get(LOGO("apple.com")))!.body).toBe("png of apple.com");
    expect(logoAsks()).toBe(1);                                               // cache-first: no second request
    expect([...w.stores.get(NAME)!.keys()]).toEqual(FILES);                   // the shell store is untouched
  });

  it("an entry is kept 30 days, then asked again (and offline, the old logo still answers)", async () => {
    vi.useFakeTimers({ toFake: ["Date"] });
    vi.setSystemTime(new Date("2026-12-14T12:00:00Z"));
    const { w, logoAsks, setNet } = await logoWorker();
    await w.get(LOGO("apple.com"));
    vi.setSystemTime(Date.now() + 29 * DAY);
    await w.get(LOGO("apple.com"));
    expect(logoAsks()).toBe(1);
    vi.setSystemTime(Date.now() + 2 * DAY);                                    // 31 days old
    setNet(offline);
    expect((await w.get(LOGO("apple.com")))!.body).toBe("png of apple.com");  // stale beats nothing when offline
    setNet((u) => png("new " + nameOf(u)));
    expect((await w.get(LOGO("apple.com")))!.body).toBe("png of new apple.com");
    expect((await w.get(LOGO("apple.com")))!.body).toBe("png of new apple.com");
    expect(logoAsks()).toBe(3);                                                // the offline try, the refresh; then the bucket
  });

  it(`at most ${LOGO_MAX} logos: past that the oldest stored are dropped, stamps included`, async () => {
    const { w, logos, bucket } = await logoWorker();
    for (let i = 0; i < LOGO_MAX + 5; i++) await w.get(LOGO(`co${i}.com`));
    expect(logos()).toHaveLength(LOGO_MAX);
    expect(logos()[0]).toBe(LOGO("co5.com"));
    expect(logos().at(-1)).toBe(LOGO(`co${LOGO_MAX + 4}.com`));
    expect(bucket().size).toBe(2 * LOGO_MAX);                                 // one stamp per logo, none orphaned
    expect(bucket().has(`${LOGO("co0.com")}&kb-stored=`)).toBe(false);
  });

  it("a 404 is kept one day only, then asked again; an error is never stored", async () => {
    vi.useFakeTimers({ toFake: ["Date"] });
    vi.setSystemTime(new Date("2026-12-14T12:00:00Z"));
    const { w, logoAsks, bucket, logos, setNet } = await logoWorker((u) => png(u, 404));
    expect((await w.get(LOGO("nologo.com")))!.status).toBe(404);
    expect(bucket().get(`${LOGO("nologo.com")}&kb-stored=`)!.body).toMatch(new RegExp(`^\\d+ ${DAY}$`));
    vi.setSystemTime(Date.now() + DAY - 1000);
    expect((await w.get(LOGO("nologo.com")))!.status).toBe(404);
    expect(logoAsks()).toBe(1);
    vi.setSystemTime(Date.now() + 2000);                                       // more than a day
    setNet((u) => png(nameOf(u)));
    expect((await w.get(LOGO("nologo.com")))!.status).toBe(200);              // the CDN has it now
    expect(logoAsks()).toBe(2);
    setNet(() => res("busy", "text/plain", 503));
    expect((await w.get(LOGO("down.com")))!.status).toBe(503);
    setNet(() => res("", "text/html", 301));
    expect((await w.get(LOGO("moved.com")))!.status).toBe(301);
    expect(logos()).toEqual([LOGO("nologo.com")]);
  });

  it("an opaque answer is stored only for a no-cors request (one day), and never answers a CORS request", async () => {
    const { w, logoAsks, logos, bucket } = await logoWorker((u) => png(nameOf(u), 0, "opaque"));
    await w.get(LOGO("a.com"));                                              // a CORS request answered opaque: not stored
    expect(logos()).toEqual([]);
    await w.get(LOGO("b.com"), { mode: "no-cors" });
    expect(logos()).toEqual([LOGO("b.com")]);
    expect(bucket().get(`${LOGO("b.com")}&kb-stored=`)!.body).toMatch(new RegExp(`^\\d+ ${DAY}$`));
    await w.get(LOGO("b.com"), { mode: "no-cors" });
    expect(logoAsks()).toBe(2);
    await w.get(LOGO("b.com"));                                               // CORS: the opaque copy cannot serve it
    expect(logoAsks()).toBe(3);
  });

  it("a new build keeps the logo bucket; a stamp key from outside is never routed to it", async () => {
    const { w, logos } = await logoWorker();
    await w.get(LOGO("apple.com"));
    const next = boot(swSource(shellFiles([...OUTPUTS, "assets/More-Nn33Mm44.js"])), online, w.stores);
    await next.lifecycle("install"); await next.lifecycle("activate");
    expect(w.stores.has(LOGO_CACHE)).toBe(true);
    expect(logos()).toEqual([LOGO("apple.com")]);
    expect(await w.get(`${LOGO("apple.com")}&kb-stored=`)).toBeNull();       // a stamp key: passes straight through
    expect(await w.get(LOGO_PATH)).toBeNull();                                // no source: passes through (api/logo.ts says 400)
    expect(await w.get("https://cdn.tickerlogos.com/apple.com")).toBeNull();  // the old host is not looked at any more
  });
});

// Push (migration 0074, #1233): a push shows a notification (never stores anything); a tap opens the app on the page
// the message names, only a path on this site.
describe("push and notificationclick", () => {
  function pushScope() {
    const handlers: Record<string, (e: unknown) => void> = {};
    const shown: { title: string; o: { body: string; data: { url: string }; tag?: string } }[] = [];
    const opened: string[] = [];
    const clientsList: { url: string; focus(): Promise<void>; navigate(u: string): Promise<unknown> }[] = [];
    const self = { location: { origin: ORIGIN }, addEventListener: (t: string, f: (e: unknown) => void) => { handlers[t] = f; },
      registration: { showNotification: async (title: string, o: never) => { shown.push({ title, o }); } },
      clients: { matchAll: async () => clientsList, openWindow: async (u: string) => { opened.push(u); } } };
    const caches = { open: async () => ({}), keys: async () => [], delete: async () => true };
    new Function("self", "caches", "fetch", "Request", "Response", "URL", swSource(FILES))(self, caches, () => { throw new Error("no network"); }, class {}, {}, URL);
    const fire = async (t: string, e: Record<string, unknown>) => { let p: Promise<unknown> = Promise.resolve(); handlers[t]({ ...e, waitUntil: (x: Promise<unknown>) => { p = x; } }); await p; };
    return { fire, shown, opened, clientsList, self };
  }
  it("shows the message's title and body, and keeps only a path on this site", async () => {
    const w = pushScope();
    await w.fire("push", { data: { json: () => ({ title: "Sold 140 PFE at $28.38 · ▼ −$17.35", body: "Wed 9 Dec, 21:50 (15:50 ET)", url: "/activity", tag: "order-2026-12-09-PFE-sell" }) } });
    await w.fire("push", { data: { json: () => ({ title: "x", url: "https://evil.example/" }) } });
    await w.fire("push", { data: { json: () => ({ title: "y", url: "//evil.example/" }) } });
    await w.fire("push", { data: { json: () => { throw new Error("not json"); } } });
    await w.fire("push", {});
    expect(w.shown.map((s) => [s.title, s.o.data.url])).toEqual([["Sold 140 PFE at $28.38 · ▼ −$17.35", "/activity"], ["x", "/"], ["y", "/"], ["kaibo", "/"], ["kaibo", "/"]]);
    expect(w.shown[0].o.tag).toBe("order-2026-12-09-PFE-sell");
    expect(w.shown[0].o.body).toBe("Wed 9 Dec, 21:50 (15:50 ET)");
  });
  it("a tap opens the page in the open app, or opens the app on it", async () => {
    const w = pushScope();
    await w.fire("notificationclick", { notification: { close() {}, data: { url: "/activity" } } });
    expect(w.opened).toEqual(["/activity?run=live"]); // R8-APP-2: it names no run, so the one in progress
    const went: string[] = [];
    w.clientsList.push({ url: `${ORIGIN}/`, focus: async () => { went.push("focus"); }, navigate: async (u) => { went.push(u); } });
    await w.fire("notificationclick", { notification: { close() {}, data: { url: "/safety" } } });
    expect(went).toEqual(["/safety", "focus"]);
    await w.fire("notificationclick", { notification: { close() {}, data: { url: "https://evil.example/" } } });
    expect(went.slice(2)).toEqual(["/", "focus"]);
    expect(w.opened).toEqual(["/activity?run=live"]);
    await w.fire("notificationclick", { notification: { close() {}, data: { url: "/activity?run=57" } } });
    expect(went.slice(4)).toEqual(["/activity?run=57", "focus"]);
  });
  it("W6-32: an address that browsers read as another host ('/\\host') is never opened", async () => {
    const w = pushScope();
    await w.fire("push", { data: { json: () => ({ title: "z", url: "/\\evil.example/x" }) } });
    await w.fire("push", { data: { json: () => ({ title: "q", url: "/activity?x=1#top" }) } });
    expect(w.shown.map((s) => s.o.data.url)).toEqual(["/", "/activity?x=1#top"]);
    await w.fire("notificationclick", { notification: { close() {}, data: { url: "/\\evil.example/x" } } });
    expect(w.opened).toEqual(["/"]);
  });
  it("W6-23: a changed subscription: subscribe again with the same key and tell the open pages", async () => {
    const w = pushScope();
    const told: unknown[] = [];
    w.clientsList.push({ url: `${ORIGIN}/`, focus: async () => {}, navigate: async () => null, postMessage: (m: unknown) => { told.push(m); } } as never);
    const made: unknown[] = [];
    (w.self.registration as Record<string, unknown>).pushManager = { subscribe: async (o: unknown) => { made.push(o); return { endpoint: "https://push.example/new" }; } };
    await w.fire("pushsubscriptionchange", { oldSubscription: { options: { applicationServerKey: "KEY" } }, newSubscription: null });
    expect(made).toEqual([{ userVisibleOnly: true, applicationServerKey: "KEY" }]);
    expect(told).toEqual([{ type: "kb-push-changed" }]);
  });
  it("an open page that cannot be navigated: a new window", async () => {
    const w = pushScope();
    w.clientsList.push({ url: `${ORIGIN}/`, focus: async () => {}, navigate: async () => { throw new TypeError("not controlled"); } });
    await w.fire("notificationclick", { notification: { close() {}, data: { url: "/activity" } } });
    expect(w.opened).toEqual(["/activity?run=live"]);
  });
});
