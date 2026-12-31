// The owner, 29 Dec 2026: the header links to kaibo-intel, marked Beta, and /intel on this site is the whole of that app
// (vercel.json sends the path on). It is another app with news from outside in it, so it must stay apart from this one:
// the sandbox without allow-same-origin keeps it from this site's storage, where the sign-in is.
import { describe, expect, it, vi } from "vitest";
import VERCEL from "../vercel.json";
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
    expect(VERCEL.rewrites[0]).toEqual({ source: "/intel/(.*)", destination: "https://kaibo-intel.vercel.app/$1" });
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
