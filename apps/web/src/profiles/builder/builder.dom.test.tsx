// @vitest-environment jsdom
// The single rule builder on screen: a new rule through its steps, the draft on this device, saving (with the typed words when
// a safety net is off), a refusal at its setting, a saved rule with its versions, and New rule. The server is mocked.
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { Outlet, Route, useLocation, useNavigate } from "react-router-dom";
import { all, doing, mount, q, reducedMotionOn, settle, unmount } from "../../a11y/dom";
import type { Capabilities, ProfileDetail, ProfileTrial, SaveArgs } from "../custom/contract";
import { capsWith, profileWith } from "../custom/testkit-custom";
import { drafts, forgetDrafts } from "./drafts";
import { builderCaps } from "./testkit-builder";

const db = vi.hoisted(() => ({ caps: null as Capabilities | null, profile: null as ProfileDetail | null, saves: [] as SaveArgs[], trials: [] as ProfileTrial[] | null,
  refuse: null as null | { code: string; message: string; hint?: string }, hold: null as Promise<void> | null, drafted: [] as string[], rules: [] as Record<string, unknown>[] }));
vi.mock("../custom/profilesRpc", () => ({ profilesRpc: {
  capabilities: async () => db.caps, profile: async () => db.profile, trials: async () => db.trials, testNow: async () => null,
  save: async (a: SaveArgs) => {
    db.saves.push(a); if (db.hold) await db.hold;
    if (db.refuse) { const r = db.refuse; db.refuse = null; throw Object.assign(new Error(r.message), r); }
    return { ...profileWith(a.p_settings, { id: a.p_id ?? 7, name: a.p_name, version: (a.p_base_version ?? 0) + 1 }), saved: true, level_change_queued: false };
  },
} }));
vi.mock("../rpc", async (orig) => ({ ...(await orig<object>()), profilesRpc: { list: async () => [], capabilities: async () => db.caps, sides: async () => [] } }));
vi.mock("../../lib/api", async () => import("../../pages/testkit-api"));
vi.mock("../../lib/rulesRpc", () => ({ rulesRpc: { rules: async () => ({ budget: { limit: 3, used: 0, left: 3 }, rules: db.rules, lists: [{ id: 7, name: "Prop2", size: 29, usable: true }] }), rule: async () => null,
  draftRule: async (t: string) => { db.drafted.push(t); if (db.hold) await db.hold; return null; } } }));

const { EditBuilder, NewBuilder, NewRule, SavedRule } = await import("./index");

let at = { path: "", search: "" };
let nav: (to: string) => void = () => {};
function Where() { const l = useLocation(); nav = useNavigate(); at = { path: l.pathname, search: l.search }; return null; }
function wide(on: boolean) {
  window.matchMedia = ((query: string) => ({ matches: /prefers-reduced-motion/.test(query) || (on ? /min-width: 761px/.test(query) : /max-width: 760px/.test(query)), media: query, onchange: null,
    addEventListener() {}, removeEventListener() {}, addListener() {}, removeListener() {}, dispatchEvent: () => false })) as typeof window.matchMedia;
}
const text = () => (document.body.textContent ?? "").replace(/\s+/g, " ");
const button = (t: string | RegExp) => all<HTMLButtonElement>("button").find((b) => { const w = b.getAttribute("aria-label") ?? b.textContent?.trim() ?? ""; return typeof t === "string" ? w === t : t.test(w); });
const click = async (e?: Element | null) => { await doing(() => { if (!e) throw new Error("no such element"); (e as HTMLElement).click(); }); await settle(5); };
const row = (k: string) => q(`[data-key="${k}"]`)!;
const type = (e: HTMLInputElement | HTMLTextAreaElement, v: string) => doing(() => { Object.getOwnPropertyDescriptor(Object.getPrototypeOf(e), "value")!.set!.call(e, v); e.dispatchEvent(new Event("input", { bubbles: true })); });
const open = async (path: string) => {
  await mount(<Outlet />, { path, route: "/", seeds: [{ key: ["runs"], data: [] }],
    children: <><Route path="/profiles/custom" element={<><Where /><NewBuilder /></>} /><Route path="/profiles/custom/:id" element={<><Where /><SavedRule /></>} /><Route path="/profiles/custom/:id/edit" element={<><Where /><EditBuilder /></>} /><Route path="/rule/rules/new" element={<><Where /><NewRule /></>} /><Route path="/rule/rules" element={<Where />} /></> });
  await settle(10);
};
const title = () => q("h1")?.textContent;

beforeEach(() => { reducedMotionOn(); wide(false); forgetDrafts(); localStorage.clear(); db.caps = builderCaps(); db.profile = null; db.saves = []; db.trials = []; db.refuse = null; db.drafted = []; db.rules = []; db.hold = null; });
afterEach(async () => { await unmount(); });

describe("audit 8 round 12: the owner went on before the answer came", () => {
  const later = () => { let go = () => {}; db.hold = new Promise<void>((r) => { go = r; }); return async () => { await doing(() => go()); await settle(20); }; };
  it("the steps filled in late open nothing and leave no draft", async () => {
    await open("/rule/rules/new"); const answer = later();
    await type(q<HTMLTextAreaElement>("textarea")!, "Steady risers, sell if one drops 8%"); await click(button(/Fill in the steps/));
    await doing(() => nav("/rule/rules")); await answer();
    expect(at.path).toBe("/rule/rules"); expect(drafts()).toEqual([]);
  });
  it("a rule saved late: stored, its draft is gone, and the page stays where the owner is", async () => {
    await open("/profiles/custom"); for (let i = 0; i < 11; i++) await click(button(/^Next: /));
    expect(drafts()).toHaveLength(1); const answer = later();
    await click(button("Save rule")); await doing(() => nav("/rule/rules")); await answer();
    expect(at.path).toBe("/rule/rules"); expect(db.saves).toHaveLength(1); expect(drafts()).toEqual([]);
  });
});

describe("a new rule", () => {
  it("goes through twelve steps on a phone, and Next is never blocked", async () => {
    await open("/profiles/custom");
    expect(title()).toBe("Which stocks?");
    const seen = [title()];
    for (let i = 0; i < 11; i++) { expect(text()).toContain(`Step ${i + 1} of 12`); await click(button(/^Next: /)); seen.push(title()); }
    expect(new Set(seen).size).toBe(12);
    expect(title()).toBe("Review and save");
    expect(db.saves).toEqual([]);
  });
  it("keeps every change on this device and takes it up again", async () => {
    await open("/profiles/custom?d=abc&s=stop");
    await click(row("stop_loss_pct").querySelector('[role="switch"]'));
    await unmount(); reducedMotionOn(); wide(false);
    await open("/profiles/custom?d=abc");
    expect(title()).toBe("Stop loss");
    expect(row("stop_loss_pct").querySelector('[role="switch"]')!.getAttribute("aria-checked")).toBe("true");
    expect(text()).toContain("The stop loss sells it at about");
  });
  it("saves only what differs from the defaults, at once while every net is on", async () => {
    await open("/profiles/custom?d=abc&s=stop");
    await click(row("stop_loss_pct").querySelector('[role="switch"]'));
    await click(button(/^Step 7 of 12/)); await click(button(/Review/)); 
    await click(button("Save rule"));
    expect(db.saves).toHaveLength(1);
    expect(db.saves[0]).toMatchObject({ p_id: null, p_kind: "custom", p_settings: { stop_loss_pct: 8 }, p_confirm: null });
    expect(at.path).toBe("/profiles/custom/7");
    expect(localStorage.getItem("kb.builder.drafts.v1") ?? "").not.toContain("abc");
  });
  it("asks for the typed words when a safety net is off, and says which", async () => {
    await open("/profiles/custom?d=abc&s=nets");
    await click(row("net_watchdog").querySelector('[role="switch"]'));
    expect(text()).toContain("1 safety net off");
    await click(button(/^Next/)); await click(button(/^Next/));
    expect(text()).toContain("Safety nets off: 1");
    await click(button("Save rule"));
    expect(db.saves).toEqual([]);
    const field = all<HTMLInputElement>("input").find((i) => i.labels?.[0]?.textContent === "Type turn off to confirm")!;
    const yes = () => button(/^Save with 1 net off$/)!;
    expect(yes().disabled).toBe(true);
    await type(field, "turn off"); expect(yes().disabled).toBe(false);
    await click(yes());
    expect(db.saves[0].p_confirm).toBeTruthy();
  });
  it("Keep the nets on switches them back and saves nothing", async () => {
    await open("/profiles/custom?d=abc&s=nets");
    await click(row("net_watchdog").querySelector('[role="switch"]'));
    await click(button(/^Next/)); await click(button(/^Next/)); await click(button("Save rule"));
    await click(button("Keep the nets on"));
    expect(db.saves).toEqual([]); expect(text()).not.toContain("Safety nets off");
    await click(button("Save rule"));
    expect(db.saves).toHaveLength(1); expect(db.saves[0]).toMatchObject({ p_settings: {}, p_confirm: null });
  });
  it("a refused save uses up its key; the server asking for the typed words is a question, not a save", async () => {
    db.refuse = { code: "22023", message: "a stop must be at least 1%", hint: "stop_loss_pct" };
    await open("/profiles/custom?d=abc&s=review");
    await click(button("Save rule"));
    db.refuse = { code: "KB428", message: "typed words", hint: "" };
    await click(button(/^Next/)); while (!button("Save rule")) await click(button(/^Next/));
    await click(button("Save rule"));
    expect(at.path).toBe("/profiles/custom"); expect(text()).toContain("Type turn off to confirm");
    expect(new Set(db.saves.map((s) => s.p_idem)).size).toBe(2);
  });
  it("a database without the default of the daily loss cap: the row shows the level's own figure and stays closed", async () => {
    db.caps = { ...db.caps!, fields: db.caps!.fields.map((f) => (f.key === "daily_loss_pct" ? { ...f, default: null, by_level: false } : f)) };
    await open("/profiles/custom?d=abc&s=loss");
    const r = row("daily_loss_pct"); expect(r.hasAttribute("inert")).toBe(true); expect(r.querySelector<HTMLInputElement>(".cp-numf")!.value).toBe("1.5");
  });
  it("signals this server cannot take are not reachable by the address either", async () => {
    db.caps = capsWith("all"); await open("/profiles/custom?d=abc&s=signals&add=1");
    expect(title()).toBe("How it ranks");
  });
  it("a refusal opens the step of the setting it names", async () => {
    db.refuse = { code: "22023", message: "a stop must be at least 1%", hint: "stop_loss_pct" };
    await open("/profiles/custom?d=abc&s=review");
    await click(button("Save rule"));
    expect(title()).toBe("Stop loss");
    expect(text()).toContain("a stop must be at least 1%");
  });
  it("adds a signal; the shares make 100", async () => {
    await open("/profiles/custom?d=abc&s=signals&add=1");
    await click(button(/^Calmest\./)); await click(button("Use 2 signals"));
    expect(title()).toBe("How it ranks");
    const n = all<HTMLInputElement>(".bld-sigs .cp-numf").map((i) => Number(i.value));
    expect(n).toHaveLength(2); expect(n[0] + n[1]).toBe(100);
  });
  it("greys what the engine does not read yet, and says when it comes", async () => {
    db.caps = capsWith("all");
    await open("/profiles/custom?d=abc&s=stop");
    expect(text()).toContain("arrives with the next kaibo release");
    expect(all<HTMLButtonElement>('[data-key="stop_loss_pct"] [role="switch"]').every((b) => b.disabled || !!b.closest("[inert]"))).toBe(true);
  });
  it("a computer shows all steps at the side and reaches any of them", async () => {
    wide(true);
    await open("/profiles/custom?d=abc");
    expect(all('nav[aria-label="Steps"] button')).toHaveLength(12);
    await click(button(/^Step 9: Loss limits/));
    expect(title()).toBe("Loss limits");
  });
  it("never lays logos over each other", async () => {
    for (const s of ["stocks", "review"]) { await open(`/profiles/custom?d=${s}&s=${s}`); expect(q(".tile-stack, .stack")).toBeNull(); await unmount(); reducedMotionOn(); wide(false); }
  });
});

describe("a saved rule", () => {
  const P = () => profileWith({ stop_loss_pct: 8 }, { id: 3, name: "Calm risers", version: 2, versions: [{ version: 2, created_at: "2026-12-20T10:00:00Z", settings: { stop_loss_pct: 8 }, nets_off: [] }, { version: 1, created_at: "2026-12-19T10:00:00Z", settings: { stop_loss_pct: 10 }, nets_off: [] }] } as Partial<ProfileDetail>);
  it("says what it does and what each version changed; Go back fills the builder and saves nothing by itself", async () => {
    db.profile = P();
    await open("/profiles/custom/3");
    expect(title()).toBe("Calm risers");
    expect(text()).toContain("Stop loss 10% to 8%");
    await click(button("Go back to version 1"));
    expect(at.path).toBe("/profiles/custom/3/edit"); expect(title()).toBe("Review and save");
    expect(text()).toContain("10% below what you paid"); expect(db.saves).toEqual([]);
    await click(button(/^Save/));
    expect(db.saves[0]).toMatchObject({ p_id: 3, p_base_version: 2, p_settings: { stop_loss_pct: 10 } });
  });
  it("a change of signals or checks needs a new run: said on those steps and before the save, not for a saved own rule", async () => {
    const says = async (settings: ProfileDetail["settings"], step: string) => { db.profile = { ...P(), settings } as ProfileDetail; await open(`/profiles/custom/3/edit?s=${step}`); const t = text(); await unmount(); reducedMotionOn(); wide(false); return t; };
    for (const s of ["signals", "checks", "review"]) expect(await says({ stop_loss_pct: 8 }, s)).toContain("still sells by the rule it has, stop loss included, but buys nothing more");
    expect(await says({ stop_loss_pct: 8 }, "stop")).not.toContain("buys nothing more");
    expect(await says({ rule: "own_rule", own_signal: "calm" }, "checks")).not.toContain("buys nothing more");
    expect(await says({ rule: "mom_12_1_band" }, "checks")).toContain("Checks do not work with this ranking");
  });
});

describe("a tested rule", () => {
  it("R2-QUANT-3: says that stocks without a known sector are left out, only with chosen sectors", async () => {
    const LINE = "Stocks whose sector is not known in the past data are left out of the test.", XLK = { universe: "sectors", universe_sectors: ["XLK"] };
    db.trials = [{ version: 2, state: "passed", result: { cagr_pct: 8, spy_same_amount_cagr_pct: 6 } } as unknown as ProfileTrial];
    for (const path of ["/profiles/custom/3", "/profiles/custom/3/edit?s=test"]) for (const [settings, said] of [[XLK, true], [{}, false], [{ ...XLK, test_on_past_prices: false }, path === "/profiles/custom/3"]] as const) {
      db.profile = profileWith(settings as never, { id: 3, name: "Calm risers", version: 2 });
      await open(path); await settle(20);
      expect(text().includes(LINE), `${path} ${JSON.stringify(settings)}`).toBe(said);
      await unmount(); reducedMotionOn(); wide(false); forgetDrafts();
    }
  });
  it("draws the test's own months beside the same amount in the S&P 500, and nothing without them", async () => {
    db.profile = profileWith({}, { id: 3, name: "Calm risers", version: 2 });
    const curve = ["2017-01-03", "2017-01-31", "2017-02-28", "2018-01-31"].map((date, i) => ({ date, rule: 100 + i * 5, spy_same_amount: 100 + i * 2 }));
    const t = { version: 2, state: "passed", result: { cagr_pct: 8, spy_same_amount_cagr_pct: 6 } } as unknown as ProfileTrial;
    db.trials = [t];
    await open("/profiles/custom/3");
    expect(q(".result-chart")).toBeNull();
    await unmount(); reducedMotionOn(); wide(false);
    db.trials = [{ ...t, result: { ...t.result, curve } } as ProfileTrial];
    await open("/profiles/custom/3");
    await vi.waitFor(async () => { await settle(5); expect(q(".result-chart svg")).not.toBeNull(); }, 3000);
    expect(q(".result-chart svg")!.getAttribute("aria-label")).toContain("the rule ends at 115, the same amount in SPY at 106");
  });
});

describe("New rule", () => {
  it("takes a stop from the owner's own number, without the language model", async () => {
    await open("/rule/rules/new");
    await type(q<HTMLTextAreaElement>("textarea")!, "sell if one drops 8%");
    await click(button(/Fill in the steps/)); await settle(20);
    expect(db.drafted.join(" ")).not.toContain("8");
    expect(at.path).toBe("/profiles/custom");
    expect(localStorage.getItem("kb.builder.drafts.v1")).toContain('"stop_loss_pct":8');
  });
  it("an empty rule starts at step 1", async () => {
    await open("/rule/rules/new");
    await click(button(/^An empty rule/));
    expect(title()).toBe("Which stocks?");
  });
  it("\"Start with your list\": every start keeps that list, and an old card with its own list says so (R2-APP-7)", async () => {
    const card = (id: string, name: string, universe: object) => ({ id, name, state: "saved", fields: { universe, signals: ["calm"], holds: { top: 20, keep_until_rank: 40 }, cadence: "weekly" } });
    db.rules = [card("1", "Old index card", { kind: "sp500" }), card("2", "Old list card", { kind: "list", list_id: 3, list_name: "Mine" })] as never;
    const pick = async (...names: RegExp[]) => { await unmount(); forgetDrafts(); localStorage.clear(); await open("/rule/rules/new?list=Prop2"); expect(text()).toContain("Start with your list Prop2"); for (const n of names) await click(button(n)); return drafts()[0].settings; };
    expect(await pick(/^An empty rule/)).toMatchObject({ universe: "list", universe_list_id: 7 });
    expect(await pick(/^Trend momentum/)).toMatchObject({ universe: "list", universe_list_id: 7 });
    expect(await pick(/^A ready example/, /^Calm/)).toMatchObject({ universe: "list", universe_list_id: 7, enter_top_pct: 50 }); // a share of 500 stocks would buy one or two of the list
    expect(await pick(/^One of my old rule cards/, /^Old index card/)).toMatchObject({ universe: "list", universe_list_id: 7 });
    expect(await pick(/^One of my old rule cards/, /^Old list card.*its own list/)).toMatchObject({ universe: "list", universe_list_id: 3 });
    // R40-WEB-3: the card sold by place only, its copy also when the trend breaks: said on the first step; other starts say nothing of it
    expect(text()).toContain("Your old card sold a stock by its place only.");
    await pick(/^Trend momentum/); expect(text()).not.toContain("Your old card");
    await unmount(); await open("/rule/rules/new?list=Prop2"); await type(q<HTMLTextAreaElement>("textarea")!, "sell if one drops 8%"); await click(button(/Fill in the steps/)); await settle(20);
    expect(drafts()[0].settings).toEqual({ stop_loss_pct: 8, universe: "list", universe_list_id: 7 });
  });
});
