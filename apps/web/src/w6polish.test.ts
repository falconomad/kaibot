// Audit 6, P3 checklists #1598 (W6-8..W6-12) and #1599 (W6-30..W6-35): the small fixes without a test file of their own.
import { describe, expect, it, vi } from "vitest";
import { dropAccountKeys } from "./lib/accountkeys";
import { receiptText } from "./lib/rule";
import PKG from "../package.json";

vi.mock("./pwa/logobucket", () => ({ dropLogoBucket: async () => {} }));

describe("W6-12: what sign-out leaves on the device", () => {
  it("drops the account's kb.* keys, keeps the device's own settings", () => {
    const m = new Map([["kb.run", "3"], ["kb.lastLook.3", "x"], ["kb.rules.drafts.v1", "[]"], ["kb.push.device", "{}"], ["kb-theme", "dark"], ["kb-pause-animations", "1"], ["other", "y"]]);
    const store = { get length() { return m.size; }, key: (i: number) => [...m.keys()][i] ?? null, removeItem: (k: string) => { m.delete(k); } };
    dropAccountKeys(store);
    expect([...m.keys()].sort()).toEqual(["kb-pause-animations", "kb-theme", "other"]);
  });
  it("a blocked storage does not throw", () => {
    expect(() => dropAccountKeys({ get length(): number { throw new Error("SecurityError"); }, key: () => null, removeItem: () => {} })).not.toThrow();
  });
});

describe("W6-12: a level change the engine did not apply", () => {
  it("the receipt says so instead of 'sent' for ever", () => {
    expect(receiptText("not_applied", "21:04", null)).toBe("Sent at 21:04, but the run is not at that level: kaibo refused it, or another change came after it. The level shown here counts. Choose again if you want another.");
  });
});

describe("W6-10: the drafter's package is a runtime dependency", () => {
  it("@supabase/functions-js is in dependencies, pinned like the other Supabase packages", () => {
    expect((PKG as { dependencies: Record<string, string> }).dependencies["@supabase/functions-js"]).toBe("2.120.0");
  });
});
