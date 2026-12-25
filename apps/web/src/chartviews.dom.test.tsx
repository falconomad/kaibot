// @vitest-environment jsdom
// #1331 (charts_v1 section 2): the pot chart's views ($ · % · Below peak), the weekly-order marks and the week ticks.
import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeEach, describe, expect, it } from "vitest";
import { PotChart } from "./components/PotChart";
import { mondays, weekTicks } from "./lib/weekticks";
import { ordersText } from "./lib/chartwords";
import type { Curve } from "./lib/model";

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

const S = ["2026-11-30", "2026-12-01", "2026-12-02", "2026-12-03", "2026-12-04", "2026-12-07", "2026-12-08", "2026-12-09", "2026-12-10", "2026-12-11"];
const POT = [95_000, 95_400, 96_299, 96_000, 95_800, 95_550, 95_672, 95_128, 93_663, 93_184];
const data: Curve[] = S.map((session, i) => ({ session, pot: POT[i], spy: 95_000 * (1 - 0.006 * i), spyMatched: 95_000 * (1 - 0.003 * i) }));
let peak = 95_000;
const peaks = POT.map((p) => { peak = Math.max(peak, p); return (1 - p / peak) * 100; });
const orderDays = [{ session: "2026-12-04", sold: 1, bought: 22 }, { session: "2026-12-09", sold: 2, bought: 0 }];

let root: Root, el: HTMLDivElement;
beforeEach(() => { el = document.createElement("div"); document.body.appendChild(el); root = createRoot(el); });
afterEach(() => { act(() => root.unmount()); el.remove(); });
const show = (props: Partial<Parameters<typeof PotChart>[0]> = {}) => act(() => root.render(
  <PotChart data={data} weeks={weekTicks} start={95_000} benchmark="same" views peaks={peaks} endLine={27} orderDays={orderDays} {...props} />));
const radio = (name: string) => [...el.querySelectorAll<HTMLButtonElement>('[role="radio"]')].find((b) => b.textContent === name)!;
const svgText = () => [...el.querySelectorAll("svg text")].map((t) => t.textContent).join(" | ");

describe("pot chart views", () => {
  it("$ by default: pot solid, the same amount in SPY dotted; SPY fully invested is a figure, not a line", () => {
    show();
    const group = el.querySelector('[role="radiogroup"]')!;
    expect(group.getAttribute("aria-label")).toBe("Chart view");
    expect(radio("$").getAttribute("aria-checked")).toBe("true");
    expect(el.textContent).toContain("Same amount in SPY $92,435");
    expect(el.textContent).toContain("SPY fully invested $89,870");
    expect(el.querySelectorAll("svg path[stroke-dasharray]")).toHaveLength(1);
    expect(svgText()).toContain("Pot $93,184");
    expect(svgText()).toContain("Same in SPY $92,435");
  });

  it("%: both lines from 0% at the range's start, with the 0% line drawn strong", () => {
    show();
    act(() => radio("%").click());
    expect(radio("%").getAttribute("aria-checked")).toBe("true");
    expect(svgText()).toContain("Pot −1.9%");
    expect(svgText()).toContain("Same in SPY −2.7%");
    const zero = [...el.querySelectorAll("svg g > line")].find((l) => l.getAttribute("stroke") === "var(--rule-strong)");
    expect(zero).toBeTruthy();
    expect(svgText()).toMatch(/(^| )0\.0%/);
  });

  it("Below peak: one area from 0 at the top, the rule's end line labelled; no benchmark line", () => {
    show();
    act(() => radio("Below peak").click());
    expect(svgText()).toContain("3.2% below peak");
    expect(svgText()).toContain("kaibo ends the rule at 27%");
    expect(el.querySelector("[data-endline] line")!.getAttribute("stroke")).toBe("var(--loss-line)");
    expect(el.querySelectorAll("svg path[stroke-dasharray]")).toHaveLength(0);
    expect(el.querySelector('svg path[fill="var(--s-down)"]')!.getAttribute("fill-opacity")).toBe("0.24");
    // the axis runs to the end line plus 10%: 0% at the top tick
    expect(svgText()).toMatch(/(^| )0%/);
  });

  it("at a new high the view says 'At its peak'; without the end line nothing is drawn for it", () => {
    show({ peaks: peaks.map(() => 0), endLine: null });
    act(() => radio("Below peak").click());
    expect(svgText()).toContain("At its peak");
    expect(el.querySelector("[data-endline]")).toBeNull();
  });

  it("arrow keys move through the views", () => {
    show();
    act(() => { radio("$").focus(); radio("$").dispatchEvent(new KeyboardEvent("keydown", { key: "ArrowRight", bubbles: true })); });
    expect(radio("%").getAttribute("aria-checked")).toBe("true");
    expect(document.activeElement).toBe(radio("%"));
  });

  it("no Below peak view without the peaks", () => {
    show({ peaks: undefined });
    expect(radio("Below peak")).toBeUndefined();
  });
});

describe("weekly orders and week ticks", () => {
  it("a tick under the date axis on each order day, a legend item, and the orders in the table", () => {
    show();
    const ticks = el.querySelectorAll(".chart-ordertick");
    expect(ticks).toHaveLength(2);
    expect(ticks[0].querySelector("title")!.textContent).toBe("Orders Fri 4 Dec · 1 sold · 22 bought");
    expect(el.textContent).toContain("▲ Orders");
    act(() => [...el.querySelectorAll("button")].find((b) => b.textContent === "Show table")!.click());
    const t = el.querySelector("table")!.textContent!;
    expect(t).toContain("Orders");
    expect(t).toContain("2 sold");
    expect(t).toContain("SPY fully invested");
    expect(t).toContain("Below peak");
  });

  it("each Monday is labelled", () => {
    expect(mondays(data).map((m) => m.label)).toEqual(["7 Dec"]);
    expect(ordersText({ session: "x", sold: 0, bought: 21 })).toBe("21 bought");
    show();
    expect(svgText()).toContain("7 Dec");
  });
});
