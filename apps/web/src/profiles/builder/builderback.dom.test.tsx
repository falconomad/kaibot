// @vitest-environment jsdom
// R21-APP-2: the browser's Back goes one step back in the builder, down to the step it was opened on, and then leaves it. Every way in.
import { Outlet, Route, useLocation, useNavigate } from "react-router-dom";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { all, doing, mount, q, reducedMotionOn, settle, unmount } from "../../a11y/dom";
import { profileWith } from "../custom/testkit-custom";
import { forgetDrafts, keepDraft } from "./drafts";
import { builderCaps } from "./testkit-builder";

vi.mock("../custom/profilesRpc", () => ({ profilesRpc: { capabilities: async () => builderCaps(), profile: async () => profileWith({}, { id: 7, version: 1 }), trials: async () => [], testNow: async () => null } }));
vi.mock("../rpc", async (orig) => ({ ...(await orig<object>()), profilesRpc: { list: async () => [], capabilities: async () => builderCaps(), sides: async () => [] } }));
vi.mock("../../lib/api", async () => import("../../pages/testkit-api"));
vi.mock("../../lib/rulesRpc", () => ({ rulesRpc: { rules: async () => ({ budget: { limit: 3, used: 0, left: 3 }, rules: [], lists: [] }), rule: async () => null } }));
const { EditBuilder, NewBuilder, SavedRule } = await import("./index");

let at = "", go: (to: string | number) => void = () => {};
function Where() { const l = useLocation(), nav = useNavigate(); at = l.pathname + l.search; go = (to) => { void nav(to as string); }; return null; }
const press = async (name: RegExp) => { await doing(() => { all<HTMLElement>("button, a").find((b) => name.test(b.textContent!.trim()))!.click(); }); await settle(10); };
const to = async (x: string | number) => { await doing(() => go(x)); await settle(10); };
const open = async (path: string) => {
  await mount(<><Where /><Outlet /></>, { path, route: "/", seeds: [{ key: ["runs"], data: [] }], children: <><Route path="/rule/rules" element={<p>Rules</p>} />
    <Route path="/profiles/custom" element={<NewBuilder />} /><Route path="/profiles/custom/:id" element={<SavedRule />} /><Route path="/profiles/custom/:id/edit" element={<EditBuilder />} /></> });
  await settle(10);
};
const title = () => q("h1")?.textContent;
beforeEach(() => { reducedMotionOn(); forgetDrafts(); localStorage.clear(); });
afterEach(async () => { await unmount(); });

const backTo = async (steps: (string | undefined)[], out: string) => { for (const t of steps) { await to(-1); expect(title()).toBe(t); } await to(-1); expect(at).toBe(out); };
it("Edit on a saved rule: two steps on, two Backs to the first, the third to the rule's page", async () => {
  await open("/profiles/custom/7"); await press(/^Edit$/); const one = title();
  await press(/^Next: /); const two = title(); expect(two).not.toBe(one); await press(/^Next: /);
  await backTo([two, one], "/profiles/custom/7");
});
it("Go on editing opens the step it was left at, and Back comes to that step again", async () => {
  keepDraft({ key: "rule-7", id: 7, base: 1, name: "x", settings: { max_names: 9 }, step: "checks", seen: 12, from: null, sent: null, missed: [], left: [], list: null });
  await open("/profiles/custom/7"); await press(/^Go on editing$/); const one = title();
  await press(/^Next: /); expect(title()).not.toBe(one);
  await backTo([one], "/profiles/custom/7");
});
it.each(["/profiles/custom", "/profiles/custom?d=abcdefgh", "/profiles/custom/7/edit"])("opened at %s, without a step", async (path) => {
  await open("/rule/rules"); await to(path); const one = title();
  await press(/^Next: /); expect(title()).not.toBe(one);
  await backTo([one], "/rule/rules");
});
