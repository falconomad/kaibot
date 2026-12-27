// @vitest-environment jsdom
// Audit loop, round 22 (the phones': apps/mobile/src/__tests__/auditloop22.test.tsx). R22-APP-1: an account that never had
// a run goes from the start page through Custom to its first run, on the app's own routes.
import { Outlet, Route, useLocation, useNavigate } from "react-router-dom";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { all, client, doing, mount, q, reducedMotionOn, settle, type, unmount } from "./a11y/dom";
import { Shell } from "./components/Shell";
import { Onboarding } from "./pages/Onboarding";
import { emptyOverview, paperRun } from "./pages/testkit";
import { forgetDrafts } from "./profiles/builder/drafts";
import { builderCaps } from "./profiles/builder/testkit-builder";
import type { ProfileField } from "./profiles/custom/contract";
import { Slider } from "./profiles/custom/inputs";
import { profileWith } from "./profiles/custom/testkit-custom";

const db = vi.hoisted(() => ({ runs: [] as unknown[] | Error, waiting: [] as unknown[], started: [] as unknown[][], saved: 0 }));
vi.mock("./lib/api", async () => {
  const kit = await import("./pages/testkit-api") as Record<string, unknown> & { api: Record<string, unknown> };
  return { ...kit, api: new Proxy({}, { get: (_t, k: string) => k === "runs" ? async () => { if (db.runs instanceof Error) throw db.runs; return db.runs; }
    : k === "health" ? async () => ({ heartbeat: [], events: [], pending_commands: db.waiting }) : k === "overview" ? async () => emptyOverview(paperRun({ id: 1 })) : kit.api[k] }) };
});
vi.mock("./lib/rulesRpc", () => ({ rulesRpc: { rules: async () => ({ budget: { limit: 3, used: 0, left: 3 }, rules: [], lists: [] }), rule: async () => null } }));
vi.mock("./profiles/custom/profilesRpc", () => ({ profilesRpc: { capabilities: async () => builderCaps(), profile: async () => profileWith({}, { id: 7, version: 1, name: "Mine" }), trials: async () => [], testNow: async () => null,
  save: async () => { db.saved++; return { id: 7, version: 1, saved: true }; } } }));
vi.mock("./profiles/rpc", async (orig) => ({ ...(await orig<object>()), profilesRpc: { capabilities: async () => builderCaps(), list: async () => [], sideList: async () => [], runProfile: async () => null,
  newRun: async (...a: unknown[]) => { db.started.push(a); db.waiting = [{ kind: "new_run", ts: "2026-12-27T10:00:00Z", payload: {} }]; return { queued: true }; } } }));
const { EditBuilder, NewBuilder, SavedRule } = await import("./profiles/builder");

let at = "", go: (to: string | number) => void = () => {};
function Where() { const l = useLocation(), nav = useNavigate(); at = l.pathname + l.search; go = (to) => { void nav(to as string); }; return null; }
/** the shell and the start page beside it, as in main.tsx */
const open = async (path: string) => {
  await mount(<><Where /><Outlet /></>, { path, route: "/", children: <><Route element={<Shell />}><Route index element={<p>Home</p>} /><Route path="rule/rules" element={<p>Rules</p>} /><Route path="settings" element={<p>Settings</p>} /><Route path="side/:id" element={<p>Side</p>} />
    <Route path="profiles/custom" element={<NewBuilder />} /><Route path="profiles/custom/:id" element={<SavedRule />} /><Route path="profiles/custom/:id/edit" element={<EditBuilder />} /></Route>
    <Route path="start" element={<Onboarding />} /></> });
  await settle(30);
};
const press = async (name: RegExp) => { const b = all<HTMLElement>("button, a").find((x) => name.test(x.textContent!.trim())); if (!b) throw new Error(`no ${name} in: ${document.body.textContent}`); await doing(() => { b.click(); }); await settle(20); };
const title = () => q("h1")?.textContent;
beforeEach(() => { reducedMotionOn(); forgetDrafts(); localStorage.clear(); Object.assign(db, { runs: [], waiting: [], started: [], saved: 0 }); });
afterEach(async () => { await unmount(); });

it("Custom, all twelve steps, a reload in the middle, save, the rule's page, start", async () => {
  await open("/"); expect(at).toBe("/start"); for (let i = 0; i < 50 && !q("[role=radio]"); i++) await settle(20);
  await doing(() => { all("[role=radio]").find((x) => /Custom/.test(x.textContent!))!.click(); }); await press(/^Next: set it up$/);
  expect(at).toMatch(/^\/profiles\/custom\?d=/); expect(q("header.top .pill")!.textContent).toBe("PAPER"); expect(q(".credit")).not.toBeNull();
  expect(document.body.textContent).not.toMatch(/Checking|Engine/);
  await press(/^Next: /); await press(/^Next: /); const here = at, step = title();
  await open(here); expect(title()).toBe(step); // a reload
  while (all("button").some((b) => /^Next: /.test(b.textContent!))) await press(/^Next: /);
  await press(/^Save rule$/); await settle(1_100);
  expect(db.saved).toBe(1); expect(at).toBe("/profiles/custom/7"); expect(title()).toBe("Mine");
  await open(at); expect(title()).toBe("Mine"); // a reload
  await press(/^Edit$/); expect(at).toMatch(/^\/profiles\/custom\/7\/edit/); await doing(() => go(-1)); await settle(20);
  await press(/^Start on paper$/); await type("#pf-pot", "5000"); await press(/^Start (?!on paper)/);
  expect(db.started).toHaveLength(1);
  await settle(20); expect(at).toBe("/start"); expect(title()).toBe("Your first run is queued");
});
it("Back: the builder's own at its first step, and the browser's, lead to the start page", async () => {
  await open("/start"); await doing(() => go("/profiles/custom")); await settle(30); const one = title();
  await press(/^Next: /); await doing(() => go(-1)); await settle(20); expect(title()).toBe(one);
  await doing(() => go(-1)); await settle(20); expect(at).toBe("/start");
  await doing(() => go(1)); await settle(20); await press(/^Back$/); expect(at).toBe("/start");
});
it("every other page still leads to the start", async () => { for (const p of ["/", "/rule/rules", "/settings", "/side/3"]) { await open(p); expect(at).toBe("/start"); } });
it("a list of runs that could not be read is not \"no run\": the page says so and tries again", async () => {
  db.runs = new Error("boom"); await open("/profiles/custom");
  expect(at).toBe("/profiles/custom"); expect(document.body.textContent).toMatch(/Your runs/);
  db.runs = []; await press(/again/i); expect(at).toMatch(/^\/profiles\/custom\?d=/); expect(q(".bld")).not.toBeNull();
  db.runs = new Error("boom"); await doing(async () => { await client.refetchQueries({ queryKey: ["runs"] }); }); await settle(20); expect(q(".bld")).not.toBeNull(); // read once: the page stays
});
it("the first run arrives while the builder is open: the same step, in the whole frame", async () => {
  await open("/profiles/custom"); await press(/^Next: /); const step = title(), here = at; expect(q("header .chip")).toBeNull();
  db.runs = [paperRun({ id: 1 })]; await doing(async () => { await client.refetchQueries({ queryKey: ["runs"] }); }); await settle(50);
  expect(at).toBe(here); expect(title()).toBe(step); expect(q("header .chip")).not.toBeNull();
});
it.each([["check_jump_max", 12.5, "12.5%"], ["max_name_pct", 12, "12% of the pot"], ["max_names", 30, "30 names"]])("the builder's slider says its unit once: %s", async (key, value, words) => {
  const f = { key, type: "number", label: "x", min: 1, max: 50, step: 0.5, unit: key === "max_names" ? "names" : "%" } as unknown as ProfileField;
  await mount(<Slider f={f} value={value} disabled={false} onValue={() => {}} onBad={() => {}} labelId="x" />);
  expect(q("[type=range]")!.getAttribute("aria-valuetext")).toBe(words);
});
