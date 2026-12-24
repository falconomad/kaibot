// @vitest-environment jsdom
// The Rules page is drawn once, whole (owner, 24 Dec 2026): the grey groups, as long as the last time, until both answers are in.
import { act } from "react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { mount, unmount } from "../a11y/dom";
import { type RulesShape, readShape, useRulesShape } from "./rulesshape";

let got: RulesShape | null;
function Probe({ now }: { now: RulesShape | null }) { got = useRulesShape(now); return null; }
beforeEach(() => { localStorage.clear(); vi.useFakeTimers(); });
afterEach(async () => { await unmount(); vi.useRealTimers(); });

it("the first visit, and whatever is not a shape: the usual one", () => {
  for (const v of [null, "x", "[1,2]", "[1,-2,3]", "[1,2.5,3]", "{}"]) expect(readShape({ getItem: () => v })).toEqual([0, 2, 1]);
  expect(readShape({ getItem: () => { throw new Error("blocked"); } })).toEqual([0, 2, 1]);
  expect(readShape({ getItem: () => "[3,40,2]" })).toEqual([3, 12, 2]);
});
it("grey until both answers are in; the next visit starts with this one's rows", async () => {
  await mount(<Probe now={null} />);
  expect(got).toEqual([0, 2, 1]);
  await unmount();
  await mount(<Probe now={[2, 5, 3]} />);
  expect(got).toBeNull();
  expect(readShape()).toEqual([2, 5, 3]);
});
it("an answer that does not come holds the page for four seconds, no longer", async () => {
  await mount(<Probe now={null} />);
  await act(async () => { await vi.advanceTimersByTimeAsync(3_900); });
  expect(got).not.toBeNull();
  await act(async () => { await vi.advanceTimersByTimeAsync(200); });
  expect(got).toBeNull();
});
