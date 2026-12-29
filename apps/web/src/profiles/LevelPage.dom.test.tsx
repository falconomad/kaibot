// @vitest-environment jsdom
// F2 (#1912, profiles_v1.md 3.3-3.4): Guided has one control (the level), Flexible two (the level and the market
// filter). Saving sends only those keys. The filter switch is live only when the capability list says so.
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { useLocation, useNavigate } from "react-router-dom";
import { all, doing, mount, press, q, reducedMotionOn, settle, type, unmount } from "../a11y/dom";
import { Onboarding } from "../pages/Onboarding";
import type { Capabilities } from "./types";

const rec = vi.hoisted(() => ({
  save: vi.fn(async (a: Record<string, unknown>) => ({ id: 9, kind: a.kind, name: a.name, version: 1, settings: a.settings, saved: true })),
  pNewRun: vi.fn(async (..._a: unknown[]) => ({ queued: true })),
}));
vi.mock("../lib/api", () => import("../pages/testkit-api"));
vi.mock("./rpc", async (orig) => {
  const real = await orig<typeof import("./rpc")>();
  const never = () => new Promise<never>(() => {});
  return { ...real, profilesRpc: { capabilities: never, list: async () => [], runProfile: never, save: rec.save, newRun: rec.pNewRun } };
});

const caps = (live: boolean): Capabilities => ({ version: 1, kinds: [], always_on: [], fields: [
  { key: "market_filter", group: "market_filter", label: "Market filter", help: "", warning: null, type: "bool", options: null, min: null, max: null,
    step: null, unit: null, off_ok: true, is_net: false, default: true, by_level: false, kinds: ["flexible", "custom"], live, main_run_only: false }] });
const seeds = (live = true) => [{ key: ["runs"], data: [] }, { key: ["profileCaps"], data: caps(live) }, { key: ["profiles"], data: [] },
  { key: ["health"], data: { heartbeat: [], pending_commands: [] } }];
const page = () => (document.body.textContent ?? "").replace(/\s+/g, " ").trim();
const button = (t: string) => all<HTMLButtonElement>("button").find((b) => b.textContent === t || !!b.textContent?.startsWith(`${t} · $`));
const click = async (t: string | HTMLElement) => {
  const b = typeof t === "string" ? button(t) : t;
  if (!b) throw new Error(`no button "${t}" in ${page().slice(0, 200)}`);
  await doing(() => { b.click(); }); await settle();
};
async function open(kind: "Guided" | "Flexible", live = true) {
  await mount(<Onboarding />, { path: "/start", route: "/start", seeds: seeds(live) });
  await settle();
  await click(all<HTMLButtonElement>('[role="radio"]').find((r) => r.querySelector(".pf-name")?.textContent === kind)!);
  await click("Next");
}
const facts = () => q(".pf-facts .lc-facts")!.textContent;
/** The controls a person can change on the page (outside the footer): radiogroups count once, switches once. */
const controls = () => [...all(".pf-level-main [role=radiogroup]"), ...all<HTMLButtonElement>(".pf-level-main [role=switch]").filter((b) => !b.disabled)];

beforeEach(() => { reducedMotionOn(); rec.save.mockClear(); rec.pNewRun.mockClear(); });
afterEach(async () => { await unmount(); });

describe("the page of a kind is a place of its own (R2-APP-9)", () => {
  let back = () => {}, at = "";
  function Where() { const nav = useNavigate(), l = useLocation(); back = () => { void nav(-1); }; at = l.pathname + l.search; return null; }
  const start = async (path: string) => { await mount(<><Where /><Onboarding /></>, { path, route: "/start", seeds: seeds(true) }); await settle(); };
  it("the browser's Back goes to the four cards, and the title of the page that came has the focus", async () => {
    await start("/start"); await click(all<HTMLButtonElement>('[role="radio"]')[1]); await click("Next");
    expect(at).toBe("/start?kind=guided"); expect(document.activeElement?.textContent).toBe("How bold?");
    await doing(() => back()); await settle();
    expect(at).toBe("/start"); expect(all('[role="radio"]')).toHaveLength(4); expect(document.activeElement?.id).toBe("pf-h");
    expect(all('[role="radio"]')[1].getAttribute("aria-checked")).toBe("true"); // the choice is still there
  });
  it("opened by its address: the arrow goes to the cards; an address that names no page shows the cards", async () => {
    await start("/start?kind=flexible"); expect(page()).toContain("How bold?");
    await click(q<HTMLButtonElement>(".bk")!); expect(at).toBe("/start"); expect(all('[role="radio"]')).toHaveLength(4);
    await start("/start?kind=constructor"); expect(all('[role="radio"]')).toHaveLength(4);
  });
});

describe("Guided", () => {
  it("one control, the level; its consequences follow it; the rest is locked rows", async () => {
    await open("Guided");
    expect(controls()).toHaveLength(1);
    expect(facts()).toBe("In stocksUp to 60%One stock15% at mostSells all at−21%");
    expect(page()).toContain("It sells everything at 21% below its peak."); // no amount yet: no dollar figure
    await type("#pf-pot", "5000");
    expect(page()).toContain("It sells everything at 21% below its peak: about −$1,050 on $5,000.");
    await click("Hunter");
    expect(facts()).toBe("In stocksUp to 100%One stock20% at mostSells all at−27%");
    // everything else is one row; it opens the whole list, locked
    await click(all<HTMLButtonElement>("button").find((b) => /^12 safety nets locked on/.test(b.textContent ?? ""))!);
    expect(q('[role="dialog"]')!.textContent).toContain("Everything else is kaibo default.");
    expect(q('[role="dialog"]')!.textContent).toContain("On · locked");
    expect(button("Start as the main run")).toBeTruthy();
  });

  it("arrow keys move the dial", async () => {
    await open("Guided");
    q<HTMLButtonElement>("#pf-lv-balanced")!.focus();
    await press("ArrowLeft");
    expect(q("#pf-lv-conservative")!.getAttribute("aria-checked")).toBe("true");
    expect(document.activeElement?.id).toBe("pf-lv-conservative");
  });

  it("starting saves only the level, then queues the run with the profile", async () => {
    await open("Guided");
    await click("Steady");
    await type("#pf-pot", "5000");
    await click("Start as the main run");
    expect(rec.save.mock.calls[0][0]).toMatchObject({ id: null, kind: "guided", name: "Guided", settings: { level: "conservative" } });
    expect(Object.keys(rec.save.mock.calls[0][0].settings as object)).toEqual(["level"]);
    expect(rec.pNewRun.mock.calls[0][3]).toBe(9);
  });
});

describe("Flexible", () => {
  it("two controls; switching the filter off asks first; Keep the filter on keeps it", async () => {
    await open("Flexible");
    expect(controls()).toHaveLength(2);
    const sw = q<HTMLButtonElement>('[role="switch"]')!;
    expect(sw.getAttribute("aria-checked")).toBe("true");
    await click(sw);
    expect(q('[role="dialog"]')!.textContent).toContain("Switch off the market filter?");
    await click("Keep the filter on");
    await settle(300);
    expect(sw.getAttribute("aria-checked")).toBe("true");
    expect(page()).not.toContain("Market filter off");
  });

  it("switched off: the badge, the start label, and the save sends level and market_filter only", async () => {
    await open("Flexible");
    await click(q<HTMLButtonElement>('[role="switch"]')!);
    await click("Switch it off");
    await settle(300);
    expect(q('[role="switch"]')!.getAttribute("aria-checked")).toBe("false");
    expect(page()).toContain("Market filter off");
    await type("#pf-pot", "5000");
    await click("Start as the main run · $5,000 · filter off");
    expect(rec.save.mock.calls[0][0].settings).toEqual({ level: "balanced", market_filter: false });
  });

  it("a refusal after a press without an answer does not say that the run was not started", async () => {
    rec.save.mockImplementationOnce(async () => { throw new Error("fetch failed"); });
    await open("Flexible");
    await click(q<HTMLButtonElement>('[role="switch"]')!);
    await click("Switch it off");
    await settle(300);
    await type("#pf-pot", "5000");
    const alert = () => all('[role="alert"]').map((x) => x.textContent).join(" "), go = "Start as the main run · $5,000 · filter off";
    await click(go);
    rec.save.mockImplementationOnce(async () => { throw Object.assign(new Error("at most 20 profiles"), { code: "54000" }); });
    await click(go);
    expect(alert()).toContain("The new run was not confirmed: you have 20 profiles");
    await click(q<HTMLButtonElement>('[role="switch"]')!);
    expect(alert()).toContain("not confirmed"); // it may have arrived: not cleared
  });

  it("a start without an answer stays open when the page is left: a later no does not say that it was not started", async () => {
    rec.save.mockImplementationOnce(async () => { throw new TypeError("fetch failed"); });
    rec.save.mockImplementationOnce(async () => { throw Object.assign(new Error("too many"), { code: "54000" }); });
    const alert = () => all('[role="alert"]').map((x) => x.textContent).join(" ");
    for (const round of [1, 2]) {
      await open("Flexible");
      await click(q<HTMLButtonElement>('[role="switch"]')!);
      await click("Switch it off");
      await settle(300);
      await type("#pf-pot", "6000");
      await click("Start as the main run · $6,000 · filter off");
      expect(alert(), `press ${round}`).toContain("not confirmed");
      expect(alert(), `press ${round}`).not.toContain("was not started");
    }
  });

  it("the final test of 24 Dec: refused with the filter off, it says what helps, not to press again; the list says off too", async () => {
    rec.save.mockImplementationOnce(async () => { throw Object.assign(new Error("not yet"), { code: "55000", hint: "market_filter" }); });
    await open("Flexible");
    await click(q<HTMLButtonElement>('[role="switch"]')!);
    await click("Switch it off");
    await settle(300);
    await type("#pf-pot", "6500");
    await click("Start as the main run · $6,500 · filter off");
    const alert = () => all('[role="alert"]').map((x) => x.textContent).join(" ");
    expect(alert()).toBe("The run was not started: a run without the market filter waits until that idea has been tested. Switch the filter on to start now.");
    await click(q<HTMLButtonElement>('[role="switch"]')!);
    expect(alert()).toBe("");
  });

  it("filter not live on the server: the switch is greyed, on, and says when it arrives", async () => {
    await open("Flexible", false);
    const sw = q<HTMLButtonElement>('[role="switch"]')!;
    expect(sw.disabled).toBe(true);
    expect(sw.getAttribute("aria-checked")).toBe("true");
    expect(page()).toContain("Switching it off arrives with the next kaibo release.");
    expect(controls()).toHaveLength(1);
  });
});
