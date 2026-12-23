// @vitest-environment jsdom
// M38 F3 (#1913): the Custom wizard, the typed "turn off" confirmation and the dashboard, against the #1905 contract
// (kb_profile_capabilities, kb_profile_get, kb_profile_save; PR #1920), mocked here. 390 px (accordions and the bar)
// and desktop (rail, controls, summary).
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { useLocation } from "react-router-dom";
import { all, doing, mount, q, reducedMotionOn, settle, unmount } from "../../a11y/dom";
import type { Capabilities, ProfileDetail, ProfileTrial, SaveArgs } from "./contract";
import { capsWith, profileWith } from "./testkit-custom";
import { isTurnOff, payload, summary, effective } from "./model";

const db = vi.hoisted(() => ({
  caps: null as Capabilities | null,
  profile: null as ProfileDetail | null,
  saves: [] as SaveArgs[],
  trials: null as ProfileTrial[] | null, testNow: [] as number[][],
  refuse: null as null | { code: string; message: string; hint?: string },
}));
vi.mock("./profilesRpc", () => ({ profilesRpc: {
  capabilities: async () => db.caps,
  profile: async () => db.profile,
  trials: async () => db.trials,
  testNow: async (id: number, version: number) => { db.testNow.push([id, version]); return { version, state: "waiting" }; },
  save: async (a: SaveArgs) => {
    db.saves.push(a);
    if (db.refuse) { const r = db.refuse; db.refuse = null; throw Object.assign(new Error(r.message), r); }
    const v = (a.p_base_version ?? 0) + 1;
    return { ...profileWith(a.p_settings, { id: a.p_id ?? 7, name: a.p_name, version: v, updated_at: "2026-12-22T10:00:00Z" }), saved: true, level_change_queued: false };
  },
} }));
vi.mock("../../lib/api", async () => import("../../pages/testkit-api"));

const { CustomWizard, CustomDashboard } = await import("./CustomPage");

let where = "";
function Where() { where = useLocation().pathname; return null; }

function wide(on: boolean) {
  window.matchMedia = ((query: string) => ({
    matches: /prefers-reduced-motion/.test(query) || (on ? /min-width: 761px/.test(query) : /max-width: 760px/.test(query)),
    media: query, onchange: null, addEventListener() {}, removeEventListener() {}, addListener() {}, removeListener() {}, dispatchEvent: () => false,
  })) as typeof window.matchMedia;
}
const text = () => (document.body.textContent ?? "").replace(/\s+/g, " ");
const byText = (sel: string, t: string | RegExp) => all(sel).find((e) => (typeof t === "string" ? e.textContent?.trim() === t : t.test(e.textContent ?? "")));
const click = (el: Element | undefined | null) => doing(() => { if (!el) throw new Error("no such element"); (el as HTMLElement).click(); });
const row = (key: string) => q(`[data-key="${key}"]`)!;
const sw = (key: string) => row(key).querySelector<HTMLButtonElement>('[role="switch"]')!;
async function type(el: HTMLInputElement, value: string) {
  await doing(() => {
    Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, "value")!.set!.call(el, value);
    el.dispatchEvent(new Event("input", { bubbles: true }));
  });
}
const next = () => click(byText("button", /^Next: /));
async function toStep(n: number) { for (let i = 1; i < n; i++) await next(); }
const confirmField = () => all<HTMLInputElement>("input").find((i) => i.labels?.[0]?.textContent === "Type turn off to confirm")!;
const confirmBtn = () => byText("button", /^Save with \d+ nets? off$/) as HTMLButtonElement;
const stepBtn = (n: number) => q<HTMLButtonElement>(`nav[aria-label="Steps"] button[aria-label^="Step ${n}:"]`);

async function wizard() {
  await mount(<><Where /><CustomWizard /></>, { path: "/profiles/custom", route: "*" });
  await settle(10);
}
async function dashboard(p: ProfileDetail = profileWith()) {
  db.profile = p;
  await mount(<CustomDashboard />, { path: `/profiles/custom/${p.id}`, route: "/profiles/custom/:id", seeds: [{ key: ["runs"], data: [] }] });
  await settle(10);
}

beforeEach(() => { reducedMotionOn(); db.caps = capsWith("all"); db.profile = null; db.saves = []; db.trials = null; db.testNow = []; db.refuse = null; where = ""; });
afterEach(async () => { await unmount(); });

describe("the typed words", () => {
  it("unlock only on turn off, any case, trimmed", () => {
    for (const ok of ["turn off", "Turn Off", "  TURN OFF "]) expect(isTurnOff(ok)).toBe(true);
    for (const no of ["", "turn", "turnoff", "turn of", "turn off!", "please turn off", "off"]) expect(isTurnOff(no)).toBe(false);
  });
});

describe("the Custom wizard", () => {
  it("has six steps, Next is always allowed, and every net starts on at Kaibo default's values", async () => {
    await wizard();
    expect(text()).toContain("Step 1 of 6 · Stocks");
    for (const s of ["Rule", "When to sell", "Limits", "Safety nets", "Review"]) {
      const n = byText("button", /^Next: /) as HTMLButtonElement;
      expect(n.disabled).toBe(false);
      expect(n.textContent).toBe(`Next: ${s}`);
      if (s === "When to sell") expect(text()).toContain("start a new run to use it"); // step 2: a run keeps the rule of the stocks it holds
      if (s === "Safety nets") {
        // step 4, Limits: every on/off limit is on, the daily loss cap at the level's own 1.5%
        for (const k of ["max_name_pct", "max_sector_pct", "min_cash_pct", "max_gap_loss_pct", "pass_cap"]) expect(sw(k).getAttribute("aria-checked"), k).toBe("true");
        expect(sw("daily_loss_pct").getAttribute("aria-checked")).toBe("true");
        expect(row("daily_loss_pct").textContent).toContain("After a day this bad, kaibo stops buying until the next day. It does not sell.");
        expect(row("daily_loss_pct").querySelector<HTMLInputElement>(".cp-numf")!.value).toBe("1.5");
        expect(row("max_name_pct").querySelector<HTMLInputElement>(".cp-numf")!.value).toBe("15");
      }
      await next();
    }
    expect(text()).toContain("Step 6 of 6 · Review");
    expect(text()).toContain("Every safety net is on.");
    await click(stepBtn(5));
    for (const k of ["net_failsafe_stops", "net_watchdog", "net_deadman", "net_auto_halts"]) expect(sw(k).getAttribute("aria-checked"), k).toBe("true");
    expect(text()).toContain("12 of 12 nets on");
    expect(text()).toContain("Stop and sell");
    expect(text()).toContain("Always on");
  });

  it("shows what a net protects against as soon as it is switched off, and saves nothing yet", async () => {
    await wizard();
    await toStep(5);
    await click(sw("net_watchdog"));
    const s = sw("net_watchdog");
    expect(s.getAttribute("aria-checked")).toBe("false");
    const panel = document.getElementById(s.getAttribute("aria-describedby")!)!;
    expect(panel.textContent).toContain("nobody acts if kaibo freezes during the day");
    expect(panel.textContent).toContain("Nothing is saved yet.");
    expect(text()).toContain("11 of 12 nets on");
    expect(db.saves).toHaveLength(0);
  });

  it("saving with a net off needs the typed turn off; the button stays disabled on anything else", async () => {
    await wizard();
    await toStep(5);
    await click(sw("net_auto_halts"));
    await toStep(2);
    expect(text()).toContain("Safety nets off: 1");
    await click(byText("button", "Save and test"));
    expect(db.saves).toHaveLength(0);
    expect(text()).toContain("Save with 1 safety net off?");
    expect(text()).toContain("such as a price that missed a 10-for-1 split");
    expect(confirmBtn().disabled).toBe(true);
    await type(confirmField(), "turn of");
    expect(confirmBtn().disabled).toBe(true);
    expect(document.getElementById(confirmField().getAttribute("aria-describedby")!)!.textContent).toBe("1 to go");
    expect(all(".cp-letters span.in")).toHaveLength(6);
    await type(confirmField(), "turn on");
    expect(confirmBtn().disabled).toBe(true);
    expect(confirmField().getAttribute("aria-invalid")).toBe("true");
    expect(document.getElementById(confirmField().getAttribute("aria-describedby")!)!.textContent).toBe("Type the two words turn off");
    await click(confirmBtn());
    expect(db.saves).toHaveLength(0);
    await type(confirmField(), " Turn Off ");
    expect(confirmBtn().disabled).toBe(false);
    await click(confirmBtn());
    await settle(5);
    expect(db.saves).toHaveLength(1);
    expect(db.saves[0]).toMatchObject({ p_id: null, p_kind: "custom", p_name: "Custom", p_settings: { net_auto_halts: false },
      p_base_version: null, p_confirm: " Turn Off " });
    expect(db.saves[0].p_idem.length).toBeGreaterThanOrEqual(8);
    expect(where).toBe("/profiles/custom/7");
  });

  it("Keep the nets on switches them back on and saves nothing", async () => {
    await wizard();
    await toStep(5);
    await click(sw("net_watchdog"));
    await next();
    await click(byText("button", "Save and test"));
    await click(byText("button", "Keep the nets on"));
    await settle(5);
    expect(db.saves).toHaveLength(0);
    expect(text()).toContain("Every safety net is on.");
  });

  it("with every net on it saves at once, without the confirmation, sending only what differs from Kaibo default", async () => {
    await wizard();
    await toStep(2);
    await type(row("max_names").querySelector<HTMLInputElement>(".cp-numf")!, "20");
    await click(byText('[role="radio"]', /12-1 momentum band/));
    await toStep(5);
    await click(byText("button", "Save and test"));
    await settle(5);
    expect(text()).not.toContain("Type turn off to confirm");
    expect(db.saves[0]).toMatchObject({ p_settings: { max_names: 20, rule: "mom_12_1_band" }, p_confirm: null });
  });

  it("an out-of-range number says the range and blocks the save; the server would refuse it, never clamp", async () => {
    await wizard();
    await toStep(4);
    const f = row("max_name_pct").querySelector<HTMLInputElement>(".cp-numf")!;
    await type(f, "140");
    expect(f.getAttribute("aria-invalid")).toBe("true");
    expect(row("max_name_pct").textContent).toContain("One stock: 1% to 100%");
    await toStep(3);
    expect((byText("button", "Save and test") as HTMLButtonElement).disabled).toBe(true);
  });

  it("step 1: the sector bubbles put a sector in or out, all eleven is the S&P 500, and the count follows", async () => {
    await wizard();
    const bub = (name: RegExp) => all<HTMLButtonElement>('[aria-label="Sectors"] button').find((b) => name.test(b.getAttribute("aria-label") ?? ""))!;
    expect(all('[aria-label="Sectors"] button[aria-pressed="true"]')).toHaveLength(11);
    expect(q(".cp-bigcount")!.textContent).toBe("497 stocks");
    await click(bub(/^Energy, 21 stocks$/));
    expect(bub(/^Energy/).getAttribute("aria-pressed")).toBe("false");
    expect(q(".cp-bigcount")!.textContent).toBe("476 stocks");
    expect(text()).toContain("10 of 11 sectors.");
    await click(bub(/^Energy/));
    expect(text()).toContain("The S&P 500.");
    await toStep(6);
    await click(byText("button", "Save and test"));
    await settle(5);
    expect(db.saves[0].p_settings).toEqual({});
  });

  it("every slider also moves by its - and + buttons, one step, within range; Risk per stock in steps of 0.05", async () => {
    await wizard();
    await toStep(2);
    await click(q('button[aria-label="Risk per stock: more"]'));
    expect(row("atr_risk_pct").querySelector<HTMLInputElement>(".cp-numf")!.value).toBe("0.15");
    await click(q('button[aria-label="How many stocks at most: less"]'));
    expect(row("max_names").querySelector<HTMLInputElement>('input[type="range"]')!.value).toBe("29");
    await toStep(3);
    await click(q('button[aria-label="One stock: more"]'));
    await toStep(3);
    await click(byText("button", "Save and test"));
    await settle(5);
    expect(db.saves[0].p_settings).toEqual({ atr_risk_pct: 0.15, max_names: 29, max_name_pct: 16 });
  });

  it("greys and freezes every setting the engine does not read yet", async () => {
    db.caps = capsWith(["level"]);   // production on 22 Dec: only the level is live
    await wizard();
    await toStep(5);
    const stops = row("net_failsafe_stops");   // closed for good reason, not "coming soon"
    expect(stops.textContent).toContain("This rule uses no stops");
    expect(stops.hasAttribute("inert")).toBe(true);
    const r = row("net_watchdog");
    expect(r.hasAttribute("inert")).toBe(true);
    expect(r.getAttribute("aria-disabled")).toBe("true");
    expect(r.textContent).toContain("arrives with the next kaibo release");
    expect(sw("net_watchdog").disabled).toBe(true);
    await click(sw("net_watchdog"));
    expect(sw("net_watchdog").getAttribute("aria-checked")).toBe("true");
    await click(stepBtn(4));
    expect(row("level").hasAttribute("inert")).toBe(false);
    expect(row("max_name_pct").hasAttribute("inert")).toBe(true);
  });

  it("says Custom is not here yet when the server cannot list its settings", async () => {
    db.caps = null;
    await wizard();
    expect(text()).toContain("Custom arrives with the next kaibo release");
    expect(all('[role="switch"]')).toHaveLength(0);
  });
});

describe("the Custom dashboard", () => {
  it("390 px: groups as accordions with counts, a was-marker on a change, and the bar with Review and save", async () => {
    wide(false);
    await dashboard(profileWith({ max_names: 20 }));
    const heads = all('.cp-acc-h button');
    expect(heads.map((b) => b.querySelector(".cp-acc-t")!.textContent)).toEqual(["Which stocks", "How it buys", "When it sells", "Limits", "Always on"]);
    expect(heads.every((b) => b.getAttribute("aria-controls"))).toBe(true);
    expect(heads[3].textContent).toContain("6 of 6 on");
    await click(heads[3]);
    expect(heads[3].getAttribute("aria-expanded")).toBe("true");
    await type(row("max_name_pct").querySelector<HTMLInputElement>(".cp-numf")!, "12");
    expect(row("max_name_pct").textContent).toContain("was 15%");
    expect(row("max_name_pct").className).toContain("is-changed");
    expect(q(".cp-bar-t")!.textContent).toBe("1 change0 nets off");
    await click(byText("button", "Review and save"));
    await click(byText("button", "Save as version 4 and test"));
    await settle(5);
    expect(db.saves[0]).toMatchObject({ p_id: 3, p_kind: "custom", p_name: "Custom test", p_base_version: 3, p_confirm: null,
      p_settings: { max_names: 20, max_name_pct: 12 } });
    expect(text()).toContain("Version 4 saved. Your Mac tests it on the next weekday.");
    expect(row("max_name_pct").textContent).not.toContain("was 15%");
  });

  it("390 px: the safety nets are one list; off says so in words and amber, warns, and saving still asks for the typed words", async () => {
    wide(false);
    await dashboard();
    const list = q('ul[aria-label="Safety nets"]')!;
    expect([...list.querySelectorAll("b")].map((b) => b.textContent)).toEqual(["Backup guard", "Last-resort stop", "Automatic halts", "Emergency stops", "Show me first"]);
    expect(sw("net_failsafe_stops").disabled).toBe(true);
    expect(row("net_failsafe_stops").textContent).toContain("Not in use: this rule sells by its list");
    await click(row("net_deadman").querySelector("button"));
    expect(q('[role="dialog"]')!.textContent).toContain("If kaibo has not checked in for 3 minutes, the database acts, even with the Mac off. Main run only.");
    await click(q('[role="dialog"] button'));
    await settle(400);
    await click(sw("net_watchdog"));
    expect(row("net_watchdog").textContent).toContain("Switched off.");
    expect(row("net_watchdog").textContent).toContain("Net off. Without the backup guard, nobody acts if kaibo freezes");
    expect(row("net_watchdog").querySelector(".lc-chip")!.className).toContain("tn-amber");
    expect(text()).toContain("Safety nets off · 1");
    expect(q(".cp-bar-t")!.textContent).toBe("1 change1 net off");
    await click(byText("button", "Review and save"));
    await click(byText("button", "Save as version 4 and test"));
    expect(text()).toContain("Save with 1 safety net off?");
    expect(db.saves).toEqual([]);
  });

  it("desktop: the rail of groups, the controls and the summary card with Save as version N", async () => {
    wide(true);
    await dashboard();
    const rail = all('nav[aria-label="Groups"] button');
    expect(rail.map((b) => b.querySelector("b")!.textContent)).toEqual(["Which stocks", "How it buys", "When it sells", "Limits", "Safety nets", "Always on"]);
    expect(rail[4].getAttribute("aria-current")).toBe("true");
    expect(q('aside[aria-label="Summary"]')!.textContent).toContain("Buys up to 30 stocks of the S&P 500 by Trend momentum");
    await click(sw("net_deadman"));
    expect(rail[4].textContent).toContain("2 of 3 on");
    expect(rail[4].querySelector(".cp-count")!.className).toContain("warn");
    // COLOURS.md 3c: each group in its own hue; the Safety nets card turns amber when a net is off
    expect(rail.map((b) => b.className.split(" ")[0])).toEqual(["cp-g-stocks", "cp-g-buys", "cp-g-sells", "cp-g-limits", "cp-g-nets", "cp-g-always"]);
    expect(q(".cp-mid")!.className).toContain("cp-g-warn");
    expect(text()).toContain("Safety nets off · 1");
    await click(byText("button", "Save as version 4 and test"));
    expect(text()).toContain("Save with 1 safety net off?");
    await type(confirmField(), "turn off");
    await click(confirmBtn());
    await settle(5);
    expect(db.saves[0]).toMatchObject({ p_id: 3, p_settings: { net_deadman: false }, p_confirm: "turn off", p_base_version: 3 });
    // audit 8 (PH8-7): the next save with another net off asks for the words again
    await click(sw("net_watchdog"));
    await click(byText("button", /^Save as version 5/));
    expect(text()).toContain("Save with 2 safety nets off?");
    expect(confirmField().value).toBe("");
    expect(confirmBtn().disabled).toBe(true);
  });

  it("a refused save shows the server's reason at the setting it names", async () => {
    wide(true);
    await dashboard();
    await click(byText('nav[aria-label="Groups"] button', /^Limits/));
    await type(row("max_sector_pct").querySelector<HTMLInputElement>(".cp-numf")!, "30");
    db.refuse = { code: "22023", message: "at most 25% with this rule", hint: "max_sector_pct" };
    await click(byText("button", "Save as version 4 and test"));
    await settle(5);
    expect(row("max_sector_pct").textContent).toContain("One sector: at most 25% with this rule");
    expect(row("max_sector_pct").className).toContain("is-bad");
  });

  it("a save the server holds back for the typed words (KB428) opens the confirmation", async () => {
    wide(true);
    await dashboard(profileWith({ trend_exit: false }));
    db.refuse = { code: "KB428", message: "confirm", hint: "trend_exit" };
    // the profile already has a net off: Save asks first; the server's KB428 would ask too
    await click(byText("button", "Save as version 4 and test"));
    expect(text()).toContain("Save with 1 safety net off?");
  });

  it("someone saved in between (KB409): nothing saved, and it says which version", async () => {
    wide(true);
    await dashboard();
    db.refuse = { code: "KB409", message: "stale", hint: "5" };
    await click(byText('nav[aria-label="Groups"] button', /^How it buys/));
    await click(byText('[role="radio"]', "Monthly"));
    await click(byText("button", "Save as version 4 and test"));
    await settle(5);
    expect(text()).toContain("Someone saved version 5 in between");
  });
});

describe("the test on past prices (optional; it never blocks)", () => {
  const trial = (state: ProfileTrial["state"], result: Partial<NonNullable<ProfileTrial["result"]>> | null = null): ProfileTrial => ({ version: 3, state, queued_at: "2026-12-22T10:00:00Z",
    finished_at: null, trial_id: null, result: result && { label: "Custom paper run: not tested", tested_on: "2026-12-22", not_simulated: [], ...result } });
  const res = () => q(".cp-test-res");
  const startBtn = () => byText("button", /^Start as the main run · \$5,000$/) as HTMLButtonElement;

  it("is on in Review; off says so on the button, sends false and asks for no typed words", async () => {
    await wizard();
    await toStep(6);
    const s = q<HTMLButtonElement>('[role="switch"][aria-label="Test it on past prices"]')!;
    expect(s.getAttribute("aria-checked")).toBe("true");
    expect(document.getElementById(s.getAttribute("aria-describedby")!)!.textContent).toBe("Your Mac tries this setup once on past prices. You can start without it, and also if it does not pass.");
    expect(byText("button", "Save and test")).toBeTruthy();
    await click(s);
    expect(text()).toContain("12 of 12 nets on");
    await click(byText("button", "Save"));
    await settle(5);
    expect(db.saves[0]).toMatchObject({ p_settings: { test_on_past_prices: false }, p_confirm: null });
  });

  it.each([
    ["waiting", null, "Your Mac tests saved versions once each weekday, up to 3 a day."],
    ["running", null, "Being tested on past prices now"],
    ["passed", { cagr_pct: 9.1, spy_same_amount_cagr_pct: 7 }, "Beat the S&P 500 on past prices"],
    ["did_not_pass", { cagr_pct: 2, spy_same_amount_cagr_pct: 7 }, "Did not beat the S&P 500 on past prices"],
    ["could_not_run", { missing: "the prices of 2016" }, "The test on past prices could not run"],
  ] as const)("%s: said calmly, and the start is never held back", async (state, result, words) => {
    wide(true);
    db.trials = [trial(state, result)];
    await dashboard();
    for (let i = 0; i < 50 && !res(); i++) await settle(10);
    expect(res()!.textContent).toContain(words);
    expect(res()!.textContent).not.toMatch(/passed/i);
    if (result && "cagr_pct" in result) expect(res()!.textContent).toContain("One look at the past. It can be luck.");
    if (state === "did_not_pass" || state === "could_not_run") expect(res()!.textContent).toContain("You can still run it on paper.");
    await type(q<HTMLInputElement>("#pf-pot")!, "5000");
    expect(startBtn().disabled).toBe(false);
    expect(byText("button", "Test it")).toBeUndefined();
  });

  it("not tested: Test it sends this version once", async () => {
    wide(true);
    db.trials = [trial("not_tested")];
    await dashboard(profileWith({ test_on_past_prices: false }));
    expect(byText("button", "Save as version 4")).toBeTruthy();
    await type(q<HTMLInputElement>("#pf-pot")!, "5000");
    expect(startBtn().disabled).toBe(false);
    for (let i = 0; i < 50 && !res(); i++) await settle(10);
    await click(byText("button", "Test it"));
    await settle(5);
    expect(db.testNow).toEqual([[3, 3]]);
  });

  it("a server without the test: no switch, and the button only saves", async () => {
    db.caps!.fields = db.caps!.fields.filter((f) => f.key !== "test_on_past_prices");
    await wizard();
    await toStep(6);
    expect(q('[aria-label="Test it on past prices"]')).toBeNull();
    expect(byText("button", "Save")).toBeTruthy();
  });
});

describe("the daily loss cap", () => {
  it("follows the level, and switching it off is a net off: the typed words, then null on the wire", async () => {
    await wizard();
    await toStep(4);
    await click(byText('[data-key="level"] [role="radio"]', "Steady"));
    const range = () => row("daily_loss_pct").querySelector<HTMLInputElement>('input[type="range"]')!;
    expect(range().value).toBe("0.75");
    await click(q('button[aria-label="Daily loss cap: more"]'));
    expect(range().value).toBe("1");
    await click(sw("daily_loss_pct"));
    expect(row("daily_loss_pct").textContent).toContain("keeps buying on a very bad day");
    expect(text()).toContain("11 of 12 nets on");
    await toStep(3);
    await click(byText("button", "Save and test"));
    expect(text()).toContain("Save with 1 safety net off?");
    await type(confirmField(), "turn off");
    await click(confirmBtn());
    await settle(5);
    expect(db.saves[0]).toMatchObject({ p_settings: { level: "conservative", daily_loss_pct: null }, p_confirm: "turn off" });
  });

  it("a server that still sends no default: the level's figure is shown and the row stays closed (off would not be off)", async () => {
    db.caps!.fields = db.caps!.fields.map((f) => (f.key === "daily_loss_pct" ? { ...f, default: null, by_level: false } : f));
    await wizard();
    await toStep(4);
    expect(row("daily_loss_pct").querySelector<HTMLInputElement>(".cp-numf")!.value).toBe("1.5");
    expect(row("daily_loss_pct").hasAttribute("inert")).toBe(true);
  });
});

describe("the summary and the payload", () => {
  it("say what the run does and send only what differs from Kaibo default", () => {
    const caps = capsWith("all");
    const eff = effective(caps, { level: "aggressive", run_end_pct: null, universe_exclude: ["XOM", "CVX", "OXY"] });
    expect(summary(caps, eff)).toBe("Buys up to 30 stocks of the S&P 500 minus 3 by Trend momentum, once a week, while SPY is above its 200-day average; "
      + "sells a stock when it leaves the top 20% or its trend breaks; never sells everything on a fall (run end off); no stock above 20%, no sector above 40%.");
    expect(payload(caps, { level: "aggressive", max_name_pct: 20, run_end_pct: 21 })).toEqual({ level: "aggressive", run_end_pct: 21 });
    expect(payload(caps, {})).toEqual({});
  });

  it.each([["at its setting", { code: "22023", message: "at most 25% with this rule", hint: "max_sector_pct" }, "One sector: at most 25% with this rule"],
    ["with no setting named", { code: "KB409", message: "stale", hint: "5" }, "Someone saved version 5 in between"]])("on a phone a refusal closes the review sheet, so the reason %s is in sight", async (_n, refuse, says) => {
    wide(false);
    await dashboard();
    await click(byText("button", "Review and save"));
    expect(q('[role="dialog"]')).not.toBeNull();
    db.refuse = refuse;
    await click(byText("button", "Save as version 4 and test"));
    await settle(400);
    expect(q('[role="dialog"]')).toBeNull();
    expect(text()).toContain(says);
  });
});
