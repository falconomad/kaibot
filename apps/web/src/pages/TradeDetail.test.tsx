import { describe, expect, it, vi } from "vitest";
import { TradeDetailPage } from "./TradeDetail";
import { boom, glitches, hasAlert, hasStatus, render, text, zeros } from "./testkit";

vi.mock("../lib/api", () => import("./testkit-api"));

const at = { path: "/trades/7", route: "/trades/:id" };
const key = ["trade", "7"];

describe("Trade detail page states", () => {
  it("loading: the detail skeleton", () => {
    const html = render(<TradeDetailPage />, at);
    expect(hasStatus(html)).toBe(true);
    expect(zeros(html)).toEqual([]);
  });

  it("empty: an unknown trade says so and links back to all trades", () => {
    const html = render(<TradeDetailPage />, { ...at, seeds: [{ key, data: null }] });
    expect(text(html)).toContain("Trade not found.");
    expect(html).toContain('href="/positions"');
    expect(glitches(html)).toEqual([]);
  });

  it("error: a plain sentence with the server's message and a retry", () => {
    const html = render(<TradeDetailPage />, { ...at, seeds: [{ key, error: boom() }] });
    expect(hasAlert(html)).toBe(true);
    expect(text(html)).toContain("This trade couldn't load.");
    expect(text(html)).toContain("permission denied for function");
    expect(text(html)).toContain("Try again");
  });

  it("a loaded trade shows the stock's plain-words summary, or says there is none yet", () => {
    const run = { id: 1, created_at: "2026-11-02T14:00:00Z", amount_usd: 10000, status: "running", end_reason: null, peak_equity: null, kind: "paper", label: "Paper 1", level: "balanced", started_on: "2026-11-02", ended_on: null };
    const trade = { id: 7, run_id: 1, signal_id: null, strategy: "spy_late_momentum", symbol: "AAPL", entry_ts: "2026-11-17T15:00:00Z", exit_ts: null, qty: 3,
      entry_px: 200, exit_px: null, stop_px: 195, target_px: 210, risk_usd: 15, exit_reason: null, pnl_usd: null, verdict: null };
    const d = { trade, run, gate: null, room: null, fills: [] };
    const html = render(<TradeDetailPage />, { ...at, seeds: [{ key, data: d }, { key: ["stockSummary", "AAPL"], data: null }] });
    expect(text(html)).toContain("In plain words");
    expect(text(html)).toContain("No summary for AAPL yet");
    expect(glitches(html)).toEqual([]);
  });

  it("on a phone (mobile audit, 4 Dec 2026): the facts' labels keep their line and the ladder is drawn near 1:1", () => {
    const run = { id: 1, created_at: "2026-11-02T14:00:00Z", amount_usd: 10000, status: "running", end_reason: null, peak_equity: null, kind: "paper", label: "Paper 1", level: "balanced", started_on: "2026-11-02", ended_on: null };
    const trade = { id: 7, run_id: 1, signal_id: null, strategy: "trend_momentum", symbol: "JPM", entry_ts: "2026-11-17T15:00:00Z", exit_ts: "2026-11-17T17:00:00Z", qty: 6,
      entry_px: 1201.37, exit_px: 1198.95, stop_px: 1189.29, target_px: 1225.53, risk_usd: 51, exit_reason: "stop", pnl_usd: -51, verdict: null };
    const html = render(<TradeDetailPage />, { ...at, seeds: [{ key, data: { trade, run, gate: null, room: null, fills: [] } }, { key: ["stockSummary", "JPM"], data: null }] });
    // the label column is as wide as its longest label; the values take the rest and wrap
    expect(html).toContain('<span class="fact-k">Why it closed</span><span class="fact-v num"'); // tones.css: .fact-k never shrinks, .fact-v wraps
    // 260 units, at most 320 px wide: 13 px labels show at 12.8 px in a 320 px screen's card (256 px) and at most 16 px
    expect(html).toMatch(/<svg viewBox="0 0 260 210" style="width:100%;max-width:320px" role="img"/);
    // #1371: the labels' size comes from .axis (--t-cap, 13 px), not an SVG attribute
    const labels = [...html.matchAll(/<text x="(\d+)" y="[\d.]+"[^>]*class="num axis"[^>]*>([^<]*)<\/text>/g)].map((m) => [m[0], m[1], "13", m[2]]);
    expect(labels).toHaveLength(4);
    for (const [, x, size, words] of labels) {
      expect(Number(size) * (256 / 260)).toBeGreaterThanOrEqual(12);
      // the widest four-figure label fits inside the 260 units (about 0.6 em a character)
      expect(Number(x) + words.length * Number(size) * 0.6).toBeLessThanOrEqual(260);
    }
  });
});
