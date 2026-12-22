// @vitest-environment jsdom
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { all, doing, mount, q, reducedMotionOn, unmount } from "../a11y/dom";
import { PotRing } from "./PotRing";

beforeEach(() => { reducedMotionOn(); });
afterEach(async () => { await unmount(); });
const STOCKS = [{ symbol: "NVDA", value: 3000, sector: "XLK" }, { symbol: "LLY", value: 2000, sector: "XLV" }, { symbol: "MSFT", value: 1000, sector: "XLK" }];

describe("the pot's ring (owner, 22 Dec 2026)", () => {
  it("a slice per sector and cash, one sentence for the picture, a chip per slice with its share", async () => {
    const on = vi.fn();
    await mount(<PotRing stocks={STOCKS} cash={4000} pot={10000} only={null} onOnly={on} />);
    expect(all(".ring-slice")).toHaveLength(3);
    expect(all(".ring-chip").map((c) => c.textContent)).toEqual(["Technology 40%", "Health care 20%", "Cash 40%"]);
    expect(q(".ring-pic svg")!.getAttribute("aria-label")).toBe("The pot by sector: 60% invested, $6,000.00. Technology 40%, Health care 20%, Cash 40%.");
    expect(q(".ring-mid")!.textContent).toBe("Invested60%$6,000.00");
    // the picture is out of the tab order: the chips are the targets
    expect(all(".ring-pic button, .ring-pic [tabindex]")).toHaveLength(0);
    await doing(() => { all<HTMLButtonElement>(".ring-chip")[1].click(); });
    expect(on).toHaveBeenLastCalledWith("XLV");
  });
  it("picked: the middle turns to the sector, its companies come in, the others are dim, a second tap clears", async () => {
    const on = vi.fn();
    await mount(<PotRing stocks={STOCKS} cash={4000} pot={10000} limit={40} only="XLK" onOnly={on} />);
    expect(q(".ring-mid")!.textContent).toBe("Technology40%$4,000.00limit 40%");
    expect(all(".ring-tiles > span")).toHaveLength(2);
    expect(all(".ring-slice.dim")).toHaveLength(2);
    expect(all(".ring-chip")[0].getAttribute("aria-pressed")).toBe("true");
    await doing(() => { all<HTMLButtonElement>(".ring-chip")[0].click(); });
    expect(on).toHaveBeenLastCalledWith(null);
  });
  it("a tap on a slice picks it, one in the middle clears", async () => {
    const on = vi.fn();
    await mount(<PotRing stocks={STOCKS} cash={4000} pot={10000} only={null} onOnly={on} />);
    const svg = q(".ring-pic svg")!;
    svg.getBoundingClientRect = () => ({ left: 0, top: 0, width: 260, height: 260 }) as DOMRect;
    const tap = (x: number, y: number) => doing(() => { svg.dispatchEvent(new MouseEvent("click", { bubbles: true, clientX: x, clientY: y })); });
    await tap(230, 130); expect(on).toHaveBeenLastCalledWith("XLK");
    await tap(130, 130); expect(on).toHaveBeenLastCalledWith(null);
    on.mockClear(); await tap(1, 1); expect(on).not.toHaveBeenCalled();
  });
  it("nothing without a pot", async () => {
    await mount(<PotRing stocks={STOCKS} cash={null} pot={0} only={null} onOnly={() => {}} />);
    expect(q(".ring")).toBeNull();
  });
});
