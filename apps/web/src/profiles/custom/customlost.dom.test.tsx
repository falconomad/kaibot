// @vitest-environment jsdom
// W10-2 (audit 8, round 3): the answer to a Custom save is lost. The server here is migration 0103's kb_profile_save: a key it
// has seen answers with the profile and `saved: false`; another base version than the newest is refused (KB409).
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { all, client, doing, mount, reducedMotionOn, settle, unmount } from "../../a11y/dom";
import type { ProfileDetail, SaveArgs } from "./contract";
import { forgetDrafts } from "../builder/drafts";
import { profileKey } from "./useCaps";
import { useLocation } from "react-router-dom";
import { capsWith, profileWith } from "./testkit-custom";

const db = vi.hoisted(() => ({ profile: null as ProfileDetail | null, keys: [] as string[], saves: [] as SaveArgs[], lose: "" as "" | "answer" | "all", readFails: false }));
vi.mock("./profilesRpc", () => ({ profilesRpc: {
  capabilities: async () => capsWith("all"), trials: async () => null, testNow: async () => null,
  profile: async () => { if (db.readFails) throw new Error("Failed to fetch"); return db.profile; },
  save: async (a: SaveArgs) => {
    db.saves.push(a);
    const how = db.lose; db.lose = "";
    if (how === "all") throw Object.assign(new TypeError("Failed to fetch"), { code: "" });
    let r = { ...db.profile!, saved: false, level_change_queued: false };
    if (!db.keys.includes(a.p_idem)) {
      if (a.p_base_version !== null && a.p_base_version !== db.profile!.version) throw Object.assign(new Error("stale"), { code: "KB409", hint: String(db.profile!.version) });
      db.keys.push(a.p_idem);
      db.profile = profileWith(a.p_settings, { id: 3, name: a.p_name, version: (a.p_base_version ?? 0) + 1, updated_at: "2026-12-23T10:00:00Z" });
      r = { ...db.profile, saved: true, level_change_queued: false };
    }
    if (how === "answer") throw Object.assign(new TypeError("Failed to fetch"), { code: "" });
    return r;
  },
} }));
vi.mock("../../lib/api", async () => import("../../pages/testkit-api"));
const { EditBuilder, SavedRule } = await import("../builder");

const text = () => (document.body.textContent ?? "").replace(/\s+/g, " ");
const byText = (sel: string, t: string | RegExp) => all(sel).find((e) => (typeof t === "string" ? e.textContent?.trim() === t : t.test(e.textContent ?? "")));
const click = async (el: Element | undefined) => { await doing(() => { if (!el) throw new Error("no such element in " + text().slice(0, 300)); (el as HTMLElement).click(); }); await settle(10); };
function Where() { const l = useLocation(); return <i id="where">{l.pathname}</i>; }
const where = () => document.getElementById("where")!.textContent;
const Pages = () => <><Where />{useLocation().pathname.endsWith("/edit") ? <EditBuilder /> : <SavedRule />}</>;
const step = (name: string) => click(byText(".bld-rail button", new RegExp(`^${name}`)));
const set = async (when: string) => { await step("Buying"); await click(byText('[role="radio"]', when)); await step("Review"); };
const open = async () => {
  db.profile = profileWith();
  await mount(<Pages />, { path: "/profiles/custom/3/edit?s=buying", route: "/profiles/custom/:id/*", seeds: [{ key: ["runs"], data: [] }] });
  await settle(10);
  await set("Monthly");
};
const save = () => click(byText("button", "Save rule"));
const keys = () => db.saves.map((s) => s.p_idem);

beforeEach(() => {
  reducedMotionOn(); localStorage.clear(); forgetDrafts();
  window.matchMedia = ((query: string) => ({ matches: /prefers-reduced-motion|min-width: 761px/.test(query), media: query, onchange: null, addEventListener() {}, removeEventListener() {}, addListener() {}, removeListener() {}, dispatchEvent: () => false })) as typeof window.matchMedia;
  db.keys = []; db.saves = []; db.lose = ""; db.readFails = false;
});
afterEach(async () => { await unmount(); });

it("stored, answer lost, the rule not readable either: the retry keeps the key and claims no conflict", async () => {
  await open();
  db.lose = "answer"; db.readFails = true;
  await save();
  expect(text()).toContain("No answer came: the profile may already be saved.");
  expect(where()).toBe("/profiles/custom/3/edit"); // the draft is still here
  await save();
  expect(new Set(keys()).size).toBe(1);
  expect(text()).not.toContain("in between");
  expect(where()).toBe("/profiles/custom/3");
  expect(db.profile!.version).toBe(4);
});
it("stored, answer lost, the rule can be read: the page finds it saved by itself", async () => {
  await open();
  db.lose = "answer";
  await save(); await settle(20);
  expect(db.saves).toHaveLength(1);
  expect(where()).toBe("/profiles/custom/3");
  expect(text()).toMatch(/Version 4 saved/);
});
it("never arrived: the retry saves it once, with the same key", async () => {
  await open();
  db.lose = "all";
  await save(); await save();
  expect(new Set(keys()).size).toBe(1);
  expect(db.profile!.version).toBe(4);
});
it("an edit after the lost answer is another save, with a key of its own", async () => {
  await open();
  db.lose = "all"; db.readFails = true;
  await save(); await set("Weekly"); await save();
  expect(new Set(keys()).size).toBe(2);
});
it("a coded refusal ends the save: the next press has a new key", async () => {
  await open();
  db.profile = profileWith({ max_names: 12 }, { version: 4 });
  await save(); await save();
  expect(text()).toContain("Someone saved version 4 in between");
  expect(new Set(keys()).size).toBe(2);
});
it("saved elsewhere while a draft is open here: it is not taken over in silence, the server says so", async () => {
  await open();
  db.profile = profileWith({ max_names: 12 }, { version: 4 });
  await doing(async () => { await client.refetchQueries({ queryKey: profileKey(3) }); }); await settle(10);
  await save();
  expect(db.saves[0].p_base_version).toBe(3);
  expect(text()).toContain("Someone saved version 4 in between");
});
