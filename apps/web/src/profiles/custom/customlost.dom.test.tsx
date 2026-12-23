// @vitest-environment jsdom
// W10-2 (audit 8, round 3): the answer to a Custom save is lost. The server here is migration 0103's kb_profile_save: a key it
// has seen answers with the profile and `saved: false`; another base version than the newest is refused (KB409).
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { all, client, doing, mount, reducedMotionOn, settle, unmount } from "../../a11y/dom";
import type { ProfileDetail, SaveArgs } from "./contract";
import { profileKey } from "./useCaps";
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
const { CustomDashboard } = await import("./CustomPage");

const text = () => (document.body.textContent ?? "").replace(/\s+/g, " ");
const byText = (sel: string, t: string | RegExp) => all(sel).find((e) => (typeof t === "string" ? e.textContent?.trim() === t : t.test(e.textContent ?? "")));
const click = async (el: Element | undefined) => { await doing(() => { if (!el) throw new Error("no such element in " + text().slice(0, 300)); (el as HTMLElement).click(); }); await settle(10); };
const open = async () => {
  db.profile = profileWith();
  await mount(<CustomDashboard />, { path: "/profiles/custom/3", route: "/profiles/custom/:id", seeds: [{ key: ["runs"], data: [] }] });
  await settle(10);
  await click(byText('nav[aria-label="Groups"] button', /^How it buys/));
  await click(byText('[role="radio"]', "Monthly"));
};
const save = () => click(byText("button", /^Save as version/));
const keys = () => db.saves.map((s) => s.p_idem);

beforeEach(() => {
  reducedMotionOn();
  window.matchMedia = ((query: string) => ({ matches: /prefers-reduced-motion|min-width: 761px/.test(query), media: query, onchange: null, addEventListener() {}, removeEventListener() {}, addListener() {}, removeListener() {}, dispatchEvent: () => false })) as typeof window.matchMedia;
  db.keys = []; db.saves = []; db.lose = ""; db.readFails = false;
});
afterEach(async () => { await unmount(); });

it("stored, answer lost, the profile not readable either: the retry keeps the key, claims no conflict, and later saves work", async () => {
  await open();
  db.lose = "answer"; db.readFails = true;
  await save();
  expect(text()).toContain("No answer came: the profile may already be saved.");
  expect(text()).not.toContain("could not be saved");
  expect(byText('[role="radio"]', "Monthly")!.getAttribute("aria-checked")).toBe("true"); // the draft is still here
  await save();
  expect(new Set(keys()).size).toBe(1);
  expect(text()).not.toContain("in between");
  expect(text()).toMatch(/Version 4 saved/);
  await click(byText('[role="radio"]', "Weekly"));
  await click(byText("button", /^Save as version 5/));
  expect(db.saves[2].p_base_version).toBe(4);
  expect(keys()[2]).not.toBe(keys()[0]);
  expect(db.profile!.version).toBe(5);
});
it("stored, answer lost, the profile can be read: the page finds it saved by itself", async () => {
  await open();
  db.lose = "answer";
  await save(); await settle(20);
  expect(text()).toMatch(/Version 4 saved/);
  expect(byText("button", /^Save as version 5/)).toBeTruthy();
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
  await save();
  await click(byText('[role="radio"]', "Weekly"));
  await click(byText('nav[aria-label="Groups"] button', /^Limits/));
  await save();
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
it("saved elsewhere with nothing touched here: the page shows the newer version", async () => {
  await open();
  await click(byText('[role="radio"]', "Weekly"));
  db.profile = profileWith({ max_names: 12 }, { version: 4 });
  await doing(async () => { await client.refetchQueries({ queryKey: profileKey(3) }); }); await settle(10);
  expect(byText("button", /^Save as version 5/)).toBeTruthy();
  expect(text()).toContain("0 changes");
});
const buys = () => click(byText('nav[aria-label="Groups"] button', /^How it buys/));
const fewer = async () => { await buys(); await click(byText('[role="radio"]', "Weekly")); await click(byText('[role="radio"]', /12-1|12 month|12-month/i)); };
const reread = async () => { await doing(async () => { await client.refetchQueries({ queryKey: profileKey(3) }); }); await settle(10); };
it("own save stored, answer lost, then an edit, and the profile cannot be read: the next save goes on top of it", async () => {
  await open();
  db.lose = "answer"; db.readFails = true;
  await save();
  await fewer();
  db.readFails = false;
  await save();
  expect(text()).not.toContain("in between");
  expect(text()).toMatch(/Version 5 saved/);
  expect(db.saves.map((s) => s.p_base_version)).toEqual([3, 3, 4]);
  expect(db.profile!.settings).toEqual(db.saves[1].p_settings);
});
it("own save stored, answer lost, then an edit, and the profile is read after that: it is the version below, the draft stays", async () => {
  await open();
  db.lose = "answer"; db.readFails = true;
  await save();
  await click(byText('[role="radio"]', "Weekly")); // back to what version 3 had: still an edit of version 4
  db.readFails = false;
  await reread();
  expect(byText('[role="radio"]', "Weekly")!.getAttribute("aria-checked")).toBe("true");
  expect(byText("button", /^Save as version 5/)).toBeTruthy();
  await save();
  expect(db.saves[1].p_base_version).toBe(4);
  expect(text()).toMatch(/Version 5 saved/);
});
it("answer lost, an edit, and another device's version on the server: that one is still a conflict", async () => {
  await open();
  db.lose = "all"; db.readFails = true;
  await save();
  await fewer();
  db.readFails = false; db.profile = profileWith({ max_names: 12 }, { version: 4 });
  await save();
  expect(text()).toContain("Someone saved version 4 in between");
  expect(db.saves).toHaveLength(2);
});
it("stored, answer lost, another device saved after it: the retry does not call that version ours, and the draft stays", async () => {
  await open();
  db.lose = "answer"; db.readFails = true;
  await save();
  db.profile = profileWith({ max_names: 12 }, { version: 5 });
  await save();
  expect(new Set(keys()).size).toBe(1);
  expect(text()).toContain("Your save is stored, but version 5 was saved after it on another device.");
  expect(text()).not.toMatch(/Version 5 saved/);
  expect(byText('[role="radio"]', "Monthly")!.getAttribute("aria-checked")).toBe("true");
  await save();
  expect(text()).toContain("Someone saved version 5 in between");
  expect(db.profile!.version).toBe(5);
});
it("stored, answer lost, found by reading again; another device then goes back, and the same settings are saved once more: a new save, not the old answer", async () => {
  await open();
  db.lose = "answer";
  await save();
  await settle(10);
  expect(text()).toMatch(/Version 4 saved/);
  db.profile = profileWith({}, { version: 5 });
  await reread();
  expect(byText("button", /^Save as version 6/)).toBeTruthy();
  await buys(); await click(byText('[role="radio"]', "Monthly"));
  await save();
  expect(new Set(keys()).size).toBe(2);
  expect(text()).toMatch(/Version 6 saved/);
  expect(text()).not.toContain("saved after it on another device");
  expect(db.profile!.settings).toEqual(db.saves[1].p_settings);
});
it("the same after an edit in between: the lost save became the version below, and its key is used up", async () => {
  await open();
  db.lose = "answer"; db.readFails = true;
  await save();
  await click(byText('[role="radio"]', "Weekly"));
  db.readFails = false;
  await reread();
  await click(byText('[role="radio"]', "Monthly")); // as stored: nothing to save
  db.profile = profileWith({}, { version: 5 });
  await reread();
  await click(byText('[role="radio"]', "Monthly"));
  await save();
  expect(new Set(keys()).size).toBe(2);
  expect(text()).toMatch(/Version 6 saved/);
});
