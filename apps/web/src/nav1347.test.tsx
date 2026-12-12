// #1347 (page_map_v5.md sections 3 and 4): "How it decides" in the desktop and tablet navigation, and one header row
// from 761 px (the links after the fourth fold into More ▾ up to 1279 px). The height is measured in the browser by
// scripts/mobile_check.py --interact (820 and 1024 px: one row, at most 72 px).
import { describe, expect, it, vi } from "vitest";
import css from "./app.css?raw";
import { Shell } from "./components/Shell";
import type { Run } from "./lib/api";
import { paperRun, render, text } from "./pages/testkit";

vi.mock("./lib/api", () => import("./pages/testkit-api"));
vi.stubGlobal("localStorage", { getItem: () => null, setItem: () => {} });

const shell = (run: Run, path = "/") => render(<Shell />, { path, route: "*", seeds: [
  { key: ["runs"], data: [run] },
  { key: ["overview", run.id], data: { run, daily: [], pending_commands: [], ledger: null, today: null, segments: [], halts_today: [],
    heartbeat: [{ process: "engine", ts: new Date().toISOString(), detail: { state: "trading" } }] } },
] });
const topnav = (html: string) => html.slice(html.indexOf('<nav class="topnav"'), html.indexOf("</nav>", html.indexOf('<nav class="topnav"')));

describe("#1347 interim navigation", () => {
  it("the top navigation links How it decides, and has a More menu button (not a link) for the folded links", () => {
    const nav = topnav(shell(paperRun()));
    expect(nav).toMatch(/<a[^>]*href="\/how"[^>]*>How it decides/);
    expect(nav).toMatch(/<button[^>]*class="navmenu-btn"[^>]*aria-haspopup="menu"[^>]*aria-expanded="false"/);
    expect(nav).not.toMatch(/<a[^>]*>[^<]*<button/);
  });
  it("links after the fourth are marked to fold; More names the current page when it is a folded one", () => {
    const nav = topnav(shell(paperRun()));
    expect((nav.match(/nav-fold/g) ?? []).length).toBeGreaterThanOrEqual(4);
    expect(nav).not.toMatch(/href="\/positions"[^>]*nav-fold|nav-fold[^>]*href="\/positions"/);
    expect(text(topnav(shell(paperRun(), "/how")))).toMatch(/How it decides\s+▾/);
  });
  it("CSS: one row from 761 px, 64 px from 761 to 1279 px; no 720 px phone line left", () => {
    expect(css).toMatch(/@media \(min-width: 761px\) \{\s*header\.top \{ flex-wrap: nowrap; \}/);
    expect(css).toMatch(/@media \(min-width: 761px\) and \(max-width: 1279px\) \{\s*header\.top \{ min-height: 64px;/);
    expect(css).toContain("nav.topnav a.nav-fold { display: none; }");
    expect(css).not.toContain("max-width: 720px");
  });
});
