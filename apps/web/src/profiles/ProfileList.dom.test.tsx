// @vitest-environment jsdom
// Deleting a profile (Product, 22 Dec 2026): asks first, says what stays, is closed while a run uses it, and shows a refusal.
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { activate, all, mount, q, reducedMotionOn, settle, unmount } from "../a11y/dom";
import { ctxFor, paperRun } from "../pages/testkit";
import { ProfileList } from "./ProfileList";

const db = vi.hoisted(() => ({ list: [] as unknown[], sides: [] as unknown[], del: vi.fn() }));
vi.mock("../lib/api", async () => ({ ...(await import("../pages/testkit-api")), optionalRpc: async (fn: string, a?: { p_id: number }) =>
  fn === "kb_profile_list" ? db.list : fn === "kb_side_run_list" ? db.sides : fn === "kb_profile_delete" ? db.del(a!.p_id)
  : fn === "kb_profile_capabilities" ? { version: 1, kinds: [], fields: [], always_on: [], side_runs: true } : null }));

const prof = (id: number, name: string, o: object = {}) => ({ id, kind: "guided", name, version: 2, settings: {}, effective: { level: "balanced" }, nets_off: [],
  market_filter_off: false, active_run_id: null, created_at: "", updated_at: "", ...o });
const page = () => (document.body.textContent ?? "").replace(/\s+/g, " ");
const button = (re: RegExp) => all<HTMLButtonElement>("button").find((b) => re.test((b.textContent ?? "").trim()))!;
const open = async (name: string) => { await activate(button(new RegExp(`^${name}`))); await settle(20); };
beforeEach(async () => {
  reducedMotionOn(); db.del.mockReset(); db.sides = [];
  db.list = [prof(1, "Main one", { active_run_id: 7 }), prof(2, "Spare"), prof(3, "Beside")];
});
afterEach(async () => { await unmount(); });
const start = async () => { await mount(<ProfileList />, { ctx: ctxFor(paperRun()) }); await settle(40); };

describe("Settings: your profiles", () => {
  it("asks before it deletes, says what stays, then the profile is gone", async () => {
    db.del.mockImplementation((id: number) => { db.list = db.list.filter((p) => (p as { id: number }).id !== id); return { deleted: true, id }; });
    await start();
    expect(page()).toContain("Your profiles3");
    await open("Spare");
    await activate(button(/^Delete profile$/));
    expect(db.del).not.toHaveBeenCalled();
    expect(page()).toContain('Delete "Spare"?');
    expect(page()).toContain("Its past runs and results stay.");
    expect(document.activeElement?.textContent).toBe("Keep it"); // Enter never deletes by accident
    await activate(button(/^Delete profile$/)); await settle(40);
    expect(db.del).toHaveBeenCalledExactlyOnceWith(2);
    expect(page()).toContain('"Spare" is deleted.');
    expect(page()).toContain("Your profiles2");
    expect(q('[role="dialog"]')).toBeNull();
  });
  it("Keep it changes nothing", async () => {
    await start(); await open("Spare");
    await activate(button(/^Delete profile$/)); await activate(button(/^Keep it$/));
    expect(page()).not.toContain('Delete "Spare"?');
    expect(db.del).not.toHaveBeenCalled();
  });
  it("is closed with the reason while the main run or a side run uses it", async () => {
    db.sides = [{ id: 9, status: "active", profile: { id: 3 } }];
    await start();
    await open("Main one");
    expect(button(/^Delete profile$/).disabled).toBe(true);
    expect(page()).toContain("Your main run uses it.");
    await unmount(); await start(); await open("Beside");
    expect(button(/^Delete profile$/).disabled).toBe(true);
    expect(page()).toContain("A side run uses it. Stop that side run first.");
  });
  it("a lost answer never says \"not deleted\", and the list is read again", async () => {
    db.del.mockImplementation(() => { db.list = db.list.slice(0, 1); throw { message: "TypeError: Failed to fetch", code: "" }; });
    await start(); await open("Spare");
    await activate(button(/^Delete profile$/)); await activate(button(/^Delete profile$/)); await settle(40);
    expect(page()).toContain("No answer came, and it may have arrived: check what is shown here before you try again.");
    expect(page()).not.toContain("Not deleted");
    expect(page()).toContain("Your profiles1");
  });
  it("the answer to a delete was lost and it is pressed again: it is deleted, not refused", async () => {
    db.del.mockImplementationOnce(() => { db.list = db.list.slice(0, 2); throw new TypeError("Failed to fetch"); });
    db.del.mockImplementation(() => { throw Object.assign(new Error("no such profile"), { code: "P0002" }); });
    await start(); await open("Beside");
    await activate(button(/^Delete profile$/)); await activate(button(/^Delete profile$/)); await settle(40);
    await activate(button(/^Delete profile$/)); await settle(40);
    expect(db.del).toHaveBeenCalledTimes(2);
    expect(page()).toContain('"Beside" is deleted.'); expect(page()).not.toContain("Not deleted");
  });
  it("a refusal is said and the profile stays", async () => {
    db.del.mockRejectedValue({ code: "55000", message: "a run uses this profile: stop it first" });
    await start(); await open("Spare");
    await activate(button(/^Delete profile$/)); await activate(button(/^Delete profile$/)); await settle(40);
    expect(page()).toContain("Not deleted: a run uses this profile: stop it first.");
    expect(page()).toContain("Your profiles3");
  });
});
