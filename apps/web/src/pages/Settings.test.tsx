import { describe, expect, it, vi } from "vitest";
import { Settings } from "./Settings";
import { boom, ctxFor, emptyOverview, glitches, hasAlert, hasStatus, paperRun, render, replayRun, text } from "./testkit";

vi.mock("../lib/api", () => import("./testkit-api"));

// Settings has no query of its own: the run list comes from the shell, and the run controls need the shell's overview.
const run = paperRun();

describe("#1319 start over on Settings", () => {
  it("a plain row, not the page's primary button; with a run in progress it says it sells and ends it", () => {
    const html = render(<Settings />, { ctx: ctxFor(run) });
    expect(html).not.toMatch(/<button class="primary">New run<\/button>/);
    expect(html).toMatch(/<a class="more-row startover-row" href="\/start"/);
    expect(text(html)).toContain("Start over… Sells every stock of the run in progress and ends it, then starts a new run");
  });
  it("with no run in progress it is a plain way to start a new run", () => {
    const ended = paperRun({ status: "ended" });
    expect(text(render(<Settings />, { ctx: ctxFor(ended) }))).toContain("Start a new run… A new amount and level");
  });
});

describe("Run & settings page states", () => {
  it("loading: the run is shown, and the controls have a placeholder until the overview arrives", () => {
    const html = render(<Settings />, { ctx: ctxFor(run, { overview: undefined }) });
    expect(hasStatus(html)).toBe(true);
    expect(text(html)).toContain("This run");
    expect(text(html)).not.toContain("Pause entries");
  });

  it("empty: a fresh run with no level change and no other runs", () => {
    const html = render(<Settings />, { ctx: ctxFor(paperRun({ level: null, started_on: null })) });
    const t = text(html);
    expect(t).toContain("Scheduled change none");
    expect(t).toContain("Started / ended — / —");
    expect(t).toContain("Pause entries");
    expect(hasStatus(html)).toBe(false);
    expect(glitches(html)).toEqual([]);
  });

  it("empty: a replay has no controls and says it is read-only", () => {
    const r = replayRun();
    const html = render(<Settings />, { ctx: ctxFor(r) });
    expect(text(html)).toContain("read-only");
    expect(text(html)).not.toContain("Pause entries");
    expect(hasStatus(html)).toBe(false);
  });

  it("error: the overview failed, so the controls say they couldn't load instead of disappearing", () => {
    const html = render(<Settings />, { ctx: ctxFor(run, { overview: undefined, overviewError: boom() }) });
    expect(hasAlert(html)).toBe(true);
    expect(text(html)).toContain("The run controls couldn't load.");
    expect(text(html)).toContain("Try again");
    expect(text(html)).toContain("All runs");
  });

  it("phones (mobile audit, 4 Dec 2026): the levels' last column keeps 16em, so its rows stay short", async () => {
    const css = (await import("../app.css?raw")).default;
    const html = render(<Settings />, { ctx: ctxFor(run) });
    expect(html.match(/<td class="muted lv-strat">/g)).toHaveLength(3); // the retired day rules' table (W4-05)
    expect(css).toMatch(/@media \(max-width: 760px\) \{[^@]*table\.list td\.lv-strat \{ min-width: 16em; \}/);
  });

  it("W4-05 (#1188): the levels are the live book's limits; the engine's figures win for this run; no 'no overnight holds'", () => {
    const r = paperRun({ level: "aggressive" });
    const beat = { process: "engine", ts: new Date().toISOString(), detail: { multi_day: { book: "open", rules: {},
      book_line: { run_id: r.id, equity: 93184.17, peak: 96299.46, drawdown_pct: 3.23, end_pct: 27, ended: false } } } } as never;
    const t = text(render(<Settings />, { ctx: ctxFor(r, { overview: { ...emptyOverview(r), heartbeat: [beat] } }) }));
    expect(t).not.toContain("No level uses shorts, leverage or overnight holds");
    expect(t).toContain("holds them overnight, for weeks");
    expect(t).toMatch(/Hunter · current 100% 20% 30 40% −3% −27% from peak/);
    expect(t).toMatch(/Steady 30% 10% 30 40% −0\.75% −13% from peak/);
    expect(t).toContain("This run now: 3.2% below its peak, ends at 27%");
    expect(t).toContain("Retired day rules");
    expect(t).toContain("They do not limit the book above.");
  });
});
