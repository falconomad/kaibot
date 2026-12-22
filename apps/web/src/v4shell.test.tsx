// v4 PR 2 (docs/design/mobile_first_v4.md): tokens, one-row phone header, five-tab bar with the Engine dot, More, the
// bottom sheet. Interaction (focus, Escape, swipe) is checked in the browser by scripts/mobile_check.py --interact.
import { runLimits } from "./lib/derive";
import { describe, expect, it, vi } from "vitest";
import css from "./app.css?raw";
import tokens from "./v4tokens.css?raw";
import mainSrc from "./main.tsx?raw";
import sheetSrc from "./components/Sheet.tsx?raw";
import { Shell } from "./components/Shell";
import { More } from "./pages/More";
import type { Overview, Run } from "./lib/api";
import { ctxFor, paperRun, render, text } from "./pages/testkit";

vi.mock("./lib/api", () => import("./pages/testkit-api"));
vi.stubGlobal("localStorage", { getItem: () => null, setItem: () => {} });

const fresh = () => new Date().toISOString();
const shell = (run: Run, o: Partial<Overview>, path = "/") => render(<Shell />, { path, seeds: [
  { key: ["runs"], data: [run] },
  { key: ["overview", run.id], data: { run, daily: [], pending_commands: [], ledger: null, today: null, segments: [], halts_today: [],
    heartbeat: [{ process: "engine", ts: fresh(), detail: { state: "trading" } }], ...o } },
] });
const tabbar = (html: string) => html.slice(html.indexOf('<nav class="tabbar"'), html.indexOf("</nav>", html.indexOf('<nav class="tabbar"')));

describe("v4 shell", () => {
  it("#1326: before the first answer the chip says 'Checking…', neutral, and the Engine tab has no dot", () => {
    const html = render(<Shell />, { seeds: [{ key: ["runs"], data: [paperRun()] }] }); // the overview has not answered
    const t = text(html);
    expect(t).toContain("Checking…");
    expect(t).not.toMatch(/Engine offline|never connected|\bOff\b/);
    expect(tabbar(html)).not.toContain("tab-dot");
  });
  it("#1326: a first answer that failed is 'State unknown', never 'offline'", () => {
    const run = paperRun();
    const html = render(<Shell />, { seeds: [{ key: ["runs"], data: [run] }, { key: ["overview", run.id], error: new Error("timeout") }] });
    const t = text(html);
    expect(t).toContain("State unknown");
    expect(t).not.toMatch(/Engine offline|never connected|Checking…/);
    expect(tabbar(html)).not.toContain("tab-dot");
  });
  it("five tabs: Home, Portfolio, Rules, Safety, More (page map v6, the owner's decision of 17 Dec 2026, #1600)", () => {
    const t = text(tabbar(shell(paperRun(), {})));
    expect(t).toBe("Home Portfolio Rules Safety More");
  });
  it("the Safety tab carries a red dot while a halt is in force, amber while the engine is offline, none otherwise", () => {
    const halt = tabbar(shell(paperRun(), { halts_today: [{ kind: "drift", reason: "x", ts: fresh() }] }));
    expect(halt).toContain('class="tab-dot breach"');
    expect(halt).toContain('aria-label="Safety, halted"');
    const dead = { heartbeat: [{ process: "engine", ts: "2026-01-01T00:00:00Z", detail: { state: "trading" } }] };
    vi.useFakeTimers({ now: new Date("2026-11-19T15:00:00Z"), toFake: ["Date"] }); // Thu 10:00 ET: market hours
    try { expect(tabbar(shell(paperRun(), dead))).toContain('class="tab-dot offline"'); } finally { vi.useRealTimers(); }
    vi.useFakeTimers({ now: new Date("2026-11-18T22:35:00Z"), toFake: ["Date"] }); // Wed 23:35 CET: the Mac's night
    try { expect(tabbar(shell(paperRun(), dead))).not.toContain("tab-dot"); } finally { vi.useRealTimers(); }
    expect(tabbar(shell(paperRun(), {}))).not.toContain("tab-dot");
  });
  it("Paper is always in the header, on its own (the level is in the run picker); the run switcher (F5 #1915) names the run and its profile", () => {
    const html = shell(paperRun(), {});
    expect(html).toMatch(/<span class="pill"[^>]*>PAPER<\/span>/);
    expect(html).not.toContain(" · BALANCED");
    const two = render(<Shell />, { seeds: [{ key: ["runs"], data: [paperRun(), paperRun({ id: 9, label: "Replay" })] }] });
    expect(two).not.toContain("<select");
    expect(two).toMatch(/<button type="button" class="kb-runsw pf-k-default" aria-haspopup="dialog" aria-label="Run: [^"]+, kaibo default. Change run"/);
  });
  it("More lists every destination that is not a tab (Results, Settings, Help) and sign out (page map v6)", () => {
    const run = paperRun();
    const t = text(render(<More />, { ctx: { ...ctxFor(run, { runs: [run, paperRun({ id: 9, label: "Replay A" })] }),
      meters: { dayPct: -0.4, dd: 1.2, replay: false, limits: runLimits({ stop: 3, runDd: 12 }, null, 1.2) }, pickRun: () => {} } }));
    for (const w of ["Results", "Settings", "Help", "Sign out"]) expect(t, w).toContain(w);
    for (const w of ["Run & settings", "New run", "Day vs stop", "Replay A"]) expect(t, w).not.toContain(w);
  });
  it("old routes redirect: /trades -> /positions (with the id), /tape -> /activity", () => {
    expect(mainSrc).toContain('<Route path="trades" element={<Navigate to="/positions" replace />} />');
    expect(mainSrc).toContain('<Route path="tape" element={<Navigate to="/activity" replace />} />');
    expect(mainSrc).toMatch(/<Navigate to=\{`\/positions\/\$\{id\}\$\{search\}`\} replace \/>/);
  });
  it("tokens: role names exist as aliases; nothing below 13 px; only transform and opacity animate", () => {
    for (const t of ["--bg", "--text", "--accent", "--up", "--down", "--amber", "--t-cap: 13px", "--tap: 44px", "--d-base: 200ms", "--d-slow: 320ms", "--d-sheet: var(--d-slow)"])
      expect(tokens, t).toContain(t);
    const keyframes = [...css.matchAll(/@keyframes [\w-]+ \{([^@]*?)\}\s*\}?/g)].map((m) => m[1]).join(" ");
    expect(keyframes).not.toMatch(/box-shadow|background-position|width:|height:/);
    expect(css).toContain("main > * { animation: kb-in var(--d-base)");
    expect(css).toMatch(/@media \(prefers-reduced-motion: reduce\) \{\s*\*, \*::before, \*::after \{ animation: none !important; transition: none !important; \}/);
  });
  it("the sheet is a labelled modal dialog that closes on Escape, the scrim, the X and a swipe, and returns focus", () => {
    expect(sheetSrc).toContain('role="dialog" aria-modal="true" aria-labelledby={id}');
    for (const k of ['e.key === "Escape"', "onKeyDown={onKey}", 'className="sheet-scrim" onClick={onClose}', 'aria-label="Close" onClick={onClose}', "sheetRelease(", "onPointerDown={down}", "opener.current", 'e.key !== "Tab"'])
      expect(sheetSrc, k).toContain(k);
  });
});
