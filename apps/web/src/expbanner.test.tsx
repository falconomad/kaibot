// S7-8 (#1648): the experiment is said in full on Home and Rule only. Positions, Activity and Safety no longer repeat
// the row above their content; the header's PAPER pill becomes a button that opens the same sheet while a rule runs as
// an experiment, and stays a plain label otherwise.
import { describe, expect, it, vi } from "vitest";
import { Shell } from "./components/Shell";
import { loadedCtx, run } from "./a11y/fixtures";
import { render, type Seed } from "./pages/testkit";

vi.mock("./lib/api", () => import("./pages/testkit-api"));
vi.stubGlobal("localStorage", { getItem: () => null, setItem: () => {} });

const seeds = (o: unknown): Seed[] => [{ key: ["runs"], data: [run] }, { key: ["overview", 1], data: o }];
const EXP = { strategy: "trend_momentum", evidence: "failed_gate_b", experiment: true, label: "Experiment: failed the ten-year test",
  real_money: false, level: "balanced", max_exposure_pct: 60, retire_drawdown_pct: 21 };
const withBeat = (detail: Record<string, unknown>) => {
  const o = loadedCtx().overview as { heartbeat: { process: string; detail?: Record<string, unknown> }[] };
  return { ...o, heartbeat: o.heartbeat.map((h) => (h.process === "engine" ? { ...h, detail: { ...(h.detail ?? {}), ...detail } } : h)) };
};

describe("the PAPER pill (S7-8)", () => {
  it("opens the experiment's sheet while a rule runs as one, and names it for a screen reader", () => {
    const html = render(<Shell />, { seeds: seeds(withBeat({ experiments: [EXP] })) });
    expect(html).toMatch(/<button type="button" class="pill-btn" aria-haspopup="dialog"[^>]*><span class="pill">PAPER<span class="pill-exp" aria-hidden="true"> · EXP<\/span><\/span><span class="sr-only">: Experiment: failed the ten-year test<\/span><\/button>/);
  });
  it("is a plain label when no rule runs as an experiment", () => {
    const html = render(<Shell />, { seeds: seeds(withBeat({ experiments: [] })) });
    expect(html).not.toContain("pill-btn");
    expect(html).toMatch(/<span class="pill" title="Paper trading only[^"]*">PAPER<\/span>/);
  });
  it("the Home row wraps on a phone instead of being cut", async () => {
    const css = (await import("./app.css?raw")).default;
    expect(css).toContain(".home-notices .status-row:not(.exp) .status-text { white-space: nowrap;");
  });
});
