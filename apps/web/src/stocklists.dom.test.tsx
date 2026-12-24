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
import { useLocation, useNavigate } from "react-router-dom";
import { ThemeLists } from "./components/ThemePick";
import { StockLists } from "./pages/StockLists";
import { freeName, themeBlocker, themeListName, themeUnion } from "./lib/themelists";

const THEMES = {
  chips: { label: "AI chips", symbols: ["NVDA", "AMD", "AVGO", "QCOM", "TXN", "INTC", "MU", "ARM", "BADX"] },
  cloud: { label: "Cloud", symbols: ["MSFT", "AMZN", "GOOGL", "ORCL", "CRM", "NOW", "SNOW", "DDOG", "NET", "MDB", "ZS", "NVDA"] },
  banks: { label: "Banks", symbols: ["JPM", "BAC"] },
};

const db = vi.hoisted(() => ({
  lists: [] as { id: number; name: string; symbols: { symbol: string; status: string; in_catalogue?: boolean }[]; updated_at: string }[],
  hold: null as Promise<void> | null, saves: [] as { name: string; symbols: string[] }[], rules: [] as Record<string, unknown>[], ruleSaves: [] as Record<string, unknown>[],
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
      db.saves.push({ name, symbols }); if (db.hold) await db.hold;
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
const button = (text: string | RegExp) => [...document.querySelectorAll("button")].find((b) => (typeof text === "string" ? b.textContent?.trim() === text : text.test(b.textContent ?? "")));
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

describe("a theme in Stock lists", () => {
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

describe("audit 8 round 12: an answer that comes late", () => {
  const goTo = async (to: string) => { await act(async () => { nav(to); }); await settle(20); };
  let nav: (to: string) => void = () => {};
  const At = () => { nav = useNavigate(); const l = useLocation(); return <><p id="at">{l.pathname + l.search}</p><StockLists /></>; };
  const at = () => decodeURIComponent(document.getElementById("at")!.textContent!);
  const put = (id: string, v: string) => act(async () => { const e = document.getElementById(id) as HTMLInputElement; Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, "value")!.set!.call(e, v); e.dispatchEvent(new Event("input", { bubbles: true })); });
  const nameNow = () => (document.getElementById("ml-name") as HTMLInputElement).value;
  const mine = (name: string, s: string) => ({ id: s.length, name, updated_at: "x", symbols: [{ symbol: s, status: "accepted", in_catalogue: true }] });
  beforeEach(() => { db.lists = [mine("One", "KO"), mine("Two", "PEP")]; });
  afterEach(() => { db.hold = null; });
  const holdSave = () => { let go = () => {}; db.hold = new Promise<void>((r) => { go = r; }); return () => act(async () => { go(); await new Promise((r) => setTimeout(r, 20)); }); };

  it("a list renamed, left, and changed again before its save landed: its row opens it, with what was typed", async () => {
    await mount(<At />, { ctx, path: "/rule/lists?list=One", route: "/rule/lists" }); await settle(20);
    await put("ml-name", "Uno"); const answer = holdSave();
    await click(button(/^Save/)); await put("ml-name", "Uno b");
    await goTo("/rule/lists"); await answer();
    expect(at()).toBe("/rule/lists"); // the late answer opens nothing
    await goTo("/rule/lists?list=Uno");
    expect(nameNow()).toBe("Uno b");
    await goTo("/rule/lists"); await goTo("/rule/lists?list=One");
    expect(nameNow()).toBe("One");
  });
  it("changed before the save landed, and the list of the old name is opened first", async () => {
    await mount(<At />, { ctx, path: "/rule/lists?list=One", route: "/rule/lists" }); await settle(20);
    await put("ml-name", "Uno"); const answer = holdSave();
    await click(button(/^Save/)); await put("ml-name", "Uno b"); await goTo("/rule/lists"); await answer();
    await goTo("/rule/lists?list=One");
    expect([at(), nameNow()]).toEqual(["/rule/lists?list=One", "One"]);
  });
  it("saved while away: the next opening of a list is the owner's, not the last save's", async () => {
    await mount(<At />, { ctx, path: "/rule/lists?list=One", route: "/rule/lists" }); await settle(20);
    await put("ml-name", "Uno"); const answer = holdSave();
    await click(button(/^Save/)); await goTo("/rule/lists"); await answer();
    await goTo("/rule/lists?list=One"); // the list it was before, still there
    expect([at(), nameNow()]).toEqual(["/rule/lists?list=One", "One"]);
  });
  it("a theme saved after the owner went on opens nothing", async () => {
    const saved = vi.fn();
    await mount(<ThemeLists onSaved={saved} picked={[["banks"], () => {}]} />, { ctx }); await settle(20);
    const answer = holdSave();
    await click(button("Save as a list")); await unmount(); await answer();
    expect(db.saves).toHaveLength(1); expect(saved).not.toHaveBeenCalled();
  });
});

describe("#1943: hues and swipes", () => {
  it("a list takes its main sector's hue, a known theme its parent's, and a swipe needs 44 px sideways", async () => {
    const { groupLook, hueOf } = await import("./lib/hues");
    const { swipeStep } = await import("./lib/builderPics");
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

describe("N7-4 (#1603): My lists edits saved lists only", () => {
  it("the editor takes no retired draft, stock catalogue or report", async () => {
    const { useListEditor } = await import("./lib/webLists");
    expect(useListEditor.length).toBe(0);
    const src = (await import("./pages/StockLists.tsx?raw")).default;
    expect(src).not.toMatch(/NO_DRAFT|ConfigBody|StrategyShared/);
  });
});
