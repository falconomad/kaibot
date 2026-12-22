// @vitest-environment jsdom
// M38 F4 (#1914): the universe picker over the Custom dashboard. A refused ticker is shown with the server's reason and
// is never saved; the live count; the tabs by keyboard; the settings the save sends. The checks and the lists are
// mocked (kb_check_ticker, kb_rules, kb_ticker_lists); the profile RPCs as in custom.dom.test.tsx.
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { all, doing, mount, press, q, reducedMotionOn, settle, unmount } from "../../a11y/dom";
import type { Capabilities, ProfileDetail, SaveArgs } from "./contract";
import { capsWith, profileWith } from "./testkit-custom";
import { SP500, blocker, count, toSettings } from "./universe";

const db = vi.hoisted(() => ({
  caps: null as Capabilities | null, profile: null as ProfileDetail | null, saves: [] as SaveArgs[],
  lists: [] as { id: number; name: string; size: number; symbols: string[] }[],
}));
vi.mock("./profilesRpc", () => ({ profilesRpc: {
  capabilities: async () => db.caps,
  profile: async () => db.profile,
  trials: async () => null,
  save: async (a: SaveArgs) => { db.saves.push(a); return { ...profileWith(a.p_settings, { version: (a.p_base_version ?? 0) + 1 }), saved: true, level_change_queued: false }; },
} }));
vi.mock("../../lib/rulesRpc", () => ({ rulesRpc: { rules: async () => ({ lists: db.lists.map(({ id, name, size }) => ({ id, name, size })) }) } }));
vi.mock("../../lib/api", async () => {
  const kit = await import("../../pages/testkit-api");
  const api = {
    checkTicker: async (symbol: string) => (symbol === "BADX"
      ? { symbol, status: "refused", reason: "Not tradable on paper" }
      : { symbol, status: "accepted", reason: null, in_catalogue: true }),
    runTickerCheck: async () => null,
    tickerLists: async () => ({ max_tickers: 40, max_lists: 20, min_only: 5,
      lists: db.lists.map((l) => ({ name: l.name, updated_at: null, symbols: l.symbols.map((s) => ({ symbol: s, status: "accepted", in_catalogue: true })) })) }),
  };
  return { ...kit, api };
});

const { CustomDashboard } = await import("./CustomPage");

const text = () => (document.body.textContent ?? "").replace(/\s+/g, " ");
const byText = (sel: string, t: string | RegExp) => all(sel).find((e) => (typeof t === "string" ? e.textContent?.trim() === t : t.test(e.textContent ?? "")));
const click = (el: Element | undefined | null) => doing(() => { if (!el) throw new Error("no such element"); (el as HTMLElement).click(); });
async function type(el: HTMLInputElement, value: string) {
  await doing(() => { Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, "value")!.set!.call(el, value); el.dispatchEvent(new Event("input", { bubbles: true })); });
}
async function enter(label: string, value: string) {
  const f = all<HTMLInputElement>("input").find((i) => i.labels?.[0]?.textContent === label)!;
  await type(f, value);
  await doing(() => { f.dispatchEvent(new KeyboardEvent("keydown", { key: "Enter", bubbles: true, cancelable: true })); });
  await settle(10);
}
const tab = (name: string) => byText('[role="tab"]', name)!;
const done = () => byText("button", /^Done · /) as HTMLButtonElement;
const countNow = () => q(".cp-uni-count")!.textContent;

function wide() {
  window.matchMedia = ((query: string) => ({ matches: /prefers-reduced-motion|min-width: 761px/.test(query), media: query, onchange: null,
    addEventListener() {}, removeEventListener() {}, addListener() {}, removeListener() {}, dispatchEvent: () => false })) as typeof window.matchMedia;
}
async function openPicker() {
  db.profile = profileWith();
  await mount(<CustomDashboard />, { path: "/profiles/custom/3", route: "/profiles/custom/:id" });
  await settle(10);
  await click(byText('nav[aria-label="Groups"] button', /^Which stocks/));
  expect(q<HTMLButtonElement>(".cp-unirow")!.disabled).toBe(false);
  await click(q(".cp-unirow"));
  for (let i = 0; i < 100 && !q('[role="tablist"]'); i++) await settle(20);   // the picker's own chunk
}
const save = async () => { await click(byText("button", "Save as version 4 and test")); await settle(10); };

beforeEach(() => { reducedMotionOn(); wide(); db.caps = capsWith("all"); db.saves = []; db.lists = []; });
afterEach(async () => { await unmount(); });

describe("the universe picker", () => {
  it("opens on the S&P 500 with its live count; the tabs move with the arrow keys", async () => {
    await openPicker();
    expect(all('[role="tab"]').map((t) => t.textContent)).toEqual(["S&P 500", "Sectors", "My lists", "Pick stocks", "Exclude"]);
    expect(countNow()).toBe(`${SP500.length} stocks`);
    tab("S&P 500").focus();
    await press("ArrowRight");
    expect(tab("Sectors").getAttribute("aria-selected")).toBe("true");
    expect(document.activeElement).toBe(tab("Sectors"));
    await press("End");
    expect(tab("Exclude").getAttribute("aria-selected")).toBe("true");
  });

  it("sector bubbles and exclusions change the count, and Done then Save send them", async () => {
    await openPicker();
    await click(tab("Sectors"));
    const bub = (re: RegExp) => all<HTMLButtonElement>('[aria-label="Sectors"] button').find((x) => re.test(x.getAttribute("aria-label") ?? ""))!;
    expect(all('[aria-label="Sectors"] button[aria-pressed="true"]')).toHaveLength(11);
    await click(bub(/^Energy/));
    expect(countNow()).toBe("476 stocks");
    for (const s of ["Technology", "Communication", "Consumer discretionary", "Consumer staples", "Financials", "Industrials", "Utilities", "Real estate", "Materials"])
      await click(bub(new RegExp(`^${s},`)));
    expect(countNow()).toBe("59 stocks");    // Health care alone
    await click(bub(/^Technology/));
    expect(countNow()).toBe("135 stocks");
    await click(tab("Exclude"));
    await enter("Never buy", "aapl");
    expect(countNow()).toBe("134 stocks");
    expect(q('button[aria-label="Remove AAPL"]')).not.toBeNull();
    await click(done());
    await settle(5);
    expect(q('[data-key="universe"]')!.textContent).toContain("2 sectors minus 1");
    await save();
    expect(db.saves[0].p_settings).toEqual({ universe: "sectors", universe_sectors: ["XLV", "XLK"], universe_exclude: ["AAPL"] });
  });

  it("a refused ticker shows the server's reason, cannot be added and is never saved", async () => {
    await openPicker();
    await click(tab("Pick stocks"));
    await enter("Find a stock", "BADX");
    const bad = q('[data-symbol="BADX"]')!;
    expect(bad.textContent).toContain("Not tradable on paper");
    expect(bad.querySelector("button")).toBeNull();
    await enter("Find a stock", "NVDA");
    expect(q('[data-symbol="NVDA"]')!.textContent).not.toContain("Checking");
    await click(q('button[aria-label="Add NVDA"]'));
    expect(countNow()).toBe("1 stock");
    await click(done());
    await save();
    expect(db.saves[0].p_settings).toEqual({ universe: "picked", universe_symbols: ["NVDA"] });
  });

  it("zero stocks: Done is disabled with the reason beside it", async () => {
    await openPicker();
    await click(q('button[role="switch"][aria-label="The whole S&P 500"]'));
    expect(countNow()).toBe("0 stocks");
    expect(done().disabled).toBe(true);
    expect(document.getElementById(done().getAttribute("aria-describedby")!)!.textContent).toBe("0 stocks: pick at least one");
  });

  it("My lists: the owner's lists, or where to make one", async () => {
    await openPicker();
    await click(tab("My lists"));
    expect(text()).toContain("No lists yet. Make one under Stock lists.");
    await unmount();
    db.lists = [{ id: 5, name: "Chips", size: 12, symbols: ["NVDA", "AMD", "AVGO", "QCOM", "TXN", "INTC", "MU", "ARM", "MRVL", "ON", "NXPI", "ADI"] }];
    await openPicker();
    await click(tab("My lists"));
    await settle(10);
    await click(byText('[role="radio"]', /^Chips/));
    expect(countNow()).toBe("12 stocks");
    await click(done());
    await save();
    expect(db.saves[0].p_settings).toEqual({ universe: "list", universe_list_id: 5 });
  });

  it("offers only the ways the server offers: lists and picked stocks closed, sectors open (#1953)", async () => {
    db.caps!.fields = db.caps!.fields.map((f) => (f.key === "universe" ? { ...f, options: ["sp500", "sectors"] }
      : f.key === "universe_list_id" || f.key === "universe_symbols" ? { ...f, live: false } : f));
    await openPicker();
    expect((tab("My lists") as HTMLButtonElement).disabled).toBe(true);
    expect((tab("Pick stocks") as HTMLButtonElement).disabled).toBe(true);
    expect((tab("Sectors") as HTMLButtonElement).disabled).toBe(false);
    expect(text()).toContain("My lists and Pick stocks: arrives with the next kaibo release.");
  });

  it("is closed to the owner while the engine does not read the stocks setting", async () => {
    db.caps = capsWith(["level"]);
    db.profile = profileWith();
    await mount(<CustomDashboard />, { path: "/profiles/custom/3", route: "/profiles/custom/:id" });
    await settle(10);
    await click(byText('nav[aria-label="Groups"] button', /^Which stocks/));
    expect(q<HTMLButtonElement>(".cp-unirow")!.disabled).toBe(true);
    expect(q('[data-key="universe"]')!.textContent).toContain("arrives with the next kaibo release");
  });
});

describe("the universe state", () => {
  it("counts after the exclude list and saves only the mode's own field", () => {
    const u = { mode: "sectors" as const, sectors: ["XLE"], listId: 9, picked: ["NVDA"], exclude: ["XOM"] };
    expect(count(u, [])).toBe(20);
    expect(toSettings(u)).toEqual({ universe: "sectors", universe_sectors: ["XLE"], universe_list_id: null, universe_symbols: [], universe_exclude: ["XOM"] });
    expect(blocker({ ...u, mode: "list" }, [])).toBe("Pick one of your lists.");
    expect(blocker({ ...u, mode: "picked", picked: Array.from({ length: 51 }, (_, i) => `A${"BCDEFGHIJKLMNOPQRSTUVWXYZ"[i % 25]}${"BCDEFGHIJKLMNOPQRSTUVWXYZ"[Math.floor(i / 25)]}`) }, [])).toBe("At most 50 picked stocks.");
  });
});
