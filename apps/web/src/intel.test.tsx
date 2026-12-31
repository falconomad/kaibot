// The owner, 29 Dec 2026: the header links to kaibo-intel, marked Beta, and /intel on this site is the whole of that app
// (vercel.json sends the path on). It is another app with news from outside in it, so it must stay apart from this one:
// the sandbox without allow-same-origin keeps it from this site's storage, where the sign-in is.
import { describe, expect, it, vi } from "vitest";
import VERCEL from "../vercel.json";
import { handle, INTEL, STAND_IN } from "../api/intel";
import { frameHtml } from "./boot/frame";
import { Shell } from "./components/Shell";
import { mark } from "./components/Logo";
import { paperRun, render } from "./pages/testkit";

vi.mock("./lib/api", () => import("./pages/testkit-api"));
vi.stubGlobal("localStorage", { getItem: () => null, setItem: () => {} });

const run = paperRun();
const link = `<a class="navmenu-btn intel" href="/intel/" target="_blank" rel="noopener">Intel <span class="tag">Beta</span><span class="sr-only"> (opens in a new tab)</span></a>`;

describe("the link to kaibo-intel", () => {
  it("stands in the header once, before and after the runs are read, as a plain link to a new tab with its Beta tag", () => {
    const loaded = render(<Shell />, { path: "/", route: "*", seeds: [{ key: ["runs"], data: [run] },
      { key: ["overview", run.id], data: { run, daily: [], pending_commands: [], ledger: null, today: null, segments: [], halts_today: [], heartbeat: [] } }] });
    const waiting = render(<Shell />, { path: "/", route: "*" });
    for (const html of [loaded, waiting]) expect(html.slice(0, html.indexOf("</header>")).split(link)).toHaveLength(2);
    expect(frameHtml(mark("word", "dark").box)).toContain('<a class="navmenu-btn intel">Intel <span class="tag">Beta</span></a>');
  });
});

describe("/intel (vercel.json)", () => {
  const rule = VERCEL.headers.find((h) => h.source === "/intel/(.*)")!.headers;
  const at = VERCEL.headers.findIndex((h) => h.source === "/intel/(.*)");
  it("is sent on whole, before the app's own page answers; without the slash its files would not be found", () => {
    expect(VERCEL.redirects).toEqual([{ source: "/intel", destination: "/intel/", permanent: false }]);
    expect(VERCEL.rewrites[0]).toEqual({ source: "/intel/", destination: "/api/intel" });
    expect(VERCEL.rewrites[1]).toEqual({ source: "/intel/(.*)", destination: "https://kaibo-intel.vercel.app/$1" });
  });
  it("has its own policy, after the general one, and no access to this site's storage", () => {
    expect(at).toBeGreaterThan(VERCEL.headers.findIndex((h) => h.source === "/(.*)"));
    const csp = rule.find((h) => h.key === "Content-Security-Policy")!.value;
    expect(csp).toMatch(/; sandbox allow-scripts /);
    expect(csp).not.toMatch(/allow-same-origin|allow-top-navigation/);
    expect(csp).toMatch(/frame-ancestors 'none'/);
    // from inside the sandbox its own files count as another site's
    expect(rule).toContainEqual({ key: "Access-Control-Allow-Origin", value: "*" });
  });
});

describe("its page (api/intel.ts): a stand-in for the storage that the sandbox blocks", () => {
  const PAGE = `<!doctype html><html><head><title>x</title><script>sessionStorage.n</script></head></html>`;
  const get = (answer: () => Response | Promise<Response>) => { const f = vi.fn(async () => answer()); return handle(new Request("https://kaibo.example/intel/?a=1", { headers: { cookie: "s=1" } }), f).then((r) => ({ r, f })); };
  /** A window whose storage throws, as in the sandbox, after the stand-in ran in it. */
  const boxed = (blocked: boolean) => {
    const w: Record<string, any> = {}, real = {};
    for (const n of ["localStorage", "sessionStorage"]) Object.defineProperty(w, n, { configurable: true, get: () => { if (blocked) throw new DOMException("sandboxed", "SecurityError"); return real; } });
    new Function("window", STAND_IN.replace(/<\/?script>/g, ""))(w);
    return { w, real };
  };
  it("puts it before the app's first script and passes nothing of the visitor on", async () => {
    const { r, f } = await get(() => new Response(PAGE));
    expect(await r.text()).toBe(PAGE.replace("<head>", () => "<head>" + STAND_IN));
    expect(r.headers.get("content-type")).toBe("text/html; charset=utf-8");
    expect(f.mock.calls).toEqual([[INTEL, { headers: { accept: "text/html" }, signal: expect.any(AbortSignal) }]]);
  });
  it("sends the visitor to the app's own address when it does not answer with a page", async () => {
    for (const bad of [() => new Response("no", { status: 500 }), () => new Response("{}"), () => { throw new Error("down"); }]) {
      const { r } = await get(bad);
      expect([r.status, r.headers.get("location"), r.headers.get("cache-control")]).toEqual([302, INTEL, "no-store"]);
    }
  });
  it("works like a storage, each of the two on its own, and leaves a real one alone", () => {
    const { w } = boxed(true), s = w.sessionStorage;
    expect([+s.n || 0, s.getItem("n"), s.getItem("getItem"), s.length]).toEqual([0, null, null, 0]);
    s.n = 3; s.setItem("m", 4);
    expect([+s.n, s.getItem("m"), s.length, s.key(1), w.localStorage.n]).toEqual([3, "4", 2, "m", undefined]);
    s.removeItem("n"); expect(s.length).toBe(1); s.clear(); expect(s.length).toBe(0);
    const open = boxed(false); expect(open.w.sessionStorage).toBe(open.real);
  });
});
