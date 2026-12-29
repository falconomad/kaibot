// @vitest-environment jsdom
// Audit 8, round 6, on the web (the phones: apps/mobile/src/__tests__/audit8r6.test.tsx). A run without a booked close, the
// age of the news, a lost connection at the way in, amounts under a cent, settings the engine does not use, and the room
// kept for the bars that stay on the screen.
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import appCss from "./app.css?raw";
import builderCss from "./profiles/builder/builder.css?raw";
import groupCss from "./components/groupcard.css?raw";
import { doing, mount, q, reducedMotionOn, settle, unmount } from "./a11y/dom";
import Headlines from "./components/Headlines";
import { type Book, parseBook } from "./lib/book";
import { signedMoney } from "./lib/fmt";
import { parseMarketNews } from "./lib/headlines";
import { arrowMoney } from "./lib/results";
import { plainError } from "./lib/errorwords";
import { holdingsLine, stopFacts } from "./lib/stopfacts";
import { stopSection } from "./lib/stopwords";
import { Register } from "./pages/Register";
import { MfaCode, SignIn } from "./pages/SignIn";
import CodeEntry from "./pwa/CodeEntry";
import { withBuilder } from "./profiles/builder/fields";
import { dropped } from "./profiles/builder/model";
import { notUsed, versionWords } from "./profiles/builder/words";
import { effective, netsOff, payload, withDailyStop } from "./profiles/custom/model";
import { capsWith } from "./profiles/custom/testkit-custom";

const net = vi.hoisted(() => ({ news: null as unknown, rpc: { data: null as unknown, error: null as unknown }, check: null as null | Error }));
const LOST = { name: "AuthRetryableFetchError", message: "Failed to fetch", status: 0 };
vi.mock("./lib/api", async () => {
  const kit = await import("./pages/testkit-api");
  const lost = async () => ({ data: null, error: LOST });
  return { ...kit, optionalRpc: async () => ({ required: false, ok: true, docs: null }),
    api: new Proxy({}, { get: (_t, k) => (k === "marketNews" ? async () => net.news : k === "inviteCheck" ? async () => { if (net.check) throw net.check; return { ok: true }; } : () => new Promise(() => {})) }),
    supa: { ...kit.supa, rpc: async () => net.rpc, auth: { ...kit.supa.auth, signInWithOtp: lost, verifyOtp: lost, onAuthStateChange: () => ({ data: { subscription: { unsubscribe() {} } } }),
      mfa: { listFactors: async () => ({ data: { totp: [{ id: "f" }] } }), challengeAndVerify: lost } } } };
});
const page = () => (document.body.textContent ?? "").replace(/\s+/g, " ");
const type = (sel: string, value: string) => doing(() => {
  const el = q<HTMLInputElement>(sel)!;
  Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, "value")!.set!.call(el, value);
  el.dispatchEvent(new Event("input", { bubbles: true }));
});
const go = async () => { await doing(() => { q<HTMLButtonElement>("button.primary")!.click(); }); await settle(20); };
beforeEach(() => { reducedMotionOn(); localStorage.clear(); Object.assign(net, { news: null, rpc: { data: null, error: null }, check: null }); });
afterEach(async () => { await unmount(); });

describe("before a run's first booked close", () => {
  const book: Book = parseBook({ run_id: 1, session: null, mtm: null, positions: [], exposure: null, reconciled: null }, 1)!, kinds = { trend_momentum: "target_list" };
  it("the holdings are not known, never \"held no stocks\"", () => {
    const f = stopFacts(book, kinds, ["trend_momentum"], 27);
    expect(f.known).toBe(false);
    expect(holdingsLine(f)).toBe("");
    const p = stopSection(f).p;
    expect(p[0]).toBe("This run's first close is not booked yet, so this page does not say which stocks it holds. The rule running now keeps no stop order at the broker: it sells a stock by its list, at its weekly decision.");
    expect(p[1]).toContain("falls 27% from its peak");
  });
  it("a booked close without stocks is still said", () => {
    expect(holdingsLine(stopFacts({ ...book, session: "2026-12-22" }, kinds))).toBe("It held no stocks at the last close.");
  });
});

describe("the headlines' age", () => {
  const story = { id: 1, symbols: ["TSLA"], headline: "Tesla opens a plant", from: "benzinga", url: null, created_at: new Date().toISOString() };
  const ago = (min: number) => new Date(Date.now() - min * 60_000).toISOString(), late = { state: "stale", text: "Stale · 3 h old" } as const;
  const show = async () => { await mount(<Headlines fresh={late} />); await settle(20); };
  it("the main news just read is not marked by the engine's late poller", async () => {
    net.news = { available: true, as_of: ago(2), items: [story] };
    await show();
    expect(page()).toContain("Tesla opens a plant"); expect(page()).not.toContain("Stale");
  });
  it("the main news read long ago says its own age", async () => {
    net.news = { available: true, as_of: ago(45), items: [story] };
    await show();
    expect(page()).toContain("Stale · 45 min old");
  });
  it("the engine's own headlines keep the poller's note", async () => {
    net.rpc = { data: { items: [{ ...story, source: "alpaca_benzinga", licence: "owner_only" }] }, error: null };
    await show();
    expect(page()).toContain("Stale · 3 h old");
  });
  it("a known source is written as its name, an unknown one as it came", () => {
    const from = (x: string) => parseMarketNews({ items: [{ ...story, from: x }] }, "owner")[0].from;
    expect(["benzinga", "Benzinga", "sec_edgar", "fiscal.ai", ""].map(from)).toEqual(["Benzinga", "Benzinga", "SEC filing", "fiscal.ai", undefined]);
  });
});

// the sign-up with the agreement: signup.dom.test.tsx
describe("no connection on the way in: plain words", () => {
  const alert = () => q('[role="alert"]')?.textContent;
  it("sign-in", async () => { await mount(<SignIn />); await type("#email", "a@example.com"); await go(); expect(alert()).toBe(plainError(LOST)); });
  it("the code from the email", async () => { await mount(<CodeEntry email="a@example.com" />); await type("input", "123456"); await go(); expect(alert()).toBe(plainError(LOST)); });
  it("the second factor", async () => { await mount(<MfaCode session={{ user: { email: "a@example.com", factors: [] } } as never} />); await settle(10); await type("#mfa-code", "123456"); await go(); expect(alert()).toBe(plainError(LOST)); });
  it.each([["the check of the invite", new TypeError("Failed to fetch")], ["the email", null]])("register: %s", async (_n, check) => {
    net.check = check;
    await mount(<Register search="?invite=ABCD" />); await settle(20);
    await type("#name", "Sam"); await type("#email", "a@example.com"); await go();
    expect(alert()).toBe(plainError(LOST));
  });
});

it("an amount under half a cent has no sign and no arrow", () => {
  expect([-0.004, 0.004, 0, -0].map(signedMoney)).toEqual(["$0.00", "$0.00", "$0.00", "$0.00"]);
  expect([-0.004, 0.004].map(arrowMoney)).toEqual(["$0.00", "$0.00"]);
  expect([signedMoney(-0.006), arrowMoney(-0.006), arrowMoney(17.4)]).toEqual(["−$0.01", "▼ −$0.01", "▲ +$17.40"]);
});

describe("a stored setting the engine does not use", () => {
  const caps = withBuilder(capsWith(["level", "max_names", "universe", "universe_sectors", "run_end_pct", "rule"]));
  const s = { max_names: 25, trailing_stop_pct: 12, net_auto_halts: false };
  it("is not said as a fact, not sent, and named", () => {
    expect(effective(caps, s)).toMatchObject({ max_names: 25, trailing_stop_pct: null, net_auto_halts: true });
    expect(netsOff(caps, effective(caps, s))).toEqual([]);
    expect(payload(caps, s, new Set(caps.fields.map((f) => f.key)))).toEqual({ max_names: 25 });
    expect(dropped(caps, s)).toEqual(["trailing stop 12%", "automatic halts off"]);
    expect(notUsed(caps, s, true)).toBe("Saving leaves out trailing stop 12%, automatic halts off: kaibo does not use them yet. Set them again once kaibo does.");
    expect(notUsed(caps, { max_names: 25 }, true)).toBeNull();
    expect(notUsed(caps, { universe: "list", universe_list_id: 4 }, true)).toBe("Saving leaves out your stock list: kaibo does not use it yet. Set it again once kaibo does. Until then this rule picks from the whole S&P 500.");
    expect(versionWords(caps, { max_names: 25 }, s)).toBe("no setting kaibo uses");
  });
  it("a choice goes with the setting it needs: picked stocks nobody reads are not the whole index in silence", () => {
    const x = { universe: "picked", universe_symbols: ["AAPL"] };
    expect(payload(caps, x)).toEqual({}); expect(dropped(caps, x)).toEqual(["your stock list"]);
  });
  it("another rule and a limit that is off are named too", () => {
    expect(dropped(withBuilder(capsWith(["level"])), { rule: "mom_12_1_band", run_end_pct: null })).toEqual(["the rule 12-1 momentum band", "run end off"]);
  });
  it("the daily loss cap a run uses stays in the save although its row is closed; one the server does not read is named", () => {
    const old = (live: string[]) => { const c = capsWith(live); return withBuilder(withDailyStop({ ...c, fields: c.fields.map((f) => (f.key === "daily_loss_pct" ? { ...f, default: null, by_level: false } : f)) })); };
    const used = old(["level", "daily_loss_pct"]), not = old(["level"]);
    expect(payload(used, { daily_loss_pct: 1 })).toEqual({ daily_loss_pct: 1 }); expect(dropped(used, { daily_loss_pct: 1 })).toEqual([]);
    expect(payload(not, { daily_loss_pct: 1 })).toEqual({}); expect(dropped(not, { daily_loss_pct: 1 })).toEqual(["daily loss cap 1%"]);
  });
});

it("the page keeps a focused control clear of the header, the halt bar, the tab bar and the builder's own bar", () => {
  expect(appCss).toContain("html { scroll-padding: calc(var(--hdr, 0px) + var(--sp-2)) 0 var(--sp-2); }");
  expect(appCss).toContain("html { scroll-padding-bottom: calc(var(--tab-item) + var(--sp-6) + env(safe-area-inset-bottom)); }");
  expect(appCss).toContain("html:has(.haltbar-wrap) { scroll-padding-top:");
  expect(appCss).toMatch(/header\.top :is\(a, button, select\), \.haltbar\) \{ scroll-margin:/); // a focus on the header moves nothing
  expect(builderCss.match(/html:has\(\.bld-foot\) \{ scroll-padding-bottom/g)).toHaveLength(2);
  expect(groupCss).not.toContain("scroll-margin-top"); // the header's room is kept once
});
