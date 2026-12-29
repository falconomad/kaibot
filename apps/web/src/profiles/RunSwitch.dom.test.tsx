// @vitest-environment jsdom
// F5 (#1915, profiles_v1.md 3.8): the header's run switcher and the badges. A badge shows only when the server reports
// a net off (or the market filter off); kaibo default and Guided never have one.
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { all, doing, mount, q, reducedMotionOn, settle, unmount } from "../a11y/dom";
import { parseBook } from "../lib/book";
import { emptyOverview, paperRun } from "../pages/testkit";
import { RAW_BOOK } from "../pages/testkit-book";
import { RunBadges } from "./RunBadges";
import { RunSwitch } from "./RunSwitch";
import { headerName, runFacts } from "./runs";
import type { ProfileKind, RunProfile } from "./types";

vi.mock("../lib/api", () => import("../pages/testkit-api"));

const rp = (run: number, kind: ProfileKind, netsOff: string[] = [], filterOff = false, level = "balanced"): RunProfile => ({ run_id: run, profile: {
  id: 40 + run, kind, name: "x", archived: false, started_version: 1, current_version: 1, pending: false,
  current: { settings: { level }, effective: {}, nets_off: netsOff, market_filter_off: filterOff } } });
/** Wait for a lazy chunk (the menu, the nets list) under a loaded machine: up to 3 s. */
const until = async (sel: string) => { for (let i = 0; i < 60 && !q(sel); i++) await settle(50); };
const page = () => (document.body.textContent ?? "").replace(/\s+/g, " ").trim();

beforeEach(() => { reducedMotionOn(); });
afterEach(async () => { await unmount(); });

describe("runFacts", () => {
  it("a run from before profiles is kaibo default with nothing off", () => {
    expect(runFacts(paperRun(), { run_id: 1, profile: null })).toMatchObject({ kind: "default", chip: "kaibo default", netsOff: [], filterOff: false });
    expect(runFacts(paperRun(), null).chip).toBe("kaibo default");
  });
  it("Guided names its level", () => {
    expect(runFacts(paperRun(), rp(1, "guided", [], false, "aggressive")).chip).toBe("Guided · Hunter");
  });
});

describe("a run whose profile could not be read (R1-WEBSITE-5)", () => {
  const failed = [{ key: ["runProfile", 1], error: new Error("statement timeout") }], run = paperRun({ id: 1, label: "Main run" });
  it("is not called kaibo default: not in the header, nor in the menu", async () => {
    expect(runFacts(run, undefined)).toMatchObject({ chip: "", netsOff: [], filterOff: false });
    await mount(<RunSwitch run={run} runs={[run, paperRun({ id: 2, status: "ended" })]} />, { seeds: failed });
    expect(q(".kb-runsw")!.textContent).toBe("Run: Main run . Change run");
    await doing(() => { q<HTMLButtonElement>(".kb-runsw")!.click(); }); await until("[data-testid='run-row']");
    expect(q("[data-testid='run-row']")!.textContent).not.toContain("kaibo default");
  });
});

describe("the run's name in the header (owner, 22 Dec 2026)", () => {
  it("leaves the amount at its end out; any other name stays whole", () => {
    expect(headerName("Paper · Hunter · $95,168")).toEqual({ short: "Paper · Hunter", rest: " · $95,168" });
    expect(headerName("Paper · Hunter · $95k").short).toBe("Paper · Hunter");
    for (const n of ["Paper 1", "Run 7", "$95k test", "$95k"]) expect(headerName(n)).toEqual({ short: n, rest: "" });
  });
  it("the button's accessible name keeps it", async () => {
    await mount(<RunSwitch run={paperRun({ id: 1, label: "Paper · Hunter · $95k" })} runs={[]} />, { seeds: [{ key: ["runProfile", 1], data: rp(1, "default") }] });
    expect(q(".kb-runsw-name")!.textContent).toBe("Paper · Hunter");
    expect(q(".kb-runsw")!.textContent).toMatch(/^Run: Paper · Hunter · \$95k/);
  });
});

describe("the badges", () => {
  it.each([["default"], ["guided"]] as const)("%s: no badge", async (kind) => {
    const run = paperRun({ id: 1 });
    await mount(<RunBadges run={run} />, { seeds: [{ key: ["runProfile", 1], data: rp(1, kind) }] });
    expect(q(".kb-badge")).toBeNull();
  });

  it("Custom with two nets off: the badge counts them and opens the list with what each risks", async () => {
    const run = paperRun({ id: 1, label: "Custom test" });
    await mount(<RunBadges run={run} />, { seeds: [{ key: ["runProfile", 1], data: rp(1, "custom", ["net_failsafe_stops", "net_auto_halts"]) },
      { key: ["profileEvents", 41], data: [] }] });
    const b = q<HTMLButtonElement>("button.kb-badge.wn")!;
    expect(b.textContent).toBe("Safety nets off · 2");
    await doing(() => { b.click(); });
    await until('[role="dialog"] .kb-netsoff');
    const sheet = q('[role="dialog"]')!;
    expect(sheet.textContent).toContain("Safety nets off on Custom test");
    expect(sheet.textContent).toContain("Emergency stops");
    expect(sheet.textContent).toContain("Automatic halts");
    expect(sheet.textContent).toContain("A rule with stop orders would have nothing under its stocks while kaibo is quiet.");
  });

  it("Flexible with the filter off: Market filter off, no nets badge", async () => {
    const run = paperRun({ id: 1 });
    await mount(<RunBadges run={run} />, { seeds: [{ key: ["runProfile", 1], data: rp(1, "flexible", [], true) }] });
    expect(all(".kb-badge").map((b) => b.textContent)).toEqual(["Market filter off"]);
  });
});

const OV = emptyOverview(paperRun({ id: 1 })), BOOK = parseBook(RAW_BOOK, 1);
describe("the switcher", () => {
  it("names the run and its profile; the menu lists the paper runs with chip, Main, badge, and Add a profile", async () => {
    const main = paperRun({ id: 1, label: "Main run" }), custom = paperRun({ id: 2, label: "Custom test" });
    await mount(<RunSwitch run={main} runs={[main, custom]} pickRun={() => {}} overview={OV} />, { seeds: [
      { key: ["book", 1], data: BOOK }, { key: ["runProfile", 1], data: rp(1, "default") }, { key: ["runProfile", 2], data: rp(2, "custom", ["net_auto_halts"]) }] });
    const btn = q<HTMLButtonElement>("button.kb-runsw")!;
    expect(btn.hasAttribute("aria-label")).toBe(false); // its name is its text
    expect(btn.textContent).toBe("Run: Main run kaibo default. Change run");
    await doing(() => { btn.click(); });
    await until("[data-testid='run-row']");
    const t = page();
    expect(t).toContain("Your paper runs");
    const rows = all("[data-testid='run-row']");
    expect(rows.map((r) => r.querySelector("b")!.textContent)).toEqual(["Main run", "Custom test"]);
    expect(rows[0].getAttribute("aria-pressed")).toBe("true");
    expect(rows[1].textContent).toContain("Custom");
    expect(rows[1].textContent).toContain("Safety nets off · 1");
    expect(rows[0].querySelector(".kb-badge")).toBeNull();
    expect(rows[0].textContent).toMatch(/[+−]\$[\d,.]+ (today|on \w{3} \d+ \w{3})/);
    expect(all<HTMLButtonElement>("button").some((b) => b.textContent === "Add a profile")).toBe(true);
  });

  it("while the Custom wizard is open the pill reads Custom · new in the Custom hue", async () => {
    const main = paperRun({ id: 1, label: "Main run" });
    await mount(<RunSwitch run={main} runs={[main]} />, { path: "/profiles/custom", route: "/profiles/custom", seeds: [{ key: ["runProfile", 1], data: rp(1, "default") }] });
    const btn = q<HTMLButtonElement>("button.kb-runsw")!;
    expect(btn.className).toContain("pf-k-custom");
    expect(btn.querySelector(".kb-runsw-chip")!.textContent).toBe("Custom · new");
  });
});
