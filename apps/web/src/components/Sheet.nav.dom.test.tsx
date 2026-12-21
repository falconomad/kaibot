// @vitest-environment jsdom
// S7-20 (#1656): the stock sheet goes to the previous or next stock without closing. (Its swipe from the content's top
// is D7-3's native sheet, #1662.)
import { act } from "react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { mount, q, unmount } from "../a11y/dom";
import { Sheet } from "./Sheet";

afterEach(async () => { await unmount(); });

describe("S7-20: the stock sheet steps through the list", () => {
  it("previous and next arrows sit in the title bar; an end of the list has its arrow off", async () => {
    const next = vi.fn();
    await mount(<Sheet open onClose={() => {}} title="NVDA" nav={{ prev: null, next, nextLabel: "Next: AAPL" }}><p>Body</p></Sheet>);
    const prev = q<HTMLButtonElement>('.sheet-nav button[aria-label="Previous"]')!;
    expect(prev.disabled).toBe(true);
    await act(async () => { q<HTMLButtonElement>('.sheet-nav button[aria-label="Next: AAPL"]')!.click(); });
    expect(next).toHaveBeenCalledTimes(1);
  });
});
