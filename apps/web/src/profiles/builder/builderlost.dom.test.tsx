// @vitest-environment jsdom
// W10-2 (audit 8, round 3): the answer to a save is lost. The server here is migration 0103's kb_profile_save: a key it has
// seen answers with the profile and `saved: false`; another base version than the newest is refused (KB409).
import { Navigate, Outlet, Route, useLocation } from "react-router-dom";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { all, client, doing, mount, q, reducedMotionOn, settle, unmount } from "../../a11y/dom";
import type { ProfileDetail, SaveArgs } from "../custom/contract";
import { profileKey } from "../custom/useCaps";
import { profileWith } from "../custom/testkit-custom";
import { forgetDrafts } from "./drafts";
import { builderCaps } from "./testkit-builder";

const db = vi.hoisted(() => ({ profile: null as ProfileDetail | null, keys: [] as string[], saves: [] as SaveArgs[], lose: "" as "" | "answer" | "all", readFails: false, gone: false, listNow: ["AAPL", "KO", "MSFT", "NVDA", "XOM"] }));
vi.mock("../custom/profilesRpc", () => ({ profilesRpc: {
  capabilities: async () => builderCaps(), trials: async () => [], testNow: async () => null,
  profile: async () => { if (db.gone) throw Object.assign(new Error("no such profile"), { code: "P0002" }); if (db.readFails) throw new Error("Failed to fetch"); return db.profile; },
  save: async (a: SaveArgs) => {
    db.saves.push(a);
    const how = db.lose; db.lose = "";
    if (how === "all") throw Object.assign(new TypeError("Failed to fetch"), { code: "" });
    let r = { ...db.profile!, saved: false, level_change_queued: false };
    if (!db.keys.includes(a.p_idem)) {
      if (a.p_base_version !== null && a.p_base_version !== db.profile!.version) throw Object.assign(new Error("stale"), { code: "KB409", hint: String(db.profile!.version) });
      db.keys.push(a.p_idem);
      db.profile = profileWith(a.p_settings.universe === "list" ? { universe_symbols: db.listNow, ...a.p_settings } : a.p_settings, { id: 3, name: a.p_name, version: (a.p_base_version ?? 0) + 1, updated_at: "2026-12-23T10:00:00Z" });
      r = { ...db.profile, saved: true, level_change_queued: false };
    }
    if (how === "answer") throw Object.assign(new TypeError("Failed to fetch"), { code: "" });
    return r;
  },
} }));
vi.mock("../rpc", async (orig) => ({ ...(await orig<object>()), profilesRpc: { list: async () => [], capabilities: async () => builderCaps(), sides: async () => [] } }));
vi.mock("../../lib/api", async () => import("../../pages/testkit-api"));
vi.mock("../../lib/rulesRpc", () => ({ rulesRpc: { rules: async () => ({ budget: { limit: 3, used: 0, left: 3 }, rules: [], lists: [] }), rule: async () => null } }));
const { EditBuilder, NewBuilder, SavedRule } = await import("./index");

let at = "", state: unknown = null;
function Where() { const l = useLocation(); at = l.pathname; state = l.state; return null; }
const text = () => (document.body.textContent ?? "").replace(/\s+/g, " ");
const click = async (e?: Element | null) => { await doing(() => { if (!e) throw new Error("no such element"); (e as HTMLElement).click(); }); await settle(10); };
const save = () => click(all("button").find((b) => b.textContent === "Save rule"));
const step = (s: string) => click(all("button").find((b) => new RegExp(s).test(b.getAttribute("aria-label") ?? b.textContent ?? "")));
const reread = async () => { await doing(async () => { await client.refetchQueries({ queryKey: profileKey(3) }); }); await settle(10); };
const open = async (path = "/profiles/custom/3/edit?s=stop") => {
  await mount(<Outlet />, { path, route: "/", seeds: [{ key: ["runs"], data: [] }],
    children: <><Route path="/profiles/custom" element={<><Where /><NewBuilder /></>} /><Route path="/profiles/custom/:id" element={<Where />} /><Route path="/profiles/custom/:id/edit" element={<><Where /><EditBuilder /></>} /></> });
  await settle(10);
};
const openSaved = async (st: unknown) => {
  await mount(<Outlet />, { path: "/go", route: "/", seeds: [{ key: ["runs"], data: [] }],
    children: <><Route path="/go" element={<Navigate replace to="/profiles/custom/3" state={st} />} /><Route path="/profiles/custom/:id" element={<SavedRule />} /></> });
  await settle(20);
};
/** the stop switched on, then the last step */
const change = async () => { await click(q('[data-key="stop_loss_pct"] [role="switch"], [role="switch"]')); await step("^Skip to review"); };
const keys = () => new Set(db.saves.map((s) => s.p_idem)).size;

beforeEach(() => {
  reducedMotionOn(); forgetDrafts(); localStorage.clear();
  window.matchMedia = ((query: string) => ({ matches: /prefers-reduced-motion|min-width: 761px/.test(query), media: query, onchange: null, addEventListener() {}, removeEventListener() {}, addListener() {}, removeListener() {}, dispatchEvent: () => false })) as typeof window.matchMedia;
  Object.assign(db, { profile: profileWith({}, { id: 3, name: "Calm risers", version: 3 }), keys: [], saves: [], lose: "", readFails: false, gone: false });
});
afterEach(async () => { await unmount(); });

it("the address of a deleted rule says so, on its page and in the builder", async () => {
  db.gone = true;
  await open("/profiles/custom/3/edit");
  expect(text()).toContain("This rule no longer exists."); expect(text()).not.toContain("couldn't load");
  await unmount();
  await openSaved(null);
  expect(text()).toContain("This rule no longer exists."); expect(text()).not.toContain("couldn't load");
});
it("\"Version 3 saved\" stands only beside version 3", async () => {
  await openSaved({ saved: 3 });
  expect(text()).toContain("Version 3 saved");
  await unmount();
  await openSaved({ saved: 2 }); // Back, to the page of an earlier save
  expect(text()).not.toContain("Version 2 saved");
});
it("stored, answer lost, the rule can be read: the page finds it saved by itself and goes on", async () => {
  await open(); await change();
  db.lose = "answer";
  await save(); await settle(20);
  expect(at).toBe("/profiles/custom/3"); expect(state).toEqual({ saved: 4 }); expect(db.saves).toHaveLength(1);
});
it("stored, answer lost, nothing can be read: the draft stays, the retry keeps its key and claims no conflict", async () => {
  await open(); await change();
  db.lose = "answer"; db.readFails = true;
  await save();
  expect(at).toBe("/profiles/custom/3/edit"); expect(text()).toContain("No answer came: the profile may already be saved.");
  await save();
  expect(keys()).toBe(1); expect(at).toBe("/profiles/custom/3"); expect(db.profile!.version).toBe(4);
});
it("a new rule whose save was lost is stored once", async () => {
  await open("/profiles/custom?d=x&s=stop"); await change();
  db.lose = "answer";
  await save();
  expect(at).toBe("/profiles/custom");
  await save();
  expect(keys()).toBe(1); expect(at).toBe("/profiles/custom/3");
});
it("saved elsewhere while a draft is open here: not taken over in silence, the server says so", async () => {
  await open(); await change();
  db.profile = profileWith({ max_names: 12 }, { id: 3, version: 4 });
  await reread(); await save();
  expect(db.saves[0].p_base_version).toBe(3);
  expect(text()).toContain("Someone saved version 4 in between"); expect(at).toBe("/profiles/custom/3/edit");
});
it("saved elsewhere with nothing touched here: the page builds on the newer version", async () => {
  await open("/profiles/custom/3/edit?s=review");
  db.profile = profileWith({ max_names: 12 }, { id: 3, version: 4 });
  await reread(); expect(text()).toContain("Version 4");
  await step("^Stop loss|Stop loss"); await change(); await save();
  expect(db.saves[0]).toMatchObject({ p_base_version: 4, p_settings: { max_names: 12 } });
});
it("never arrived: the retry saves it once, with the same key", async () => {
  await open(); await change();
  db.lose = "all";
  await save(); await save();
  expect(keys()).toBe(1); expect(db.profile!.version).toBe(4); expect(at).toBe("/profiles/custom/3");
});
const edit = async () => { await step("Stop loss"); await click(q('[data-key="stop_loss_pct"] [role="switch"], [role="switch"]')); await step("^Skip to review"); };
it("own save stored, answer lost, then an edit: the next save has its own key and goes on top of it", async () => {
  await open(); await change();
  db.lose = "answer"; db.readFails = true;
  await save(); await edit();
  db.readFails = false;
  await save();
  expect(db.saves.map((s) => s.p_base_version)).toEqual([3, 3, 4]); expect(db.profile!.version).toBe(5); expect(at).toBe("/profiles/custom/3");
});
it("answer lost, an edit, and another device's version on the server: that one is still a conflict", async () => {
  await open(); await change();
  db.lose = "all"; db.readFails = true;
  await save(); await edit();
  db.readFails = false; db.profile = profileWith({ max_names: 12 }, { id: 3, version: 4 });
  await save();
  expect(text()).toContain("Someone saved version 4 in between"); expect(at).toBe("/profiles/custom/3/edit");
});
it("stored, answer lost, another device saved after it: that version is not called ours, and the draft stays", async () => {
  await open(); await change();
  db.lose = "answer"; db.readFails = true;
  await save();
  db.profile = profileWith({ max_names: 12 }, { id: 3, version: 5 });
  await save();
  expect(text()).toContain("Your save is stored, but version 5 was saved after it on another device."); expect(at).toBe("/profiles/custom/3/edit");
});
it("a rule on a list: the builder's save leaves the copy to the server, and a lost answer is no conflict", async () => {
  db.profile = profileWith({ universe: "list", universe_list_id: 4, universe_symbols: ["AAPL", "CVX", "KO", "MSFT", "NVDA"] }, { id: 3, version: 3 });
  await open(); await change();
  db.lose = "answer"; db.readFails = true;
  await save(); await save();
  expect(db.saves[0].p_settings).toMatchObject({ universe: "list", universe_list_id: 4 }); expect(db.saves[0].p_settings).not.toHaveProperty("universe_symbols");
  expect(keys()).toBe(1); expect(at).toBe("/profiles/custom/3"); expect(db.profile!.settings.universe_symbols).toEqual(db.listNow);
});

it("a rule deleted meanwhile is not shown as one to start (R43-WEB-1)", async () => {
  await openSaved(null);
  expect(text()).toContain("Start on paper");
  db.gone = true; await reread();
  expect(text()).toContain("This rule no longer exists.");
  expect(text()).not.toContain("Start on paper");
  db.gone = false; db.readFails = true; await reread(); // a later read that fails does not bring it back
  expect(text()).toContain("This rule no longer exists.");
});
it("a saved change is read again by the side run that plays the rule (R43-WEB-2)", async () => {
  await open(); await change();
  client.setQueryData(["sideRuns"], []); client.setQueryData(["sideRun", 3], {});
  await save();
  expect([["sideRuns"], ["sideRun", 3]].map((k) => client.getQueryState(k)?.isInvalidated)).toEqual([true, true]);
});

it("offline, a list saved since the library was read is not said to be gone", async () => {
  const { noListYet } = await import("./idea");
  expect(["paused", "fetching", "idle"].map((fetchStatus) => noListYet("Drinks", null, { fetchStatus, isError: false }))).toEqual(["failed", "wait", "gone"]);
});
