// @vitest-environment jsdom
// The second look at the builder (23 Dec 2026): a save is stored once whatever happens in between, nothing the owner asked for
// is dropped without a word, and a number nobody can see never holds up Save. The list of rules here holds what was stored.
import { Outlet, Route, useLocation, useNavigate } from "react-router-dom";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { all, client, doing, mount, q, reducedMotionOn, settle, unmount } from "../../a11y/dom";
import type { Capabilities, ProfileDetail, SaveArgs } from "../custom/contract";
import { capsWith, profileWith } from "../custom/testkit-custom";
import { PK } from "../rpc";
import { draftOf, drafts, editKey, forgetDrafts, keepDraft } from "./drafts";
import { withBuilder } from "./fields";
import { startDraft } from "./idea";
import { builderCaps } from "./testkit-builder";

const db = vi.hoisted(() => ({ began: null as number | null, caps: null as unknown as Capabilities, rules: [] as ProfileDetail[], keys: new Map<string, number>(), saves: [] as SaveArgs[], lose: false, losing: 0 }));
vi.mock("../custom/profilesRpc", () => ({ profilesRpc: {
  capabilities: async () => db.caps, trials: async () => [], testNow: async () => null,
  profile: async (id: number) => db.rules.find((r) => r.id === id) ?? null,
  save: async (a: SaveArgs) => {
    db.saves.push(a);
    const lost = db.lose || (db.losing > 0 && --db.losing === 0); db.lose = false;
    if (!a.p_name.trim()) throw Object.assign(new Error("a name"), { code: "22023", hint: "name" });
    let id = db.keys.get(a.p_idem), saved = false;
    if (id === undefined) {
      const old = db.rules.find((r) => r.id === a.p_id);
      if (old && a.p_base_version !== old.version) throw Object.assign(new Error("stale"), { code: "KB409", hint: String(old.version) });
      if (!old && db.rules.some((r) => r.name === a.p_name)) throw Object.assign(new Error("another profile has this name"), { code: "23505", hint: "name" });
      id = old?.id ?? db.rules.length + 1; saved = true; db.keys.set(a.p_idem, id);
      db.rules = [...db.rules.filter((r) => r.id !== id), profileWith(a.p_settings, { id, name: a.p_name, version: (old?.version ?? 0) + 1 })];
    }
    if (lost) throw Object.assign(new TypeError("Failed to fetch"), { code: "" });
    return { ...db.rules.find((r) => r.id === id)!, saved, level_change_queued: false };
  },
} }));
vi.mock("../rpc", async (orig) => ({ ...(await orig<object>()), profilesRpc: { list: async () => db.rules, capabilities: async () => db.caps, sides: async () => [], runProfile: async () => (db.began === null ? null : { run_id: 9, profile: { started_version: db.began } }) } }));
vi.mock("../../lib/api", async () => import("../../pages/testkit-api"));
vi.mock("../../lib/rulesRpc", () => ({ rulesRpc: { rules: async () => ({ budget: { limit: 3, used: 0, left: 3 }, rules: [], lists: [] }), rule: async () => null } }));
const { EditBuilder, NewBuilder, SavedRule } = await import("./index");

let at = "", goBack = () => {}, goTo = (_to: string) => {};
function Where() { const l = useLocation(), nav = useNavigate(); at = l.pathname + l.search; goBack = () => { void nav(-1); }; goTo = (to) => { void nav(to); }; return null; }
const text = () => (document.body.textContent ?? "").replace(/\s+/g, " ");
const click = async (e?: Element | null) => { await doing(() => { if (!e) throw new Error("no such element"); (e as HTMLElement).click(); }); await settle(10); };
const button = (r: RegExp) => all("button").find((b) => r.test(b.getAttribute("aria-label") ?? b.textContent ?? ""));
const save = () => click(button(/^Save rule/));
const type = async (e: Element | null, v: string) => { await doing(() => { Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, "value")!.set!.call(e, v); e!.dispatchEvent(new Event("input", { bubbles: true })); }); await settle(10); };
const open = async (path: string) => {
  await mount(<Outlet />, { path, route: "/", seeds: [{ key: ["runs"], data: [] }],
    children: <><Route path="/profiles/custom" element={<><Where /><NewBuilder /></>} /><Route path="/profiles/custom/:id" element={<><Where /><SavedRule /></>} /><Route path="/profiles/custom/:id/edit" element={<><Where /><EditBuilder /></>} /></> });
  await settle(10);
};
/** The page is loaded again: only what is on the device is left. */
const reload = async (path: string) => { await unmount(); forgetDrafts(); await open(path); };
const keys = () => new Set(db.saves.map((s) => s.p_idem)).size;
const NEW = "/profiles/custom?d=x&s=review";

beforeEach(() => {
  reducedMotionOn(); forgetDrafts(); localStorage.clear();
  window.matchMedia = ((query: string) => ({ matches: /prefers-reduced-motion|min-width: 761px/.test(query), media: query, onchange: null, addEventListener() {}, removeEventListener() {}, addListener() {}, removeListener() {}, dispatchEvent: () => false })) as typeof window.matchMedia;
  Object.assign(db, { began: null, caps: builderCaps(), rules: [], keys: new Map(), saves: [], lose: false, losing: 0 });
});
afterEach(async () => { await unmount(); });

it("an unnamed rule, answer lost, then the list is read again: the same name and key, one rule", async () => {
  await open(NEW); db.lose = true;
  await save();
  await doing(() => { void client.refetchQueries({ queryKey: PK.list }); }); await settle(20);
  expect(client.getQueryData(PK.list)).toHaveLength(1);
  await save();
  expect(db.rules.map((r) => r.name)).toEqual(["Steady risers"]); expect(keys()).toBe(1); expect(at).toBe("/profiles/custom/1");
});
it("an unnamed rule, answer lost, then the page is loaded again: still one rule", async () => {
  await open(NEW); db.lose = true;
  await save(); await reload(NEW); await save();
  expect(db.rules).toHaveLength(1); expect(keys()).toBe(1); expect(at).toBe("/profiles/custom/1"); expect(drafts()).toEqual([]);
});
it("the first press sends the name on the screen, also straight after opening", async () => {
  db.rules = [profileWith({}, { id: 1, name: "Steady risers", version: 1 })];
  await open(NEW); await doing(() => { client.setQueryData(PK.list, db.rules); }); await settle(10);
  const shown = (q('input[maxlength="40"]') as HTMLInputElement).value;
  await save();
  expect(shown).toBe("Steady risers 2"); expect(db.saves[0].p_name).toBe(shown);
});
it("the name was taken on another device meanwhile: the next free name, and it can be saved", async () => {
  await open(NEW); db.rules = [profileWith({}, { id: 1, name: "Steady risers", version: 1 })]; // made on another device meanwhile
  await save(); await doing(() => { void client.refetchQueries({ queryKey: PK.list }); }); await settle(20);
  expect((q('input[maxlength="40"]') as HTMLInputElement).value).toBe("Steady risers 2");
  await save();
  expect(db.rules.map((r) => r.name)).toEqual(["Steady risers", "Steady risers 2"]);
});
it("answer lost, then an edit and a new name: the edit is the next version of that one rule", async () => {
  await open(NEW); db.lose = true; await save();
  await click(button(/^Size|Size/)); await click(all('[data-key="level"] [role="radio"]')[0]); await click(button(/^Skip to review/));
  await type(q('input[maxlength="40"]'), "Other"); await save();
  expect(db.rules).toHaveLength(1); expect(db.rules[0]).toMatchObject({ name: "Other", version: 2, settings: { level: "conservative" } }); expect(at).toBe("/profiles/custom/1");
});
it("... and that answer is lost too: the next press finds it stored", async () => {
  await open(NEW); db.lose = true; await save();
  await type(q('input[maxlength="40"]'), "Other"); db.losing = 2; await save(); expect(at).toContain("d=x"); await save();
  expect(db.rules).toHaveLength(1); expect(db.rules[0]).toMatchObject({ name: "Other", version: 2 }); expect(at).toBe("/profiles/custom/1");
});
it("... and the page is loaded again: the new name is still there, both lost saves are known as this device's own", async () => {
  await open(NEW); db.lose = true; await save();
  await type(q('input[maxlength="40"]'), "Other"); await click(button(/^Size|Size/)); await click(q('[data-key="max_names"] .cp-stp')); await click(button(/^Skip to review/)); db.losing = 2; await save(); await reload(NEW);
  expect((q('input[maxlength="40"]') as HTMLInputElement).value).toBe("Other");
  await click(button(/^Size|Size/)); await click(all('[data-key="level"] [role="radio"]')[0]); await click(button(/^Skip to review/)); await save();
  expect(db.rules).toHaveLength(1); expect(db.rules[0]).toMatchObject({ name: "Other", version: 3, settings: { level: "conservative", max_names: 29 } });
});
it("answer lost, and another device went on with that rule: said, with where to go, nothing overwritten", async () => {
  await open(NEW); db.lose = true; await save();
  db.rules = [profileWith({ max_names: 7 }, { id: 1, name: "Steady risers", version: 2 })];
  await type(q('input[maxlength="40"]'), "Other"); await save();
  expect(text()).toContain("Open that rule under My rules"); expect(db.rules[0]).toMatchObject({ version: 2, settings: { max_names: 7 } }); expect(draftOf("x")).not.toBeNull();
});
const TAB = (over: object = {}) => ({ key: "x", id: null, base: null, name: null, settings: {}, step: "review" as const, seen: 12, ...over });
it("the same unnamed draft in two tabs, saved in the other one without an answer: this tab stores no second rule", async () => {
  keepDraft(TAB()); await open(NEW);
  // the other tab's save: stored, its answer lost, its key kept with the draft
  db.keys.set("other", 1); db.rules = [profileWith({}, { id: 1, name: "Steady risers", version: 1 })];
  await doing(() => { localStorage.setItem("kb.builder.drafts.v1", JSON.stringify([{ ...TAB({ name: "Steady risers", sent: { key: "other", what: "", name: "Steady risers", settings: {}, confirm: null } }), at: "x" }])); window.dispatchEvent(new StorageEvent("storage", { key: "kb.builder.drafts.v1" })); }); await settle(10);
  await click(button(/^Size|Size/)); expect(draftOf("x")?.sent?.key).toBe("other"); // a change here leaves the other tab's key alone
  await click(button(/^Skip to review/)); await save(); await save().catch(() => {});
  expect(db.rules).toHaveLength(1); expect(at).toBe("/profiles/custom/1");
});
it("a save that asks for the typed words and is given up: the name still follows the settings", async () => {
  await open("/profiles/custom?d=x&s=nets"); await click(q('[data-key="net_watchdog"] [role="switch"]')); await click(button(/^Skip to review/)); await save();
  expect(db.saves).toHaveLength(0); expect(draftOf("x")?.name).toBeNull();
});
it("a number typed key by key and out of range at the end: the one from before stays, not a piece of it", async () => {
  await open("/profiles/custom?d=x&s=size");
  const box = () => q('[data-key="max_names"] .cp-numf') as HTMLInputElement;
  for (const v of ["9", "90", "900"]) await type(box(), v);
  expect(box().value).toBe("900"); expect(box().getAttribute("aria-invalid")).toBe("true"); expect(draftOf("x")?.settings.max_names).toBe(30);
  await type(box(), "12"); expect(draftOf("x")?.settings.max_names).toBe(12);
  await click(button(/^Skip to review/)); await save(); expect(db.saves[0].p_settings).toEqual({ max_names: 12 });
});
it("today's server: a stop and signals it cannot take are named on the first step and at Review, and the name goes", async () => {
  db.caps = capsWith("all"); // without 0113 to 0120
  const caps = withBuilder(db.caps), to = startDraft(caps, { rule: "own_rule", own_signal: "calm", own_weight: 100, stop_loss_pct: 8, max_names: 12 }, "Calm leaders");
  await open(to);
  expect(text()).toContain('Not in this rule yet: signal "Calmest", stop loss 8%.'); expect(text()).not.toContain("Calm leaders");
  await click(button(/^Skip to review/));
  expect(text()).toContain('Not in this rule yet: signal "Calmest"');
  expect(drafts()[0].settings).toEqual({ max_names: 12 });
});
it("a server that takes everything: nothing is said and the name stays", async () => {
  await open(startDraft(builderCaps(), { rule: "own_rule", own_signal: "calm", own_weight: 100, stop_loss_pct: 8 }, "Calm leaders"));
  expect(text()).not.toContain("Not in this rule yet"); expect(text()).toContain("Calm leaders");
});
it("how bold it is can be changed on Size, and Review says it", async () => {
  db.rules = [profileWith({ level: "aggressive" }, { id: 1, name: "Mine", version: 1 })];
  await open("/profiles/custom/1/edit?s=size");
  expect(q('[data-key="level"] [aria-checked="true"]')?.textContent).toContain("Hunter");
  await click(all('[data-key="level"] [role="radio"]')[0]); await click(button(/^Skip to review/));
  expect(text()).toContain("Steady: up to 30 stocks");
  await save();
  expect(db.saves[0].p_settings).toEqual({ level: "conservative" });
});
it("a number out of range goes with its step: Save is not held up by something nobody sees", async () => {
  await open("/profiles/custom?d=x&s=size");
  await type(q('[data-key="max_names"] .cp-numf'), "900");
  expect(q('[data-key="max_names"] .cp-numf')?.getAttribute("aria-invalid")).toBe("true");
  await click(button(/^Skip to review/));
  expect(text()).not.toContain("marked in red"); await save();
  expect(db.saves[0].p_settings).toEqual({});
});
it("changes made to an older version stay after a reload, and the page says so", async () => {
  db.rules = [profileWith({ max_names: 12 }, { id: 1, name: "Mine", version: 4 })];
  keepDraft({ key: editKey(1), id: 1, base: 3, name: "Mine", settings: { max_names: 8 }, step: "review", seen: 12 });
  await open("/profiles/custom/1/edit?s=review");
  expect(text()).toContain("These changes were made to version 3. Version 4 was saved after that"); expect(text()).toContain("up to 8 stocks");
  await reload("/profiles/custom/1/edit?s=review");
  expect(text()).toContain("These changes were made to version 3.");
  await click(button(/^Use version 4 instead/));
  expect(text()).toContain("up to 12 stocks"); expect(text()).not.toContain("These changes were made"); expect(draftOf(editKey(1))).toBeNull();
});
it("a change that was stored, answer lost, page loaded again: the finished draft is gone", async () => {
  db.rules = [profileWith({ max_names: 8 }, { id: 1, name: "Mine", version: 4 })];
  keepDraft({ key: editKey(1), id: 1, base: 3, name: "Mine", settings: { max_names: 8 }, step: "review", seen: 12 });
  await open("/profiles/custom/1/edit?s=review");
  expect(text()).not.toContain("These changes were made"); expect(text()).toContain("Version 4"); expect(draftOf(editKey(1))).toBeNull();
});
it("going back to an earlier version asks first while changes are not saved", async () => {
  const v = (version: number, settings: object) => ({ version, settings, created_at: "2026-12-20T20:00:00Z" });
  db.rules = [profileWith({ max_names: 12 }, { id: 1, name: "Mine", version: 2, versions: [v(2, { max_names: 12 }), v(1, {})] as never })];
  keepDraft({ key: editKey(1), id: 1, base: 2, name: "Mine", settings: { max_names: 8 }, step: "size", seen: 12 });
  await open("/profiles/custom/1");
  await click(button(/^Go back to version 1/));
  expect(at).toBe("/profiles/custom/1"); expect(draftOf(editKey(1))?.settings).toEqual({ max_names: 8 });
  await click(button(/^Drop them and go back/));
  expect(at).toContain("/profiles/custom/1/edit"); expect(draftOf(editKey(1))?.settings).toEqual({});
});
it("two tabs: neither puts its old list of drafts over the other's", async () => {
  const d = { id: null, base: null, name: null, settings: {}, step: "stocks" as const, seen: 1 };
  keepDraft({ ...d, key: "a" });
  localStorage.setItem("kb.builder.drafts.v1", JSON.stringify([{ ...d, key: "b", at: "x" }, ...drafts()])); // the other tab
  keepDraft({ ...d, key: "a", seen: 2 });
  expect(drafts().map((x) => x.key)).toEqual(["a", "b"]);
});
it("a draft saved in another tab: this one says so and does not bring it back", async () => {
  await open("/profiles/custom?d=x&s=size"); await click(button(/^Skip to review/));
  expect(draftOf("x")).not.toBeNull();
  await doing(() => { localStorage.setItem("kb.builder.drafts.v1", "[]"); window.dispatchEvent(new StorageEvent("storage", { key: "kb.builder.drafts.v1" })); }); await settle(10);
  expect(text()).toContain("saved or deleted in another tab"); expect(drafts()).toEqual([]);
});

it("a net at its widest number asks for the typed words, and Keep the nets on puts it back", async () => {
  keepDraft({ key: "x", id: null, base: null, name: "Wide", settings: { max_name_pct: 100, min_cash_pct: 0 }, step: "review", seen: 12 });
  await open(NEW);
  expect(text()).toContain("Safety nets off: 2");
  await save();
  expect(db.saves).toEqual([]);
  await click(button(/^Keep the nets on$/)); await save();
  expect(db.saves[0]).toMatchObject({ p_settings: {}, p_confirm: null });
});
it("figures of an idea that were not taken over are named", async () => {
  await open(startDraft(builderCaps(), {}, null, ["how many stocks (10)"]));
  expect(text()).toContain("Not taken from your words: how many stocks (10). Set it on the steps");
});
it("a new stock list that is not saved is still there after Next and Back, and after a reload; Review says so", async () => {
  await open("/profiles/custom?d=x&s=stocks");
  await click(all("[role=radio], button, input").find((b) => /Make a new list/.test(b.textContent ?? b.getAttribute("aria-label") ?? "")));
  await type(q('input[placeholder="Steady growers"]'), "Mine");
  await click(button(/^Add [A-Z.]+$/));
  const had = draftOf("x")!.list!;
  expect(had).toMatchObject({ edit: null, name: "Mine", open: true }); expect(had.symbols).toHaveLength(1);
  await click(button(/^Next/)); await click(button(/^Back$/));
  expect((q('input[placeholder="Steady growers"]') as HTMLInputElement).value).toBe("Mine");
  await reload(NEW);
  expect(text()).toContain("Your stock list “Mine” is not used yet");
  await reload("/profiles/custom?d=x&s=stocks");
  expect((q('input[placeholder="Steady growers"]') as HTMLInputElement).value).toBe("Mine");
  expect(draftOf("x")!.list).toEqual(had);
});

it("the browser's Back after a new rule is saved opens that rule, never an empty copy of it (R2-APP-5)", async () => {
  await open("/profiles/custom?d=x&s=stop"); await click(button(/^Next/)); await click(button(/^Skip to review/));
  await save();
  expect(at).toBe("/profiles/custom/1");
  for (let i = 0; i < 2; i++) {
    await doing(() => goBack()); await settle(20);
    expect(at).toBe("/profiles/custom/1"); expect(text()).not.toContain("Nothing saved yet"); expect(q("h1")!.textContent).toBe("Steady risers");
  }
  await reload("/profiles/custom?d=x&s=stop"); expect(at).toBe("/profiles/custom/1"); expect(drafts()).toEqual([]);
  await reload("/profiles/custom?d=other&s=stop"); expect(q("h1")!.textContent).toBe("Stop loss"); // another draft is not this one
});

// audit loop 3: every step was an entry of its own, and Back after the save went through all of them (up to 12 presses)
it("a rule saved after some steps: one Back leaves it, and the page before the builder is there", async () => {
  await open("/profiles/custom/9"); // the page before
  await doing(() => { goTo("/profiles/custom?d=x"); }); await settle(10);
  await doing(() => { const b = button(/^Next/) as HTMLElement; b.click(); b.click(); }); await settle(10); // two clicks in one moment are one step
  await click(button(/^Next/)); await click(button(/^Back$/)); await click(button(/^Next/)); await click(button(/^Skip to review/));
  await save();
  expect(at).toBe("/profiles/custom/1"); expect(text()).toContain("Version 1 saved"); expect(drafts()).toEqual([]);
  await doing(() => goBack()); await settle(10);
  expect(at).toBe("/profiles/custom/9");
});

// R3-APP-8: two tabs on one unfinished rule
const inTab2 = async (over: object) => { const d = draftOf("x")!; await doing(() => { localStorage.setItem("kb.builder.drafts.v1", JSON.stringify([{ ...d, ...over, at: "tab 2" }])); window.dispatchEvent(new StorageEvent("storage", { key: "kb.builder.drafts.v1" })); }); await settle(10); };
const pot = () => draftOf("x")?.settings.max_name_pct, OTHER = /^Use the other tab/, SEEN = "This rule was changed in another tab.";
it("another tab changes a rule that has no changes of this one: taken over, and Next leaves it alone", async () => {
  await open("/profiles/custom?d=x&s=size"); await click(button(/^Next/));
  await inTab2({ settings: { max_name_pct: 7 }, name: "Tab two" });
  expect(text()).not.toContain(SEEN);
  await click(button(/^Next/)); expect(pot()).toBe(7); expect(draftOf("x")?.name).toBe("Tab two");
  await click(button(/^Skip to review/)); expect(q<HTMLInputElement>('input[type="text"]')!.value).toBe("Tab two");
  await inTab2({ settings: { max_name_pct: 6 }, name: null }); await click(button(/^Back$/)); expect(pot()).toBe(6); // again and again
});
it("both tabs changed it: said, a step puts nothing back, and she chooses", async () => {
  await open(NEW); await type(q('input[type="text"]'), "Mine");
  await inTab2({ settings: { max_name_pct: 7 }, name: "Tab two" });
  expect(text()).toContain(SEEN);
  await click(button(/^Back$/)); expect([pot(), draftOf("x")?.name]).toEqual([7, "Tab two"]); expect(text()).toContain(SEEN);
  await click(button(OTHER)); expect(text()).not.toContain(SEEN); expect([pot(), draftOf("x")?.name]).toEqual([7, "Tab two"]);
  await click(button(/^Next/)); expect(q<HTMLInputElement>('input[type="text"]')!.value).toBe("Tab two"); expect(pot()).toBe(7);
});
it("both tabs changed it, and she goes on here: a change, and a save, put this tab's in its place", async () => {
  await open(NEW); await type(q('input[type="text"]'), "Mine");
  await inTab2({ settings: { max_name_pct: 7 } });
  await type(q('input[type="text"]'), "Mine 2"); expect(pot()).toBeUndefined(); expect(draftOf("x")?.name).toBe("Mine 2"); expect(text()).not.toContain(SEEN);
  await inTab2({ settings: { max_name_pct: 7 } }); expect(text()).toContain(SEEN);
  await save(); expect(db.saves[0].p_name).toBe("Mine 2"); expect(db.saves[0].p_settings.max_name_pct).not.toBe(7);
});

// audit loop 4 (reviewer's remark): back at the saved rule there is no draft any more, and the other tab was not told
const goneInTab2 = async () => { await doing(() => { localStorage.setItem("kb.builder.drafts.v1", "[]"); window.dispatchEvent(new StorageEvent("storage", { key: "kb.builder.drafts.v1" })); }); await settle(20); };
const inRule1 = (over: object) => keepDraft({ key: editKey(1), id: 1, base: 1, name: "Mine", settings: { max_name_pct: 7 }, step: "review", seen: 12, ...over });
const named = () => q<HTMLInputElement>('input[type="text"]')!.value;
it("another tab sets a changed rule back to the saved one: this tab follows, and a step does not bring the change back", async () => {
  db.rules = [profileWith({ max_name_pct: 5 }, { id: 1, name: "Saved" })]; inRule1({});
  await open("/profiles/custom/1/edit?s=review"); expect(named()).toBe("Mine");
  await goneInTab2(); expect(named()).toBe("Saved"); expect(text()).not.toContain(SEEN);
  await click(button(/^Back$/)); await click(button(/^Next/)); expect(drafts()).toEqual([]); expect(named()).toBe("Saved");
  await type(q('input[type="text"]'), "Again"); expect(draftOf(editKey(1))).toMatchObject({ name: "Again", settings: { max_name_pct: 5 } }); expect(text()).not.toContain(SEEN);
});
it("the same while this tab changed something too: said, and she chooses", async () => {
  db.rules = [profileWith({ max_name_pct: 5 }, { id: 1, name: "Saved" })]; inRule1({});
  await open("/profiles/custom/1/edit?s=review"); await type(q('input[type="text"]'), "Mine 2");
  await goneInTab2(); expect(text()).toContain(SEEN); expect(named()).toBe("Mine 2");
  await click(button(/^Back$/)); expect(drafts()).toEqual([]); await click(button(/^Next/));
  await click(button(OTHER)); expect(named()).toBe("Saved"); expect(text()).not.toContain(SEEN); expect(drafts()).toEqual([]);
});
it("another tab saved the change: this tab goes on with the new version", async () => {
  db.rules = [profileWith({ max_name_pct: 5 }, { id: 1, name: "Saved" })]; inRule1({});
  await open("/profiles/custom/1/edit?s=review");
  db.rules = [profileWith({ max_name_pct: 7 }, { id: 1, name: "Mine", version: 2 })];
  await goneInTab2(); expect(text()).not.toContain(SEEN);
  await type(q('input[type="text"]'), "Third"); await save();
  expect(db.saves[0]).toMatchObject({ p_name: "Third", p_base_version: 2 }); expect(db.saves[0].p_settings.max_name_pct).toBe(7);
});

it("R4-APP-5: a saved rule that no run plays now is not running, whether it ran before or not", async () => {
  db.rules = [profileWith({}, { id: 1, name: "Saved" })];
  await open("/profiles/custom/1"); expect(text()).toContain("Not running · version"); expect(text()).not.toMatch(/not started/i);
});

// Audit loop, round 32: a paper run plays this rule, and the pot is 17.1% below its peak
const running = (settings: ProfileDetail["settings"]) => profileWith({ level: "aggressive", ...settings }, { id: 1, name: "Mine", version: 1, active_run_id: 9 });
const fall = async (line: object = {}, rule?: string) => { await doing(() => { client.setQueryData(["overview", 9], { heartbeat: [{ process: "engine", detail: { multi_day: { ...(rule ? { rules: { [rule]: {} } } : {}), book_line: { run_id: 9, equity: 82_900, peak: 100_000, drawdown_pct: 17.1, end_pct: 27, ended: false, ...line } } } }] }); }); await settle(10); };
const ENDS = "The pot is 17.1% below its peak: with a run end of 13% kaibo ends the paper run in the next session and sells every stock.";
it("R32-APP-1: a run end that the fall has passed is said before Save, and Save says that it ends the run", async () => {
  db.rules = [running({})];
  keepDraft({ key: editKey(1), id: 1, base: 1, name: "Mine", settings: { level: "conservative" }, step: "review", seen: 12 });
  await open("/profiles/custom/1/edit?s=review"); expect(text()).not.toContain("ends the paper run"); // not known yet
  await fall();
  expect(q('[role="alert"]')?.textContent).toBe(ENDS); expect(button(/^Save/)).toMatchObject({ textContent: "Save and end the run", className: "destructive" });
  expect(text()).toContain("Its paper run takes the change from the next session."); expect(text()).not.toContain("start it on the next page");
  await click(button(/^Save/)); expect(db.rules[0]).toMatchObject({ version: 2, settings: { level: "conservative" } });
});
it.each([["the run end is further away", {}, 9, {}], ["no run plays it", { level: "conservative" }, null, {}], ["the run never ends by itself", { run_end_pct: null }, 9, {}],
  ["the run has ended already", { level: "conservative" }, 9, { ended: true }], ["the line is another run's", { level: "conservative" }, 9, { run_id: 8 }]] as const)("R32-APP-1: nothing of it when %s", async (_n, settings, run, line) => {
  db.rules = [{ ...running(settings), active_run_id: run }];
  await open("/profiles/custom/1/edit?s=review"); await fall(line);
  expect(text()).not.toContain("ends the paper run"); expect(button(/^Save/)).toMatchObject({ textContent: "Save rule", className: "primary" });
  expect(text().includes("You pick the pot and start it on the next page.")).toBe(run === null);
  expect(text().includes("Its paper run takes the change from the next session.")).toBe(run !== null && !("ended" in line));
  expect(text().includes("Its paper run has ended: start a new run to use the change.")).toBe("ended" in line);
});
it("R32-APP-2: after a save the pages of its run read the version and the limits again", async () => {
  db.rules = [running({})]; await open("/profiles/custom/1/edit?s=review");
  await fall(); await doing(() => { client.setQueryData(PK.run(9), { profile: null }); }); const before = client.getQueryState(PK.run(9))!.dataUpdateCount;
  await type(q('input[maxlength="40"]'), "Mine too"); await save();
  expect(db.saves).toHaveLength(1); expect(client.getQueryState(PK.run(9))!.dataUpdateCount).toBeGreaterThan(before); // read again at once, the builder reads it too
  expect(client.getQueryState(["overview", 9])?.isInvalidated).toBe(true);
});

// the engine refuses another rule while the run owns stocks (engine/core.py _judge_profile): the saved run end stays in force; a new level goes by its own command
const OWN = { rule: "own_rule", own_signal: "calm", own_weight: 100, stop_loss_pct: 8 };
it.each([["with a typed run end that the fall has passed", { level: "aggressive", run_end_pct: 13 }, {}, false], ["with a level whose run end it has passed", { level: "conservative" }, {}, true],
  ["with such a level, but a run end of the rule's own", { level: "conservative", run_end_pct: 13 }, { run_end_pct: 25 }, false]] as const)("QA of round 32: a built-in rule made one's own, %s", async (_n, to, was, ends) => {
  db.rules = [running(was)];
  keepDraft({ key: editKey(1), id: 1, base: 1, name: "Mine", settings: { ...OWN, ...to }, step: "review", seen: 12 });
  await open("/profiles/custom/1/edit?s=review"); await fall();
  expect(text()).toContain("Start a new run to use the change."); expect(text()).not.toContain("takes the change from the next session"); expect(text()).not.toContain("start it on the next page");
  expect(text().includes("ends the paper run in the next session")).toBe(ends); expect(button(/^Save/)?.textContent).toBe(ends ? "Save and end the run" : "Save rule");
});
// a version with another rule is refused while the run owns stocks, so what is saved last may not be what the run plays
it.each([["it began built in, own signals are saved, the stop is changed", 1, { ...OWN, stop_loss_pct: 5 }, "new"], ["the same with a run end the fall has passed", 1, { ...OWN, run_end_pct: 13 }, "new"],
  ["it began with own signals, back to the built-in version", 2, {}, "new"], ["it began built in, back to that version", 1, {}, "takes"], ["the same with a run end the fall has passed", 1, { run_end_pct: 13 }, "ends"],
  ["it began with own signals, the stop is changed", 2, { ...OWN, stop_loss_pct: 5 }, "takes"]] as const)("QA of round 33, a run whose rule was changed since: %s", async (_n, began, to, want) => {
  const HUNTER = { level: "aggressive" }, v = (version: number, settings: ProfileDetail["settings"]) => ({ version, created_at: "2026-12-20T20:00:00Z", settings, nets_off: [] });
  db.began = began; db.rules = [{ ...running(OWN), version: 2, versions: [v(1, HUNTER), v(2, { ...HUNTER, ...OWN })] }];
  keepDraft({ key: editKey(1), id: 1, base: 2, name: "Mine", settings: { ...HUNTER, ...to }, step: "review", seen: 12 });
  await open("/profiles/custom/1/edit?s=review"); await fall();
  expect(text().includes("Start a new run to use the change.")).toBe(want === "new"); expect(text().includes("Its paper run takes the change from the next session.")).toBe(want !== "new");
  expect(button(/^Save/)?.textContent).toBe(want === "ends" ? "Save and end the run" : "Save rule");
});
// changed while the run owned nothing, the new rule was taken: the engine names the rule it runs
it.each([["the stop is changed", "own_rule", { ...OWN, stop_loss_pct: 5 }, "takes"], ["a run end the fall has passed", "own_rule", { ...OWN, run_end_pct: 13 }, "ends"], ["back to the built-in version with such a run end", "own_rule", { run_end_pct: 13 }, "new"],
  ["refused, the stop is changed", "trend_momentum", { ...OWN, stop_loss_pct: 5 }, "new"], ["refused, a run end the fall has passed", "trend_momentum", { ...OWN, run_end_pct: 13 }, "new"]] as const)("QA of round 34, own signals saved since the start: %s", async (_n, rule, to, want) => {
  const HUNTER = { level: "aggressive" }, v = (version: number, settings: ProfileDetail["settings"]) => ({ version, created_at: "2026-12-20T20:00:00Z", settings, nets_off: [] });
  db.began = 1; db.rules = [{ ...running(OWN), version: 2, versions: [v(1, HUNTER), v(2, { ...HUNTER, ...OWN })] }];
  keepDraft({ key: editKey(1), id: 1, base: 2, name: "Mine", settings: { ...HUNTER, ...to }, step: "review", seen: 12 });
  await open("/profiles/custom/1/edit?s=review"); await fall({}, rule);
  expect(text().includes("Start a new run to use the change.")).toBe(want === "new"); expect(text().includes("Its paper run takes the change from the next session.")).toBe(want !== "new");
  expect(button(/^Save/)?.textContent).toBe(want === "ends" ? "Save and end the run" : "Save rule");
});
it("R33-APP-1: stocks that no rule can have are said on the first step and before Save, unless the rule never buys them", async () => {
  const SAID = "kaibo does not trade CRWV: a rule takes S&P 500 stocks only, one share class of each company. Take it off: a rule with it cannot be saved.";
  const five = { universe: "picked", universe_symbols: ["AAPL", "MSFT", "AMZN", "NVDA", "GOOGL", "CRWV"] };
  for (const [s, more, said] of [["stocks", {}, true], ["review", {}, true], ["checks", {}, false], ["review", { universe_exclude: ["CRWV"] }, false]] as const) {
    db.rules = [profileWith({ ...five, ...more, universe_exclude: [...("universe_exclude" in more ? more.universe_exclude : [])] }, { id: 1, name: "Mine", version: 1 })];
    await open(`/profiles/custom/1/edit?s=${s}`); expect(text().includes(SAID), s).toBe(said); await unmount(); forgetDrafts();
  }
});
