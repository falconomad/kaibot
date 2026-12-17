// #359 / #1600 (page_map_v6.md section 2): the More page renders, lists Results, Settings and Help and Sign out,
// and every link points at a route the app has.
import { describe, expect, it, vi } from "vitest";
import { ROUTE_LOADERS } from "../routes";
import { More } from "./More";
import { ctxFor, glitches, paperRun, render, replayRun, text } from "./testkit";

vi.mock("../lib/api", () => import("./testkit-api"));

const links = (html: string) => [...html.matchAll(/<a\b[^>]*\shref="([^"]+)"/g)].map((m) => m[1]);

describe("More page", () => {
  it("lists Results, Settings and Help, the paper note and sign out; Rule is in the Rules tab (owner, 17 Dec 2026)", () => {
    const html = render(<More />);
    const t = text(html);
    expect(t.match(/Results|Rule|Settings|Help/g)?.slice(0, 3)).toEqual(["Results", "Settings", "Help"]);
    expect(t).not.toMatch(/\bRule\b/);
    expect(t).toContain("Paper trading only");
    expect(t).toContain("Sign out");
    expect(glitches(html)).toEqual([]);
  });

  it("every link points at an existing route", () => {
    const hrefs = links(render(<More />));
    expect(hrefs).toHaveLength(3);
    for (const to of hrefs) expect(Object.keys(ROUTE_LOADERS), to).toContain(to);
  });

  it("no meters, no run picker and no New run: those moved to Home, Safety and Settings › Runs", () => {
    const a = paperRun(), b = replayRun();
    const html = render(<More />, { ctx: ctxFor(a, { runs: [a, b], meters: { dayPct: -0.4, dd: 1.2, replay: false }, pickRun: () => {} }) });
    expect(html).not.toMatch(/<select|more-meters|Day vs stop|New run|href="\/start"/);
  });
});
