// @vitest-environment jsdom
// F5 (#1915) with the side-run API of #1910: every side-run result shows "Side run: simulated, not sent to Alpaca" AND
// the app's own "simulated, not tested" (the server's answer does not carry the latter); side runs are "coming soon"
// until capabilities.side_runs; making one the main run needs the typed words "replace main run".
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { all, doing, mount, q, reducedMotionOn, settle, unmount } from "../a11y/dom";
import { paperRun } from "../pages/testkit";
import { RunSwitch } from "./RunSwitch";
import { SideRunPage } from "./SideRunPage";
import { useSideRun } from "./useSideRun";
import type { Capabilities, SideRun, SideRunResults } from "./types";

const rec = vi.hoisted(() => ({ stop: vi.fn(async (..._a: unknown[]) => ({ id: 5, status: "stopped" })), promote: vi.fn(async (..._a: unknown[]) => ({ new_run: { queued: true }, side_run: {} })) }));
vi.mock("../lib/api", () => import("../pages/testkit-api"));
vi.mock("./rpc", async (orig) => {
  const real = await orig<typeof import("./rpc")>();
  const never = () => new Promise<never>(() => {});
  return { ...real, profilesRpc: new Proxy({}, { get: (_t, k) => (k === "sidePromote" ? rec.promote : k === "sideStop" ? rec.stop : never) }) };
});

const caps = (side: boolean): Capabilities => ({ version: 1, kinds: [], fields: [], always_on: [], side_runs: side });
const side = (o: Partial<SideRun> = {}): SideRun => ({ id: 5, role: "side", simulated: true, label: "Side run: simulated, not sent to Alpaca", status: "active",
  end_reason: null, amount_usd: 5000, created_at: "2026-12-21T20:00:00Z", finished_at: null,
  profile: { id: 8, kind: "guided", name: "Hunter try", started_version: 1, current_version: 1 }, level: "aggressive", nets_off: [], market_filter_off: false,
  not_tested: false, last_session: "2026-12-21", equity: 5021.4, day_change_pct: 0.4, total_change_pct: 0.43, positions: 2, note: null, note_at: null, ...o });
const page = () => (document.body.textContent ?? "").replace(/\s+/g, " ").trim();
const until = async (sel: string) => { for (let i = 0; i < 60 && !q(sel); i++) await settle(50); };
const main = paperRun({ id: 1, label: "Main run" });
const BOTH = /Side run: simulated, not sent to Alpaca · simulated, not tested/;

beforeEach(() => { reducedMotionOn(); rec.promote.mockClear(); rec.stop.mockClear(); });
afterEach(async () => { await unmount(); });

async function openMenu(seeds: { key: unknown[]; data: unknown }[]) {
  await mount(<RunSwitch run={main} runs={[main]} />, { seeds: [{ key: ["runProfile", 1], data: { run_id: 1, profile: null } }, ...seeds] as never });
  await doing(() => { q<HTMLButtonElement>("button.kb-runsw")!.click(); });
  await until("[data-testid='run-row']");
}

describe("side runs in the switcher", () => {
  it("not live: no side rows, 'coming soon'", async () => {
    await openMenu([{ key: ["profileCaps"], data: caps(false) }]);
    expect(page()).toContain("Side runs, simulated each evening next to your main run: coming soon.");
    expect(all("[data-testid='run-row']")).toHaveLength(1);
  });

  it("the evening job idle for a week (side_runs false again): side runs that exist are still shown, never 'coming soon'", async () => {
    await openMenu([{ key: ["profileCaps"], data: caps(false) }, { key: ["sideRuns"], data: [side()] }]);
    expect(all("[data-testid='run-row']")).toHaveLength(2);
    expect(page()).toContain("The evening simulation has not run for a week.");
    expect(page()).not.toContain("coming soon");
  });

  it("live: the group says simulated and not tested once, a reader hears both phrases on each row; the day of the first numbers", async () => {
    await openMenu([{ key: ["profileCaps"], data: caps(true) },
      { key: ["sideRuns"], data: [side(), side({ id: 6, last_session: null, created_at: new Date().toISOString(), profile: { id: 9, kind: "custom", name: "Custom test", started_version: 1, current_version: 1 }, nets_off: ["net_auto_halts"] }),
        side({ id: 7, status: "stopped" })] }]);
    const rows = all("[data-testid='run-row']");
    expect(rows).toHaveLength(3); // the stopped one is not listed
    for (const r of rows.slice(1)) expect(r.textContent).toMatch(BOTH);
    expect(rows[1].textContent).toContain("Guided · Hunter");
    expect(all(".rm-head").map((h) => h.textContent)).toEqual(["Main run · trades on the Alpaca paper account", "Side runs · simulated each evening, not tested"]);
    expect(rows[0].textContent).toContain("Shown");
    expect(rows.slice(1).some((x) => /Shown/.test(x.textContent ?? ""))).toBe(false);
    expect(rows[2].textContent).toMatch(/First numbers after (Mon|Tue|Wed|Thu|Fri) \d+ [A-Z][a-z]{2}/);
    expect(rows[2].textContent).toContain("Safety nets off · 1");
    expect(page()).not.toContain("coming soon");
  });
});

describe("the side-run page", () => {
  const results = (o: Partial<SideRun> = {}): SideRunResults => ({ label: "Side run: simulated, not sent to Alpaca", run: side(o),
    days: [{ session: "2026-12-21", profile_version: 1, start_equity: 5000, close_equity: 5021.4, cash: 3000, exposure: 0.4, costs: 1, positions: 2 }],
    positions: [{ symbol: "NVDA", qty: 3, avg_cost: 180, mark: 182, value: 546, since: "2026-12-21" }], ledger: [] });
  const open = async (r: SideRunResults) => {
    await mount(<SideRunPage />, { path: "/side/5", route: "/side/:id", seeds: [{ key: ["sideRun", 5], data: r }, { key: ["runs"], data: [main] }] });
    await settle();
  };

  it("every figure block carries both phrases, even when the server's label omits the second", async () => {
    await open(results());
    expect(q("#side-pot-h")!.textContent).toMatch(BOTH);
    expect(q(".kb-badge.sim")!.textContent).toBe("Simulated, not tested");
    expect(page()).toContain("Not sent to Alpaca. Played each evening at the closing price");
    expect(page()).toContain("Holding 11 evening simulated");
    expect(page()).toContain("NVDA · since");
    expect(page()).toContain("+0.4% on");
    await doing(() => { all<HTMLButtonElement>("button").find((b) => /^Not sent to Alpaca/.test(b.textContent ?? ""))!.click(); });
    await settle(50);
    expect(q('[role="dialog"]')!.textContent).toMatch(BOTH);
    expect(q('[role="dialog"]')!.textContent).toContain("Daily loss cap: a side run sees opening and closing prices only, so some buys may differ from the main run (marked in its orders).");
  });

  it("Make it the main run needs the typed words replace main run", async () => {
    await open(results());
    await doing(() => { all<HTMLButtonElement>("button").find((b) => b.textContent === "Make it the main run…")!.click(); });
    await settle(50);
    const go = () => all<HTMLButtonElement>("button").find((b) => b.textContent === "Replace the main run")!;
    expect(go().disabled).toBe(true);
    const input = q<HTMLInputElement>("#side-promote")!;
    const type = async (v: string) => doing(() => {
      Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, "value")!.set!.call(input, v);
      input.dispatchEvent(new Event("input", { bubbles: true }));
    });
    await type("replace main");
    expect(go().disabled).toBe(true);
    expect(page()).toContain("Type the three words replace main run");
    await type(" Replace main run ");
    expect(go().disabled).toBe(false);
    await doing(() => { go().click(); });
    await settle();
    expect(rec.promote).toHaveBeenCalledTimes(1);
    expect(rec.promote.mock.calls[0][0]).toBe(5);
    expect(rec.promote.mock.calls[0][2]).toBe("replace main run");
    expect(rec.promote.mock.calls[0][3]).toBe(main.id);
  });

  it("no main run is in progress: it says what starts, and nothing of a main run that is sold (R1-WEBSITE-3)", async () => {
    await mount(<SideRunPage />, { path: "/side/5", route: "/side/:id", seeds: [{ key: ["sideRun", 5], data: results() }, { key: ["runs"], data: [paperRun({ status: "ended" })] }] }); await settle();
    await doing(() => { all<HTMLButtonElement>("button").find((b) => b.textContent === "Make it the main run…")!.click(); }); await settle(50);
    const said = q('[role="dialog"]')!.textContent!;
    expect(said).toContain("This starts Hunter try as your main run. It trades on the Alpaca paper account with $5,000.00. The side run stops.");
    expect(said).not.toMatch(/sells|replaces|Keep my main run|Replace the main run/);
    const input = q<HTMLInputElement>("#side-promote")!;
    await doing(() => { Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, "value")!.set!.call(input, "replace main run"); input.dispatchEvent(new Event("input", { bubbles: true })); });
    await doing(() => { all<HTMLButtonElement>("button").find((b) => b.textContent === "Make it the main run")!.click(); }); await settle();
    expect(rec.promote.mock.calls[0].slice(2)).toEqual(["replace main run", "none"]);
  });

  it("while it is being sent it can't be kept or closed, and a refusal is shown (round 10)", async () => {
    let refuse = (_e: unknown) => {};
    rec.promote.mockImplementationOnce(() => new Promise<never>((_ok, no) => { refuse = no; }));
    await open(results());
    const press = (name: string) => doing(() => { all<HTMLButtonElement>("button").find((b) => b.textContent?.startsWith(name))!.click(); });
    await press("Make it the main run"); await settle(50);
    await doing(() => {
      const input = q<HTMLInputElement>("#side-promote")!;
      Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, "value")!.set!.call(input, "replace main run");
      input.dispatchEvent(new Event("input", { bubbles: true }));
    });
    await press("Replace the main run"); await settle();
    expect(all<HTMLButtonElement>("button").find((b) => b.textContent === "Keep my main run")!.disabled).toBe(true);
    // the pressed button keeps the focus (aria-disabled, never disabled), and a second press sends nothing
    const sending = all<HTMLButtonElement>("button").find((b) => b.getAttribute("aria-disabled") === "true")!;
    expect([sending.disabled, sending.className]).toEqual([false, "destructive"]);
    await doing(() => { sending.click(); }); expect(rec.promote).toHaveBeenCalledTimes(1);
    await doing(() => { document.dispatchEvent(new KeyboardEvent("keydown", { key: "Escape", bubbles: true })); }); await settle(50);
    expect(q('[role="dialog"]')).not.toBeNull();
    await doing(() => refuse(Object.assign(new Error("this side run is over"), { code: "55000" }))); await settle(50);
    expect(q('[role="dialog"] [role="alert"]')?.textContent).toMatch(/^Not done/);
  });
});

describe("the side run made the main one, and the owner is elsewhere by then", () => {
  it.each([[true, 0], [false, 1]])("page left: %s", async (left, times) => {
    let done = () => {}; const promoted = vi.fn();
    rec.promote.mockImplementationOnce(() => new Promise((ok) => { done = () => ok({ new_run: { queued: true }, side_run: {} }); }));
    let x!: ReturnType<typeof useSideRun>;
    const Use = () => { x = useSideRun(5, promoted); return null; };
    await mount(<Use />, { seeds: [{ key: ["sideRun", 5], data: { label: "x", run: side(), days: [], positions: [], ledger: [] } }, { key: ["runs"], data: [main] }] as never });
    await doing(() => { x.promote.mutate(); }); await settle();
    if (left) await unmount();
    await doing(() => done()); await settle(20);
    expect(promoted).toHaveBeenCalledTimes(times);
  });
});

describe("stopping a side run asks first", () => {
  it("the button only asks; Keep it running sends nothing; the second button stops it", async () => {
    const res = { label: "x", run: side(), days: [], positions: [], ledger: [] } as unknown as SideRunResults;
    await mount(<SideRunPage />, { path: "/runs/side/5", route: "/runs/side/:id", seeds: [{ key: ["sideRun", 5], data: res }] as never });
    const press = (name: string) => doing(() => { all<HTMLButtonElement>("button").find((b) => b.textContent?.startsWith(name))!.click(); });
    await press("Stop this side run");
    await settle();
    expect(q('[role="dialog"]')!.textContent).toContain("It plays no more evenings, and this cannot be undone.");
    expect(document.activeElement?.textContent).toBe("Keep it running");
    await press("Keep it running");
    await settle(400);
    expect(rec.stop).not.toHaveBeenCalled();
    await press("Stop this side run");
    await press("Stop the side run");
    await settle();
    expect(rec.stop).toHaveBeenCalledTimes(1);
    expect(rec.stop).toHaveBeenCalledWith(5);
  });
  it("while it is sent and after a refusal the pressed button keeps the focus", async () => {
    let refuse = (_e: unknown) => {};
    rec.stop.mockImplementationOnce(() => new Promise<never>((_ok, no) => { refuse = no; }));
    const res = { label: "x", run: side(), days: [], positions: [], ledger: [] } as unknown as SideRunResults;
    await mount(<SideRunPage />, { path: "/runs/side/5", route: "/runs/side/:id", seeds: [{ key: ["sideRun", 5], data: res }] as never });
    const find = (name: string) => all<HTMLButtonElement>("button").find((b) => b.textContent?.startsWith(name))!;
    await doing(() => find("Stop this side run").click()); await settle();
    const go = find("Stop the side run");
    await doing(() => { go.focus(); go.click(); }); await settle();
    expect([go.textContent, go.disabled, go.getAttribute("aria-disabled")]).toEqual(["Stopping…", false, "true"]);
    await doing(() => go.click()); expect(rec.stop).toHaveBeenCalledTimes(1);
    await doing(() => refuse(Object.assign(new Error("this side run is over"), { code: "55000" }))); await settle(50);
    expect(document.activeElement).toBe(go);
  });
});

describe("a side run whose answer was lost", () => {
  const res = { label: "x", run: side(), days: [], positions: [], ledger: [] } as unknown as SideRunResults;
  const stopIt = async () => {
    await mount(<SideRunPage />, { path: "/runs/side/5", route: "/runs/side/:id", seeds: [{ key: ["sideRun", 5], data: res }] as never });
    await settle();
    for (const name of ["Stop this side run…", "Stop the side run"]) { await doing(() => { all<HTMLButtonElement>("button").find((b) => b.textContent?.startsWith(name.replace("…", "")))!.click(); }); await settle(50); }
  };
  it("may be stopped already; a refusal is still \"not stopped\"", async () => {
    rec.stop.mockRejectedValueOnce({ message: "TypeError: Failed to fetch", code: "" });
    await stopIt();
    expect(page()).toContain("No answer came, and it may have arrived"); expect(page()).not.toContain("Not stopped");
    await unmount();
    rec.stop.mockRejectedValueOnce({ message: "this side run is over", code: "55000" });
    await stopIt();
    expect(page()).toContain("Not stopped: this side run is over.");
  });
});
