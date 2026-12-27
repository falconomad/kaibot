// Audit round 43: whether a side run plays a rule is not known while the list can't be read, and then nobody says it does not.
import { expect, it, vi } from "vitest";
import { ownRuleNow } from "./lib/rulesview";
import { sidesUnread } from "./profiles/side";
vi.mock("./lib/api", async () => import("./pages/testkit-api"));
it("a list that was never read is unknown; one read before still counts", () => {
  const ok = { isError: false, data: [] }, no = { isError: true, data: undefined }, old = { isError: true, data: [] };
  expect([sidesUnread(ok, ok), sidesUnread(ok, no), sidesUnread(no, ok), sidesUnread(old, old)]).toEqual([false, true, true, false]);
});
it("the rule's line says so", () => {
  expect(ownRuleNow(false, null)).toBe("Not the main run (the side runs could not be read)");
  expect(ownRuleNow(false, undefined)).toBe("Not the main run (reading the side runs…)");
  expect(ownRuleNow(false, false)).toBe("Not running");
  expect(ownRuleNow(true, null)).toBe("Running on paper");
});
