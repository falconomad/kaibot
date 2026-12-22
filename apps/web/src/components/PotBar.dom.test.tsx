// @vitest-environment jsdom
import { afterEach, describe, expect, it, vi } from "vitest";
import { all, doing, mount, unmount } from "../a11y/dom";
import { PotBar, inFilter } from "./PotBar";

afterEach(async () => { await unmount(); });

describe("the pot bar (colour v6)", () => {
  it("one segment per stock and cash, a chip per sector with its share; a tap filters, a second tap clears", async () => {
    const on = vi.fn();
    await mount(<PotBar stocks={[{ symbol: "NVDA", value: 3000, sector: "XLK" }, { symbol: "LLY", value: 2000, sector: "XLV" }, { symbol: "MSFT", value: 1000, sector: "XLK" }]}
      cash={4000} pot={10000} only={null} onOnly={on} />);
    expect(all(".potbar-seg")).toHaveLength(4);
    expect(all(".potbar-chip").map((c) => c.textContent)).toEqual(["Technology 40%", "Health care 20%", "Cash 40%"]);
    expect(all(".potbar-seg")[0].getAttribute("aria-label")).toBe("NVDA, 30% of the pot, show Technology");
    // LLY's 20% and up are buttons; MSFT's 10% is a plain shape (too narrow for a finger on a phone)
    expect(all("button.potbar-seg")).toHaveLength(3);
    expect(all("span.potbar-seg").map((c) => c.textContent)).toEqual(["MSFT"]);
    expect(all(".potbar .sr-only")[0].textContent).toBe("The pot by stock: NVDA 30%, LLY 20%, MSFT 10%, cash 40%.");
    await doing(() => { all<HTMLButtonElement>(".potbar-chip")[1].click(); });
    expect(on).toHaveBeenLastCalledWith("XLV");
    expect(inFilter("XLV", "XLV")).toBe(true);
    expect(inFilter("XLV", "XLK")).toBe(false);
    expect(inFilter(null, null)).toBe(true);
  });
});
