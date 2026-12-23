// Page map v5 (docs/design/page_map_v5.md, #1322 and its interim step #1347): the seven destinations, the one-row header
// from 761 px with More ▾ on tablets, the account menu, the phone tabs, the redirects and the page titles. Heights and
// the menus' keyboard use are measured in the browser by scripts/mobile_check.py --interact (820 and 1024 px).
import { describe, expect, it, vi } from "vitest";
import css from "./app.css?raw";
import mainSrc from "./main.tsx?raw";
import { Shell, pageTitle, tabHref } from "./components/Shell";
import { navKind, tabOf } from "./lib/navmap";
import type { Run } from "./lib/api";
import { DEST, ROUTE_LOADERS } from "./routes";
import { paperRun, render, text } from "./pages/testkit";

vi.mock("./lib/api", () => import("./pages/testkit-api"));
vi.stubGlobal("localStorage", { getItem: () => null, setItem: () => {} });

const shell = (run: Run, path = "/", halts: unknown[] = []) => render(<Shell />, { path, route: "*", seeds: [
  { key: ["runs"], data: [run] },
  { key: ["overview", run.id], data: { run, daily: [], pending_commands: [], ledger: null, today: null, segments: [], halts_today: halts,
    heartbeat: [{ process: "engine", ts: new Date().toISOString(), detail: { state: "trading" } }] } },
] });
const slice = (html: string, open: string) => html.slice(html.indexOf(open), html.indexOf("</nav>", html.indexOf(open)));
const topnav = (html: string) => slice(html, '<nav class="topnav"');
const links = (nav: string) => [...nav.matchAll(/<a\b[^>]*href="([^"]+)"[^>]*>([^<]+)/g)].map((m) => [m[1], m[2]]);

describe("page map v6: navigation (the owner's decision of 17 Dec 2026, #1600)", () => {
  it("desktop: Home, Portfolio, Rules, Safety, Results, in that order", () => {
    expect(links(topnav(shell(paperRun())))).toEqual([["/", "Home"], ["/positions", "Portfolio"], [DEST.rules, "Rules"],
      ["/safety", "Safety"], [DEST.results, "Results"]]);
  });
  it("tablet: Results folds into More ▾, a button (not a link) that names it when it is the page shown", () => {
    const nav = topnav(shell(paperRun()));
    expect(nav).toMatch(/<button[^>]*class="navmenu-btn"[^>]*aria-haspopup="menu"[^>]*aria-expanded="false"/);
    expect(nav.match(/nav-fold/g)).toHaveLength(1);
    expect(nav).not.toMatch(/<a[^>]*>[^<]*<button|<button[^>]*>[^<]*<a /);
    expect(text(topnav(shell(paperRun(), "/results")))).toMatch(/Results\s+▾/);
  });
  it("a tab is the active one on every page under it", () => {
    for (const [p, tab] of [["/", "/"], ["/positions", "/positions"], ["/activity", "/positions"], ["/positions/12", "/positions"],
      ["/rule/rules", DEST.rules], ["/rule/lists", DEST.rules], ["/rule", DEST.rules], ["/rule/rules/new", DEST.rules], ["/safety", "/safety"],
      ["/results", "/more"], ["/settings", "/more"], ["/how", "/more"], ["/more", "/more"]] as const) expect(tabOf(p), p).toBe(tab);
    const html = shell(paperRun(), "/activity");
    const bar = html.slice(html.indexOf('<nav class="tabbar"'));
    expect(bar).toMatch(/<a class="active" aria-current="page" href="\/positions"[^>]*>[\s\S]*?Portfolio/);
    expect(topnav(html)).toMatch(/<a class="active" aria-current="page" href="\/positions"/);
  });
  it("a tab opens where it was left; a tap on the open tab goes to its first page", () => {
    shell(paperRun(), "/rule/lists");
    expect(tabHref(DEST.rules, "/")).toBe("/rule/lists");
    expect(tabHref(DEST.rules, "/rule/lists")).toBe(DEST.rules);
    expect(tabHref("/safety", "/")).toBe("/safety");
  });
  it("tab and segment pages fade; detail pages push", () => {
    for (const p of ["/", "/positions", "/activity", DEST.rules, DEST.lists, "/rule", "/results"]) expect(navKind(p), p).toBe("tab");
    for (const p of ["/positions/12", "/rule/rules/new", "/rule/rules/abc/experiment"]) expect(navKind(p), p).toBe("push");
  });
  it("the account menu (⚙) is a button named 'Settings and help'; the footer has no New run and no Sign out", () => {
    const html = shell(paperRun());
    expect(html).toMatch(/<button[^>]*class="navmenu-btn"[^>]*aria-haspopup="menu"[^>]*aria-label="Settings and help"/);
    const foot = html.slice(html.indexOf('<div class="foot">'));
    expect(text(foot.slice(0, foot.indexOf("</div>")))).toBe("Paper trading only · simulated money · Help");
    expect(foot).not.toMatch(/New run|Sign out/);
  });
  it("Safety carries the halt dot with a spoken name; it is never folded, so More ▾ has none", () => {
    const nav = topnav(shell(paperRun(), "/", [{ kind: "drift", reason: "x", ts: new Date().toISOString() }]));
    expect(nav).toMatch(/<a [^>]*aria-label="Safety, halted"[^>]*href="\/safety"/);
    expect(nav).not.toMatch(/aria-label="More, halted"/);
  });
  it("the chip links to Safety; More stays the active tab on Results, Settings and Help", () => {
    expect(shell(paperRun())).toMatch(/<a class="chip engine-chip[^>]*href="\/safety"/);
    for (const p of [DEST.results, "/settings", "/how"]) expect(tabOf(p)).toBe("/more");
    expect(tabOf(DEST.rule)).not.toBe("/more");
  });
  it("page titles follow the new names; Home keeps the app's title", () => {
    expect(pageTitle("/")).toBe("kaibo · paper");
    expect(pageTitle("/safety")).toBe("Safety · kaibo · paper");
    expect(pageTitle("/settings")).toBe("Settings · kaibo · paper");
    expect(pageTitle("/how")).toBe("Help · kaibo · paper");
    expect(pageTitle(DEST.results)).toBe("Results · kaibo · paper");
    // N7-7 (#1606): each page under Rules has its own title
    expect(pageTitle(DEST.rule)).toBe("Current rule · kaibo · paper");
    expect(pageTitle(DEST.rules)).toBe("Rules · kaibo · paper");
    expect(pageTitle(DEST.lists)).toBe("My lists · kaibo · paper");
    expect(pageTitle("/rule/rules/new")).toBe("New rule · kaibo · paper");
    expect(pageTitle("/rule/rules/5")).toBe("Rule · kaibo · paper");
    expect(pageTitle("/positions")).toBe("Portfolio · kaibo · paper");
    expect(pageTitle("/activity")).toBe("Portfolio · kaibo · paper");
  });
});

describe("page map v5: addresses (section 8)", () => {
  it("/safety is a route; /health redirects to it with replace, keeping the query and the hash", () => {
    expect(Object.keys(ROUTE_LOADERS)).toContain("/safety");
    expect(Object.keys(ROUTE_LOADERS)).not.toContain("/health");
    // #1443: with its own fallback (an inline Pause buying) when the chunk cannot load
    expect(mainSrc).toContain('"/safety": page("Safety", <Health />, "list", (retry) => <SafetyFallback retry={retry} />),');
    expect(mainSrc).toContain('<Route path="safety" element={TABS["/safety"]} />');
    expect(mainSrc).toContain('<Route path="health" element={<Moved to="/safety" />} />');
    expect(mainSrc).toMatch(/<Navigate to=\{`\$\{path\}\$\{search\}\$\{(\w+) \? `#\$\{\1\}` : hash\}`\} replace \/>/);
  });
  it("Results and Rule lead to a route that exists on main; an old address keeps working until its new page is there", () => {
    for (const to of [DEST.results, DEST.rule]) expect(Object.keys(ROUTE_LOADERS)).toContain(to);
    for (const [old, to] of [["/report", "/results"]]) {
      const target = Object.keys(ROUTE_LOADERS).includes(to);
      if (target) expect(mainSrc).toContain(`<Route path="${old.slice(1)}" element={<Moved to="${to}" />} />`);
      else expect(mainSrc).toMatch(new RegExp(`<Route path="${old.slice(1)}" element=\\{page\\(`));
    }
    expect(mainSrc).toMatch(/<Route path="gate" element=\{(page\(|<Moved to="\/rule#evidence" \/>)/);
  });
  it("#1602: the retired Strategy and Fine-tune addresses, old and new, open Rules", () => {
    expect(mainSrc).toContain('<Route path="strategy/*" element={<Navigate to="/rule/rules" replace />} />');
    expect(mainSrc).toContain('<Route path="rule/retired/*" element={<Navigate to="/rule/rules" replace />} />');
    expect(Object.keys(ROUTE_LOADERS).filter((k) => k.includes("retired"))).toEqual([]);
  });
  it("#1600: the tab names as addresses redirect to their first pages", () => {
    expect(mainSrc).toContain('<Route path="portfolio" element={<Moved to="/positions" />} />');
    expect(mainSrc).toContain('<Route path="rules" element={<Moved to="/rule/rules" />} />');
    expect(mainSrc).toContain('<Route path="rules/lists" element={<Moved to="/rule/lists" />} />');
  });
});

describe("page map v5: CSS", () => {
  it("one row from 761 px; 64 px with More ▾ from 761 to 1099 px; no 720 px phone line left", () => {
    expect(css).toMatch(/@media \(min-width: 761px\) \{\s*header\.top \{ flex-wrap: nowrap; \}/);
    expect(css).toMatch(/@media \(min-width: 761px\) and \(max-width: 1099px\) \{\s*header\.top \{ min-height: 64px;/);
    expect(css).toContain("nav.topnav a.nav-fold { display: none; }");
    expect(css).toContain("@media (max-width: 760px) { .navmenu.account-menu { display: none; } }");
    expect(css).not.toContain("max-width: 720px");
  });
});
