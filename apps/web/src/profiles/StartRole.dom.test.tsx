// @vitest-environment jsdom
// The start question: side run or main run. When both are possible the choice shows, nothing is chosen for her, and the
// button names what is sent. With no run in progress a main run sells nothing, so it carries no warning; when kaibo can't
// tell whether one is in progress, no main run starts.
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { all, client, doing, mount, q, reducedMotionOn, settle, type, unmount } from "../a11y/dom";
import { Onboarding } from "../pages/Onboarding";
import { paperRun } from "../pages/testkit";
import { StartCustom } from "./custom/StartCustom";
import type { Capabilities } from "./types";
import { useProfileStart } from "./useStart";

const rec = vi.hoisted(() => ({
  save: vi.fn(async (a: Record<string, unknown>) => ({ id: 9, kind: a.kind, name: a.name, version: 1, settings: a.settings, saved: true })),
  main: vi.fn(async (..._a: unknown[]) => ({ queued: true })), side: vi.fn(async (..._a: unknown[]) => ({ id: 3 })),
  runs: { fail: false, n: 0 },
}));
vi.mock("../lib/api", async () => {
  const kit = await import("../pages/testkit-api");
  const never = () => new Promise<never>(() => {});
  return { ...kit, optionalRpc: never, api: new Proxy({}, { get: (_t, k) => (k === "runs" ? () => { rec.runs.n++; return rec.runs.fail ? Promise.reject(new Error("down")) : never(); } : never) }) };
});
vi.mock("./rpc", async (orig) => {
  const real = await orig<typeof import("./rpc")>();
  const never = () => new Promise<never>(() => {});
  return { ...real, profilesRpc: { capabilities: never, list: async () => [], sideList: async () => [], runProfile: never, save: rec.save, newRun: rec.main, sideStart: rec.side } };
});

const caps = (side: boolean): Capabilities => ({ version: 1, kinds: [], always_on: [], side_runs: side, fields: [
  { key: "market_filter", group: "market_filter", label: "Market filter", help: "", warning: null, type: "bool", options: null, min: null, max: null,
    step: null, unit: null, off_ok: true, is_net: false, default: true, by_level: false, kinds: ["flexible", "custom"], live: true, main_run_only: false }] });
const seeds = (side: boolean, runs: unknown[] | null = []) => [...(runs ? [{ key: ["runs"], data: runs }] : []), { key: ["profileCaps"], data: caps(side) },
  { key: ["profiles"], data: [] }, { key: ["health"], data: { heartbeat: [], pending_commands: [] } }];
const page = () => (document.body.textContent ?? "").replace(/\s+/g, " ").trim();
const button = (t: string) => all<HTMLButtonElement>("button").find((b) => b.textContent === t || !!b.textContent?.startsWith(`${t} · $`));
const click = async (t: string | HTMLElement) => {
  const b = typeof t === "string" ? button(t) : t;
  if (!b) throw new Error(`no button "${t}" in ${page().slice(0, 300)}`);
  await doing(() => { b.click(); }); await settle();
};
const custom = <StartCustom id={42} version={1} dirty={false} />;
const KINDS = ["kaibo default", "Guided", "Flexible", "Custom"] as const;
async function open(kind: (typeof KINDS)[number], side: boolean) {
  if (kind === "Custom") { await mount(custom, { seeds: seeds(side) }); await settle(); return; }
  await mount(<Onboarding />, { path: "/start", route: "/start", seeds: seeds(side) });
  await settle();
  await click(all<HTMLButtonElement>('[role="radio"]').find((r) => r.querySelector(".pf-name")?.textContent === kind)!);
  await click("Next");
}
const last = () => q<HTMLButtonElement>(".pf-foot .primary, .pf-foot .destructive")!;
const chosen = () => all('.pf-role [role="radio"]').filter((b) => b.getAttribute("aria-checked") === "true").map((b) => b.textContent);
const NO_WARNING = () => { expect(q(".pf-foot")!.textContent).not.toMatch(/sells|ends/i); expect(q(".startover-warn")).toBeNull(); expect(q(".destructive")).toBeNull(); };

beforeEach(() => { reducedMotionOn(); rec.save.mockClear(); rec.main.mockClear(); rec.side.mockClear(); rec.runs.fail = false; rec.runs.n = 0; });
afterEach(async () => { await unmount(); });

describe.each(KINDS)("%s, no run in progress", (kind) => {
  const id = kind === "Custom" ? 42 : 9;
  it("side runs live: the choice shows and is hers; nothing can be sent before it", async () => {
    await open(kind, true);
    await type("#pf-pot", "5000");
    expect(button("Side run")!.disabled).toBe(false);
    expect(button("Main run")!.disabled).toBe(false);
    expect(chosen()).toEqual([]);
    expect(last().disabled).toBe(true);
    expect(page()).toContain("Choose where it runs: Side run or Main run.");
    NO_WARNING();
  });
  it("side runs live, Side run: the button says it, and only a side run is sent", async () => {
    await open(kind, true);
    await type("#pf-pot", "5000");
    await click("Side run");
    expect(chosen()).toEqual(["Side run"]);
    expect(page()).toContain("Simulated, not sent to Alpaca, not tested. No main run is started.");
    expect(page()).not.toContain("at the next open");
    await click("Start as a side run");
    expect(rec.side.mock.calls).toEqual([[id, 5000, expect.any(String)]]);
    expect(rec.main).not.toHaveBeenCalled();
  });
  it("side runs live, Main run: a normal choice without a warning, and only a main run is sent", async () => {
    await open(kind, true);
    await type("#pf-pot", "5000");
    await click("Main run");
    NO_WARNING();
    expect(page()).toContain("kaibo starts it at the next open.");
    await click("Start as the main run");
    expect(rec.main.mock.calls).toEqual([[5000, null, expect.any(String), id, "none"]]);
    expect(rec.side).not.toHaveBeenCalled();
  });
  it("no side runs on this server: only a main run is possible, and the button says so", async () => {
    await open(kind, false);
    expect(q(".pf-role")).toBeNull();
    await type("#pf-pot", "5000");
    NO_WARNING();
    await click("Start as the main run");
    expect(rec.main).toHaveBeenCalledTimes(1);
    expect(rec.side).not.toHaveBeenCalled();
  });
});

describe("what is known late", () => {
  it("side runs become possible while the page is open: the main run is no longer chosen for her", async () => {
    await mount(custom, { seeds: seeds(false) });
    await type("#pf-pot", "5000");
    expect(last().textContent).toBe("Start as the main run · $5,000");
    await doing(() => { client.setQueryData(["profileCaps"], caps(true)); });
    await settle();
    expect(chosen()).toEqual([]);
    expect(last().disabled).toBe(true);
  });
  it("the runs are still loading: no main run starts as if nothing ran; then the run in progress shows its warning", async () => {
    await mount(custom, { seeds: seeds(true, null) });
    await type("#pf-pot", "5000");
    await click("Main run");
    expect(last().disabled).toBe(true);
    expect(page()).toContain("Checking whether a run is in progress…");
    await doing(() => { client.setQueryData(["runs"], [paperRun({ id: 1, label: "Paper 1", started_on: "2026-11-16" })]); });
    await settle();
    expect(last().className).toBe("destructive");
    expect(q(".startover-warn")).not.toBeNull();
    expect(rec.main).not.toHaveBeenCalled();
  });
  it("the runs can't be read: no main run, said in words, with Try again; a side run can still start", async () => {
    rec.runs.fail = true;
    await mount(custom, { seeds: seeds(true, null) });
    await settle(20);
    await type("#pf-pot", "5000");
    await click("Main run");
    expect(last().disabled).toBe(true);
    expect(page()).toContain("kaibo can't read your runs right now, so it can't say what a main run would sell.");
    const n = rec.runs.n;
    await click("Try again");
    expect(rec.runs.n).toBe(n + 1);
    await click("Side run");
    await click("Start as a side run");
    expect(rec.side).toHaveBeenCalledTimes(1);
    expect(rec.main).not.toHaveBeenCalled();
  });
  it("the run ends while Side run was chosen for her: it asks, it never becomes a main run", async () => {
    await mount(custom, { seeds: seeds(true, [paperRun({ id: 1, label: "Paper 1", started_on: "2026-11-16" })]) });
    expect(chosen()).toEqual(["Side run"]);
    await doing(() => { client.setQueryData(["runs"], []); });
    await settle();
    expect(chosen()).toEqual([]);
    expect(last().disabled).toBe(true);
  });
});

it("Flexible with the filter off says so on both buttons", async () => {
  await open("Flexible", true);
  await click(q<HTMLButtonElement>('[role="switch"]')!);
  await click("Switch it off");
  await settle(300);
  await type("#pf-pot", "5000");
  await click("Side run");
  expect(last().textContent).toBe("Start as a side run · $5,000 · filter off");
  await click("Main run");
  expect(last().textContent).toBe("Start as the main run · $5,000 · filter off");
});

describe("W8-8: the pot is sent as it was typed", () => {
  it("$12,345 stays $12,345 when the field is left; the button names it and that is sent", async () => {
    await open("Guided", false);
    await type("#pf-pot", "12345");
    await doing(() => { q<HTMLInputElement>("#pf-pot")!.dispatchEvent(new FocusEvent("focusout", { bubbles: true })); });
    expect(q<HTMLInputElement>("#pf-pot")!.value).toBe("$12,345");
    expect(last().textContent).toBe("Start as the main run · $12,345");
    await doing(() => { last().click(); }); await settle();
    expect(rec.main.mock.calls[0][0]).toBe(12345);
  });
  it.each(["50", "999", "100001", "12345.67"])("%s is refused in words, never changed for her", async (typed) => {
    await open("Guided", false);
    await type("#pf-pot", typed);
    await doing(() => { q<HTMLInputElement>("#pf-pot")!.dispatchEvent(new FocusEvent("focusout", { bubbles: true })); });
    expect(page()).toContain("The pot must be $1,000 to $100,000.");
    expect(last().disabled).toBe(true);
    expect(q<HTMLInputElement>("#pf-pot")!.value.replace(/\D/g, "")).toBe(typed.replace(/\D/g, ""));
  });
});

it("the owner left before the answer came: it takes them nowhere", async () => {
  const went = vi.fn(), Hook = () => { const s = useProfileStart(went); go = () => s.start.mutate({ kind: "custom", settings: {}, amount: 5000, role: "side" }); return null; };
  let go = () => {}, answer!: (v: { id: number }) => void;
  await mount(<Hook />, { seeds: seeds(true) as never });
  rec.side.mockImplementationOnce(() => new Promise((r) => { answer = r; }));
  await doing(() => go()); await settle();
  await unmount();
  await doing(() => answer({ id: 3 })); await settle();
  expect(went).not.toHaveBeenCalled();
  await mount(<Hook />, { seeds: seeds(true) as never });
  await doing(() => go()); await settle();
  expect(went).toHaveBeenCalledTimes(1);
});

it("a side run started again after a lost answer, and over since: the old one is not taken for the new one (R43-WEB-3)", async () => {
  const went = vi.fn(), Hook = () => { const s = useProfileStart(went); go = () => s.start.mutate({ kind: "custom", settings: {}, amount: 5000, role: "side" }); return null; };
  let go = () => {};
  await mount(<Hook />, { seeds: seeds(true) as never });
  rec.side.mockImplementationOnce(async () => ({ id: 3, status: "stopped" }) as never).mockImplementationOnce(async () => ({ id: 4, status: "active" }) as never);
  await doing(() => go()); await settle();
  const keys = rec.side.mock.calls.map((c) => c[2]);
  expect(keys).toHaveLength(2); expect(new Set(keys).size).toBe(2);
  expect(went).toHaveBeenCalledTimes(1);
});
