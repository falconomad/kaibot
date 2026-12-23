// @vitest-environment jsdom
// #1943: the rule builder's pictures say what the rule does, with real companies, real dates and no made-up figure.
import { act, type ReactNode } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { reducedMotionOn } from "../../a11y/dom";
import { DEFAULT_FIELDS } from "../../lib/rules";
import { BuilderPin } from "./BuilderPin";
import { MarketScene } from "./MarketScene";
import { nextMonth, slipLines } from "../../lib/builderPics";
import { RankGrid } from "./RankGrid";
import { StockWall } from "./StockWall";
import { MonthCard, WeekStrip } from "./WhenPics";

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;
let host: HTMLDivElement, root: Root;
const draw = (el: ReactNode) => act(async () => { root.render(el); });
const q = <T extends Element = HTMLElement>(s: string) => host.querySelector<T>(s)!;
const press = (el: Element, key?: string) => act(async () => { if (key) el.dispatchEvent(new KeyboardEvent("keydown", { key, bubbles: true })); else (el as HTMLElement).click(); });
beforeEach(() => { vi.stubGlobal("fetch", vi.fn(async () => new Response("", { status: 404 }))); host = document.body.appendChild(document.createElement("div")); root = createRoot(host); });
afterEach(async () => { await act(async () => root.unmount()); host.remove(); vi.unstubAllGlobals(); vi.useRealTimers(); });

describe("step 3: the ranking grid", () => {
  it("each place says what the rule does there, also at the edges", () => {
    expect(slipLines(20, 40, 100).map((l) => [l.at, l.say.split(": ")[1]])).toEqual([[12, "in the top 20, so it is bought."], [30, "still in the top 40, so it is kept."], [55, "below 40, so it is sold."]]);
    expect(slipLines(8, 60, 12)[2]).toEqual({ at: 12, say: "It slips to the last place, 12: still in the top 60, so it is never sold on rank." });
    for (const [n, m, c] of [[5, 5, 100], [30, 30, 30], [5, 99, 100], [5, 6, 7], [30, 100, 100]]) {
      const [a, b, z] = slipLines(n, m, c);
      expect(a.at).toBeLessThanOrEqual(n); expect(b.at).toBeLessThanOrEqual(Math.min(m, c)); expect(b.at).toBeGreaterThanOrEqual(n); expect(z.at).toBeLessThanOrEqual(c);
      if (m < c) expect(z.at).toBeGreaterThan(m);
    }
  });
  it("marks what it buys and keeps, plays three places, and stops when the numbers change", async () => {
    vi.useFakeTimers();
    await draw(<RankGrid n={20} m={40} size={null} />);
    expect([".buy", ".keep", ".out"].map((c) => host.querySelectorAll(c).length)).toEqual([20, 20, 60]);
    await press(q("button"));
    expect(q("[role=status]").textContent).toContain("rank 12");
    await act(async () => { vi.advanceTimersByTime(1400); });
    expect(q(".rb-slip").textContent).toBe("55");
    expect(q("[role=status]").textContent).toBe("It slips to rank 55: below 40, so it is sold.");
    await draw(<RankGrid n={10} m={40} size={12} />);
    expect(host.querySelector(".rb-slip")).toBeNull();
    expect(host.querySelectorAll(".rules-rankpic i")).toHaveLength(12);
  });
  it("with reduced motion the button says all three at once", async () => {
    reducedMotionOn();
    await draw(<RankGrid n={20} m={40} size={null} />);
    await press(q("button"));
    expect(q("[role=status]").textContent).toMatch(/bought\. .*kept\. .*sold\.$/);
  });
});

describe("step 4: when", () => {
  it("next month's first two sessions come from the exchange calendar", () => {
    expect(nextMonth("2026-12-22")).toMatchObject({ title: "January 2027", first: "2027-01-04", then: "2027-01-05", lead: 4 });
    expect(nextMonth("2026-12-22")!.days.filter((d) => !d.open).map((d) => d.d)).toEqual(["2027-01-01", "2027-01-18"]);
    expect(nextMonth("2027-12-10")).toBeNull(); // past the calendar kaibo knows: no dates are made up
  });
  it("Friday's orders go out on Monday; a day is chosen by its radio", async () => {
    const on = vi.fn();
    await draw(<WeekStrip day={5} onChange={on} />);
    expect(host.textContent).toContain("After Friday's close it ranks and decides");
    expect(host.textContent).toContain("Near Monday's close orders go out");
    await press(q('[role=radio][aria-label="Tuesday"]'));
    expect(on).toHaveBeenCalledWith(2);
    await draw(<MonthCard today="2027-12-10" />);
    expect(host.textContent).toBe("After the first session's close it ranks and decidesNear the next session's close orders go out");
  });
});

describe("step 1 and 5", () => {
  it("the wall is one tab stop; arrows move; a tap says the company and its sector", async () => {
    await draw(<StockWall />);
    const b = [...host.querySelectorAll<HTMLButtonElement>("button")];
    expect(b).toHaveLength(32);
    expect(b.filter((x) => x.tabIndex === 0)).toHaveLength(1);
    await press(b[0], "ArrowRight");
    expect(document.activeElement).toBe(b[1]);
    const nvda = b.find((x) => x.getAttribute("aria-label") === "NVDA")!;
    await press(nvda);
    expect(q("[role=status]").textContent).toMatch(/^NVDA · NVIDIA.* · Information Technology$/);
  });
  it("the sample market is marked as one, and the sentence follows the filter", async () => {
    const move = async (v: string) => act(async () => { const i = q<HTMLInputElement>("input"); Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, "value")!.set!.call(i, v); i.dispatchEvent(new Event("input", { bubbles: true })); });
    await draw(<MarketScene filter="index_trend" />);
    expect(host.textContent).toContain("Sample");
    await move("58");
    expect(q("[role=status]").textContent).toContain("Below its 200-day average. kaibo buys nothing new and keeps what it holds.");
    expect(q("input").getAttribute("aria-valuetext")).toContain("buys nothing new");
    expect(host.querySelectorAll(".rb-buys .no").length).toBeGreaterThan(2);
    await draw(<MarketScene filter="none" />);
    expect(q("[role=status]").textContent).toContain("No filter: kaibo keeps buying here.");
    expect(host.querySelectorAll(".rb-buys .no")).toHaveLength(0);
  });
});

describe("the pinned rule", () => {
  it("a changed phrase flashes and is said once; the numbers of Holds are left to their own controls", async () => {
    const pin = (f: Partial<typeof DEFAULT_FIELDS>) => <BuilderPin fields={{ ...DEFAULT_FIELDS, ...f }} steps={["a", "b", "c", "d", "e", "f"]} step={3} done={[true, false, true, true, true, false]} go={() => {}} />;
    await draw(pin({}));
    expect(host.querySelectorAll(".flash")).toHaveLength(0);
    await draw(pin({ weekday: 5 }));
    expect(q(".flash").textContent).toBe("Each week after Friday's close");
    expect(q("[role=status]").textContent).toBe("Each week after Friday's close");
    await draw(pin({ weekday: 5, enterN: 20 }));
    expect(q("[role=status]").textContent).toBe("Each week after Friday's close");
  });
});
