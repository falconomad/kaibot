import { describe, expect, it, vi } from "vitest";
import { Settings, runSentence } from "./Settings";
import { boom, ctxFor, emptyOverview, glitches, hasStatus, paperRun, render, replayRun, text } from "./testkit";
import type { RunCtx } from "../components/Shell";
import type { Seed } from "./testkit";

vi.mock("../lib/api", () => import("./testkit-api"));

// Settings has no query of its own: the run list comes from the shell, and the run controls need the shell's overview.
const run = paperRun();
/** S7-26 (#1659): Settings is a list; each section is its own short page at /settings?s=<id>. */
const at = (s: string | null, ctx: RunCtx = ctxFor(run), seeds: Seed[] = []) => render(<Settings />, { ctx, seeds, path: s ? `/settings?s=${s}` : "/settings", route: "/settings" });

describe("Settings: one page of groups, and each group at its own address (S7-26 #1659)", () => {
  it("one page of groups (approved 22 Dec): each with its cards, the devices and the levels as rows to their own page; no table", () => {
    const html = at(null);
    expect(html).toContain('<h1 class="page-title">Settings</h1>');
    expect([...html.matchAll(/<h2>([^<]+)<\/h2>/g)].map((m) => m[1])).toEqual(["Appearance", "Runs and profiles", "People", "Account"]);
    expect([...html.matchAll(/href="\/settings\?s=(\w+)"/g)].map((m) => m[1])).toEqual(["device", "levels"]);
    const t = text(html);
    for (const w of ["Theme", "Reduce motion", "Devices and notifications", "This run", "1 run", "Start a new paper run", "Invite someone", "Two-factor sign-in", "Signed in as the owner", "Sign out"]) expect(t, w).toContain(w);
    expect(html).not.toContain("<table");
  });
  it("a section has a way back, its own title and only its cards", () => {
    const html = at("runs");
    expect(html).toMatch(/<a class="bk" aria-label="Back to Settings" href="\/settings"/);
    expect(html).toContain('<h1 class="page-title">Runs and profiles</h1>');
    expect(text(html)).toContain("This run");
    expect(text(html)).not.toContain("The levels");
    expect(html).not.toContain("<table");
  });
  it("an unknown section shows the list", () => {
    expect(at("nope")).toContain('<h1 class="page-title">Settings</h1>');
  });
});

describe("#1319 start over on Settings › Runs", () => {
  it("a plain row, not the page's primary button; with a run in progress it says it sells and ends it", () => {
    const html = at("runs");
    expect(html).not.toMatch(/<button class="primary">New run<\/button>/);
    expect(html).toMatch(/<a class="lc-row"[^>]* href="\/start"[^>]*><span class="lc-chip tn-red"/);
    expect(text(html)).toContain("Start a new paper run Pick a profile. As your main run it sells every stock of the run in progress and ends it");
  });
  it("with no run in progress it is a plain way to start a new run", () => {
    const ended = paperRun({ status: "ended" });
    expect(text(at("runs", ctxFor(ended)))).toContain("Start a new paper run Pick a profile: kaibo default, Guided, Flexible or Custom");
  });
});

describe("Settings › Runs states", () => {
  it("loading: the run is shown; the controls are on Safety now (page map v5), so nothing waits here", () => {
    const html = at("runs", ctxFor(run, { overview: undefined }));
    expect(text(html)).toContain("This run");
    expect(text(html)).not.toContain("Pause entries");
    expect(html).toContain('href="/safety"');
  });

  it("empty: a fresh run with no level change and no other runs", () => {
    const html = at("runs", ctxFor(paperRun({ level: null, started_on: null })));
    const t = text(html);
    // #1335 a: two sentences, not a record card
    expect(t).toContain("This run starts at the next open with $10,000.00. It waits for the next open; no level change is scheduled.");
    expect(t).not.toContain("Scheduled change");
    expect(t).not.toContain("Pause entries");
    expect(hasStatus(html)).toBe(false);
    expect(glitches(html)).toEqual([]);
  });

  it("empty: a replay has no controls and says it is read-only", () => {
    const html = at("runs", ctxFor(replayRun()));
    expect(text(html)).toContain("read-only");
    expect(text(html)).not.toContain("Pause entries");
    expect(hasStatus(html)).toBe(false);
  });

  it("error: the overview failed; Settings still shows its sections (the controls' error is on Safety)", () => {
    const html = at("runs", ctxFor(run, { overview: undefined, overviewError: boom() }));
    expect(html).toContain('aria-label="All runs"');
    expect(text(html)).not.toContain("The run controls couldn't load.");
  });

  it("S7-26: all runs are stacked rows (name, kind and status, dates, amount), the run shown marked", () => {
    const a = paperRun({ id: 1, label: "Paper · Hunter", started_on: "2026-11-16" }), b = paperRun({ id: 2, label: "Old", status: "ended", started_on: "2026-11-02", ended_on: "2026-11-13" });
    const html = at("runs", { ...ctxFor(a, { runs: [a, b] }), pickRun: () => {} }, [{ key: ["runProfile", 2], data: null }, { key: ["runProfile", 1], error: new Error("timeout") }]);
    expect(html).toMatch(/<ul class="lc" aria-label="All runs">/);
    const t = text(html);
    expect(t).toMatch(/Paper · Hunter running/); // its profile could not be read: none is named (R1-WEBSITE-5)
    expect(t).toMatch(/Old kaibo default · ended · read-only Mon 2 Nov to Fri 13 Nov · \$10,000\.00/);
    expect(html.match(/aria-pressed="(true|false)"/g)).toEqual(['aria-pressed="true"', 'aria-pressed="false"']); // a tap shows a run
    expect(t.match(/Shown/g)).toHaveLength(1);
  });
});

describe("Settings › Levels", () => {
  it("W4-05 (#1188): the levels are the live book's limits; the engine's figures win for this run; no 'no overnight holds'", () => {
    const r = paperRun({ level: "aggressive" });
    const beat = { process: "engine", ts: new Date().toISOString(), detail: { multi_day: { book: "open", rules: {},
      book_line: { run_id: r.id, equity: 93184.17, peak: 96299.46, drawdown_pct: 3.23, end_pct: 27, ended: false } } } } as never;
    const html = at("levels", ctxFor(r, { overview: { ...emptyOverview(r), heartbeat: [beat] } }));
    const t = text(html);
    expect(t).not.toContain("No level uses shorts, leverage or overnight holds");
    expect(t).toContain("holds them overnight, for weeks");
    expect(t).toMatch(/Hunter · current Most invested 100% Most in one stock 20% Stocks 30 One sector 40% Ends at 27% below peak/);
    expect(t).toMatch(/Steady Most invested 30% Most in one stock 10% Stocks 30 One sector 40% Ends at 13% below peak/);
    expect(t).toContain("This run now: 3.2% below its peak, ends at 27%");
    // #1602 (owner, 17 Dec 2026): the retired day rules' table is gone
    expect(t).not.toContain("Retired day rules");
    expect(html).not.toContain("<table");
  });
});

describe("runSentence", () => {
  it("this run as a sentence", () => {
    expect(runSentence(paperRun({ started_on: "2026-11-16", amount_usd: 95000 }), "aggressive")).toMatch(/^This run started on .*16.* with \$95,000(\.00)? at Hunter\.$/);
  });
});
