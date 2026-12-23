// @vitest-environment jsdom
// Owner, 14 Dec 2026: themes and lists back in the Rule area. Mounted in jsdom against a store of saved lists:
// - the builder's field 1 offers "A theme"; picked themes show their stocks, run through the ticker check, and
//   "Save as a list" saves only the accepted ones as "Theme: ..." and uses that list as the rule's universe (list_id);
// - the saved theme list then opens in Stock lists (/rule/lists?list=...) like any list, editable;
// - Stock lists says that a list only picks which stocks a rule may buy, and does not carry the retired page's note;
// - a theme never overwrites a saved list of the same name.
import { act } from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { mount, reducedMotionOn, unmount } from "./a11y/dom";
import { ctxFor, paperRun } from "./pages/testkit";
import { RuleScreen } from "./pages/RuleScreen";
import { StockLists } from "./pages/StockLists";
import { freeName, themeBlocker, themeListName, themeUnion } from "./lib/themelists";
import { LIST_MIN } from "./lib/rules";

const THEMES = {
  chips: { label: "AI chips", symbols: ["NVDA", "AMD", "AVGO", "QCOM", "TXN", "INTC", "MU", "ARM", "BADX"] },
  cloud: { label: "Cloud", symbols: ["MSFT", "AMZN", "GOOGL", "ORCL", "CRM", "NOW", "SNOW", "DDOG", "NET", "MDB", "ZS", "NVDA"] },
  banks: { label: "Banks", symbols: ["JPM", "BAC"] },
};

const db = vi.hoisted(() => ({
  lists: [] as { id: number; name: string; symbols: { symbol: string; status: string; in_catalogue?: boolean }[]; updated_at: string }[],
  saves: [] as { name: string; symbols: string[] }[], rules: [] as Record<string, unknown>[], ruleSaves: [] as Record<string, unknown>[],
}));
vi.mock("./lib/api", async () => {
  const kit = await import("./pages/testkit-api");
  const never = () => new Promise<never>(() => {});
  const api = {
    getConfig: async () => ({ themes: THEMES }),
    tickerLists: async () => ({ max_tickers: 40, max_lists: 20, min_only: 5, lists: db.lists.map(({ id: _id, ...l }) => l) }),
    checkTicker: async (symbol: string) => (symbol === "BADX"
      ? { symbol, status: "refused", reason: "not tradable at the broker" }
      : { symbol, status: "accepted", reason: null, in_catalogue: true }),
    runTickerCheck: async () => null,
    saveTickerList: async (name: string, symbols: string[]) => {
      db.saves.push({ name, symbols });
      const old = db.lists.find((l) => l.name === name);
      const row = { id: old?.id ?? 100 + db.lists.length, name, updated_at: `t${db.saves.length}`,
        symbols: symbols.map((s) => ({ symbol: s, status: "accepted", in_catalogue: true })) };
      db.lists = [...db.lists.filter((l) => l.name !== name), row];
      return { ok: true, name, symbols };
    },
    deleteTickerList: never,
    historyStatus: async () => null,
  };
  return { ...kit, api: new Proxy(api, { get: (t, k) => (k in t ? t[k as keyof typeof t] : never) }) };
});
vi.mock("./lib/rulesRpc", () => ({ rulesRpc: {
  rules: async () => ({ budget: { limit: 3, used: 0, left: 3 }, rules: db.rules, lists: db.lists.map((l) => ({ id: l.id, name: l.name, size: l.symbols.length })) }),
  rule: async (id: string) => ({ rule: db.rules.find((r) => r.id === id) ?? null, plan_text: "# Plan", result: null }),
  saveRule: async (id: string | null, rule: Record<string, unknown>) => {
    db.ruleSaves.push(rule);
    const r = { id: id ?? "9", name: rule.name, fields: rule, state: "draft", plan_sha256: "b".repeat(64), can_freeze: false, plan_text: "# Plan" };
    db.rules = [...db.rules.filter((x) => x.id !== r.id), r];
    return r;
  },
  freezeRule: async () => null, retireRule: async () => null,
} }));

const ctx = ctxFor(paperRun({ level: "balanced" }));
const page = () => (document.body.textContent ?? "").replace(/\s+/g, " ");
const byLabel = (role: string, name: string) => [...document.querySelectorAll<HTMLElement>(`[role="${role}"]`)].find((b) => b.getAttribute("aria-label") === name);
const button = (text: string | RegExp) => [...document.querySelectorAll("button")].find((b) => (typeof text === "string" ? b.textContent?.trim() === text : text.test(b.textContent ?? "")));
const tile = (label: string) => [...document.querySelectorAll<HTMLButtonElement>("button[aria-pressed]")].find((b) => b.textContent?.includes(label));
const settle = (ms = 0) => act(async () => { await new Promise((r) => setTimeout(r, ms)); });
const click = (el: HTMLElement | undefined) => act(async () => { if (!el) throw new Error("not found"); el.click(); });

beforeEach(() => { db.lists = []; db.saves = []; db.rules = []; db.ruleSaves = []; reducedMotionOn(); localStorage.clear(); });
afterEach(async () => { await unmount(); });

describe("themes as lists (lib)", () => {
  it("joins the chosen themes' stocks once, in order", () => {
    expect(themeUnion(THEMES, ["chips", "cloud"]).filter((s) => s === "NVDA")).toHaveLength(1);
    expect(themeUnion(THEMES, ["banks"])).toEqual(["JPM", "BAC"]);
  });
  it("names the list after its themes and stays within 40 characters", () => {
    expect(themeListName(["AI chips"])).toBe("Theme: AI chips");
    expect(themeListName(["AI chips", "Cloud"])).toBe("Theme: AI chips + Cloud");
    const long = themeListName(["Semiconductors", "Software & IT", "Media & telecom", "Industrials"]);
    expect(long.length).toBeLessThanOrEqual(40);
    expect(long).toMatch(/^Theme: Semiconductors \+ .* more$/);
  });
  it("never reuses a saved list's name", () => {
    expect(freeName("Theme: Cloud", ["theme: cloud"])).toBe("Theme: Cloud (2)");
    expect(freeName("Theme: Cloud", ["Theme: Cloud", "Theme: Cloud (2)"])).toBe("Theme: Cloud (3)");
    expect(freeName("Theme: Cloud", [])).toBe("Theme: Cloud");
  });
  it("blocks more than 40 stocks", () => {
    expect(themeBlocker([], [])).toBe("Pick a theme first.");
    expect(themeBlocker(["x"], Array.from({ length: 41 }, (_, i) => `S${i}`))).toMatch(/at most 40/);
    expect(themeBlocker(["x"], ["A"])).toBeNull();
  });
});

describe("a theme list made in the builder opens in Stock lists", () => {
  it("builder: theme > check > save as list > the rule picks from it; then Stock lists opens it", async () => {
    await mount(<RuleScreen />, { ctx, path: "/rule/rules/new", route: "/rule/rules/:id" });
    await settle();
    expect(page()).toContain("Which stocks the rule may buy. Nothing is bought until the rule passes its test and you confirm it.");
    await click(byLabel("radio", "A theme"));
    await settle();
    expect(tile("AI chips")).toBeTruthy();
    expect(button("Save as a list")?.disabled).toBe(true);
    await click(tile("AI chips"));
    await click(tile("Cloud"));
    await settle(20);
    // the stocks are shown, checked, before anything is saved; the refused one with its reason
    expect(page()).toContain("Stocks in Theme: AI chips + Cloud");
    expect(page()).toContain("19 accepted · 1 refused");
    expect(page()).toContain("not tradable at the broker");
    expect(db.saves).toHaveLength(0);
    expect(page()).toContain("Saves 19 checked stocks as “Theme: AI chips + Cloud”; 1 refused is left out.");
    await click(button("Save as a list"));
    await settle(20);
    expect(db.saves).toEqual([{ name: "Theme: AI chips + Cloud", symbols: expect.not.arrayContaining(["BADX"]) }]);
    expect(db.saves[0].symbols).toHaveLength(19);
    // the rule now picks from that list, by its id
    expect(byLabel("radio", "One of my lists")?.getAttribute("aria-checked")).toBe("true");
    expect(page()).toContain("Saved as your list “Theme: AI chips + Cloud”.");
    const edit = [...document.querySelectorAll("a")].find((a) => a.textContent?.includes("Edit it in My lists"));
    expect(edit?.getAttribute("href")).toBe("/rule/lists?list=Theme%3A%20AI%20chips%20%2B%20Cloud");
    // B7-12 (#1629): a new rule is stored once it says what it looks for
    await click(button(/Calmest/));
    await settle(900);
    const last = db.ruleSaves.at(-1) as { universe: unknown } | undefined;
    expect(last?.universe).toEqual({ kind: "list", list_id: 100 });
    await unmount();

    // Stock lists, from the link: the theme list is open in the editor, like any list
    await mount(<StockLists />, { ctx, path: "/rule/lists?list=Theme%3A%20AI%20chips%20%2B%20Cloud", route: "/rule/lists" });
    await settle(20);
    expect((document.getElementById("ml-name") as HTMLInputElement).value).toBe("Theme: AI chips + Cloud");
    expect(document.querySelector('[aria-label="Remove NVDA"]')).toBeTruthy();
    expect(page()).not.toMatch(/do not affect trading/i);
  });

  it("Stock lists: a theme saved there never overwrites a list of the same name", async () => {
    db.lists = [{ id: 7, name: "Theme: Banks", updated_at: "x", symbols: [{ symbol: "WFC", status: "accepted", in_catalogue: true }] }];
    await mount(<StockLists />, { ctx, path: "/rule/lists?themes=1", route: "/rule/lists" });
    await settle(10);
    // #1943: in Rules › Lists a tap opens the theme's stocks; "Add to my pick" is in the sheet
    const opener = document.getElementById("sl-th-banks")!;
    expect(opener.textContent).toMatch(/^Banks.*2 stocks\. See its stocks$/); // named by its own words
    await click(opener);
    await settle(150);
    const sheet = () => document.querySelector<HTMLElement>("[role=dialog]")!;
    expect([...sheet().querySelectorAll(".tp-tiles li")].map((l) => l.querySelector(".num")?.textContent)).toEqual(["JPM", "BAC"]);
    // the arrows go to the next theme and back; a sector over 40 stocks cannot be added and says why
    await click(sheet().querySelector<HTMLElement>('[aria-label="Next theme"]')!);
    expect(sheet().querySelector("h2")?.textContent).not.toBe("Banks");
    await click(sheet().querySelector<HTMLElement>('[aria-label="Previous theme"]')!);
    expect(sheet().querySelector("h2")?.textContent).toBe("Banks");
    await click(sheet().querySelector<HTMLElement>('[aria-label="Previous theme"]')!);
    await click(sheet().querySelector<HTMLElement>('[aria-label="Previous theme"]')!);
    await click(sheet().querySelector<HTMLElement>('[aria-label="Previous theme"]')!);
    expect(sheet().textContent).toMatch(/more than a list holds \(40\)/);
    expect(button("Add to my pick")?.disabled).toBe(true);
    for (let i = 0; i < 3; i++) await click(sheet().querySelector<HTMLElement>('[aria-label="Next theme"]')!);
    await click(button("Add to my pick"));
    expect(button("Take it out of my pick")).toBeTruthy();
    await click(button("Done"));
    await settle(20);
    expect(opener.textContent).toMatch(/2 stocks✓, picked\. See its stocks$/);
    await click(button("Save as a list"));
    await settle(20);
    expect(db.saves.map((s) => s.name)).toEqual(["Theme: Banks (2)"]);
    expect(db.lists.find((l) => l.name === "Theme: Banks")?.symbols.map((s) => s.symbol)).toEqual(["WFC"]);
    // back on My lists with the new list open
    expect((document.getElementById("ml-name") as HTMLInputElement).value).toBe("Theme: Banks (2)");
  });
});

// webfix15: the picked themes live in the builder, not in the theme tiles. On a phone the builder shows one field at a
// time, so "Next" and "Back" unmount field 1; a window that crosses 760 px (a phone turned sideways, a narrowed desktop
// window, a full-page screenshot) swaps the two layouts. Either way the picked themes were lost and "Save as a list"
// went back to disabled ("Pick one or more themes") with the theme radio still on.
function phoneMedia(initial: boolean) {
  const subs = new Set<() => void>();
  const state = { phone: initial };
  window.matchMedia = ((query: string) => ({
    get matches() { return /max-width: 760px/.test(query) ? state.phone : /prefers-reduced-motion/.test(query); },
    media: query, onchange: null,
    addEventListener: (_: string, f: () => void) => { subs.add(f); }, removeEventListener: (_: string, f: () => void) => { subs.delete(f); },
    addListener() {}, removeListener() {}, dispatchEvent: () => false,
  })) as unknown as typeof window.matchMedia;
  return async (phone: boolean) => { state.phone = phone; await act(async () => { subs.forEach((f) => f()); }); };
}

describe("C7-7 (#1615): ready lists by sector", () => {
  it("a sector that fits is enough for a rule on its own and saves as 'Sector: …'; a big sector says why it cannot", async () => {
    await mount(<RuleScreen />, { ctx, path: "/rule/rules/new", route: "/rule/rules/:id" });
    await settle();
    await click(byLabel("radio", "A theme"));
    await settle();
    expect(page()).toContain("Sectors of the S&P 500");
    expect(page()).toContain(`Pick a sector, or one or more themes. A rule needs at least ${LIST_MIN} stocks`);
    const tech = tile("Information Technology")!;
    expect(tech.disabled).toBe(true);
    expect(tech.textContent).toMatch(/\d+ stocks: more than a list holds \(40\)/);
    const util = tile("Utilities")!;
    expect(util.textContent).toMatch(/\d+ stocks · enough for a rule/);
    await click(util);
    await settle(20);
    expect(page()).toContain("Stocks in Sector: Utilities");
    await click(button("Save as a list"));
    await settle(20);
    expect(db.saves[0].name).toBe("Sector: Utilities");
    expect(db.saves[0].symbols.length).toBeGreaterThanOrEqual(20);
    expect(db.saves[0].symbols).toContain("NEE");
  });
});

describe("#1943: hues and swipes", () => {
  it("a list takes its main sector's hue, a known theme its parent's, and a swipe needs 44 px sideways", async () => {
    const { groupLook, hueOf } = await import("./lib/hues");
    const { swipeStep } = await import("./components/ThemePreview");
    expect(hueOf(["NEE", "SO", "NVDA"])).toBe("hue-XLU");
    expect(hueOf(["ZQAA"])).toBe("hue-from");
    expect(groupLook("healthcare", [])).toEqual({ hue: "hue-XLV", icon: "heart" });
    expect(groupLook("sector:XLE", [])).toEqual({ hue: "hue-XLE", icon: "flame" });
    expect(groupLook("mine", ["JPM"])).toEqual({ hue: "hue-XLF", icon: "bank" });
    expect([swipeStep(-60, 10), swipeStep(60, 10), swipeStep(-30, 0), swipeStep(-60, 90)]).toEqual([1, -1, 0, 0]);
  });
});

describe("C7-13 (#1676): a list says which rules use it", () => {
  it("in the editor and on its row", async () => {
    db.lists = [{ id: 7, name: "AI core", updated_at: "x", symbols: [{ symbol: "NVDA", status: "accepted", in_catalogue: true }] }];
    db.rules = [{ id: "3", name: "AI leaders", state: "draft", fields: { universe: { kind: "list", list_id: 7, list_name: "AI core" }, signals: ["calm"],
      holds: { top: 10, keep_until_rank: 20 }, cadence: { every: "month" }, filter: "none" } }];
    await mount(<StockLists />, { ctx, path: "/rule/lists?list=AI%20core", route: "/rule/lists" });
    await settle(20); await settle(20);
    expect(page()).toContain("Used by: AI leaders (draft). A change here reaches a draft; a frozen rule keeps the list it was tested with.");
    await unmount();
    await mount(<StockLists />, { ctx, path: "/rule/lists", route: "/rule/lists" });
    await settle(20); await settle(20);
    expect(page()).toContain("A list or a theme picks which stocks a rule may buy.");
    expect(document.querySelector(".rv-used")?.textContent).toBe("Used by: AI leaders (draft)");
  });
});

describe("picked themes survive a layout change", () => {
  async function pickTwo() {
    await mount(<RuleScreen />, { ctx, path: "/rule/rules/new", route: "/rule/rules/:id" });
    await settle();
    await click(byLabel("radio", "A theme"));
    await settle();
    await click(tile("AI chips"));
    await click(tile("Cloud"));
    await settle(20);
    expect(button("Save as a list")?.disabled).toBe(false);
  }
  const pressed = () => [...document.querySelectorAll<HTMLButtonElement>(".themes-pick button[aria-pressed='true']")].map((b) => b.id);

  it("phone: Next to field 2 and Back keeps the picked themes and the save", async () => {
    phoneMedia(true);
    await pickTwo();
    await click(button(/^Next: Looks for/));
    await settle();
    await click(button("Back"));
    await settle(20);
    expect(byLabel("radio", "A theme")?.getAttribute("aria-checked")).toBe("true");
    expect(pressed()).toEqual(["rb-th-chips", "rb-th-cloud"]);
    expect(page()).toContain("Saves 19 checked stocks as “Theme: AI chips + Cloud”");
    expect(button("Save as a list")?.disabled).toBe(false);
    await click(button("Save as a list"));
    await settle(20);
    expect(db.saves.map((s) => [s.name, s.symbols.length])).toEqual([["Theme: AI chips + Cloud", 19]]);
  });

  it("desktop to phone width and back keeps the picked themes and the save", async () => {
    const set = phoneMedia(false);
    await pickTwo();
    await set(true);
    await settle(20);
    await set(false);
    await settle(20);
    expect(pressed()).toEqual(["rb-th-chips", "rb-th-cloud"]);
    expect(button("Save as a list")?.disabled).toBe(false);
  });

  it("choosing another universe and then A theme again starts from no theme", async () => {
    phoneMedia(false);
    await pickTwo();
    await click(byLabel("radio", "A theme"));  // the radio already on: nothing changes
    await settle();
    expect(pressed()).toEqual(["rb-th-chips", "rb-th-cloud"]);
    await click(byLabel("radio", "The S&P 500"));
    await settle();
    await click(byLabel("radio", "A theme"));
    await settle();
    expect(pressed()).toEqual([]);
    expect(button("Save as a list")?.disabled).toBe(true);
  });
});

describe("N7-4 (#1603): My lists edits saved lists only", () => {
  it("the editor takes no retired draft, stock catalogue or report", async () => {
    const { useListEditor } = await import("./pages/MyLists");
    expect(useListEditor.length).toBe(0);
    const src = (await import("./pages/StockLists.tsx?raw")).default;
    expect(src).not.toMatch(/NO_DRAFT|ConfigBody|StrategyShared/);
  });
});
