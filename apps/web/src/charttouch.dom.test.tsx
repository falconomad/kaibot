// @vitest-environment jsdom
// S7-3 (#1643, with C7-5 and B7-14) and S7-4 (#1644), audit 7: the charts can be read with a finger, and their labels are
// the stylesheet's size on a phone.
// - press and drag: the day and the values under the finger show in the line above the chart (no floating box under the
//   finger), and go back to the end values on release; a mouse keeps its box;
// - the chart draws in its box's own pixels: at 350 px wide the viewBox is 350 wide (a 13 px label stays 13 px), and the
//   end values move from the right margin into the legend;
// - the rule result chart: a value scale, year marks, a read-out with the day, both lines and how far below the peak,
//   and a year table from the same series;
// - the page still scrolls: `touch-action: pan-y` on every chart.
import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import css from "./app.css?raw";
import { PotChart } from "./components/PotChart";
import { PriceChart } from "./components/PriceChart";
import { ResultChart } from "./components/ResultChart";
import { indexFrom, yearMarks, yearRows } from "./lib/resultChart";
import type { Curve } from "./lib/model";

vi.mock("./lib/api", () => import("./pages/testkit-api"));

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

const S = ["2026-11-30", "2026-12-01", "2026-12-02", "2026-12-03", "2026-12-04", "2026-12-07", "2026-12-08", "2026-12-09", "2026-12-10", "2026-12-11"];
const POT = [95_000, 95_400, 96_299, 96_000, 95_800, 95_550, 95_672, 95_128, 93_663, 93_184];
const data: Curve[] = S.map((session, i) => ({ session, pot: POT[i], spy: 95_000 * (1 - 0.006 * i) }));

let root: Root, el: HTMLDivElement, width = 0;
beforeEach(() => {
  el = document.createElement("div"); document.body.appendChild(el); root = createRoot(el); width = 0;
  vi.spyOn(HTMLElement.prototype, "getBoundingClientRect").mockImplementation(() => ({ left: 0, width, height: 0, top: 0 } as DOMRect));
  vi.spyOn(SVGElement.prototype, "getBoundingClientRect").mockImplementation(() => ({ left: 0, width: width || 760, height: 0, top: 0 } as DOMRect));
});
afterEach(() => { act(() => root.unmount()); el.remove(); vi.restoreAllMocks(); });

/** A pointer event as the browser sends it (jsdom has no PointerEvent): React reads pointerType and clientX. */
function pointer(target: Element, type: string, clientX: number, pointerType = "touch") {
  const e = new MouseEvent(type, { bubbles: true, clientX, buttons: type === "pointerup" ? 0 : 1 });
  Object.defineProperty(e, "pointerType", { value: pointerType });
  Object.defineProperty(e, "pressure", { value: type === "pointerup" ? 0 : 0.5 });
  act(() => { target.dispatchEvent(e); });
}
const legend = () => el.querySelector(".chart-legend")!.textContent!.replace(/\s+/g, " ");
const svgText = () => [...el.querySelectorAll("svg text")].map((t) => t.textContent).join(" | ");

describe("S7-3: the pot chart reads under a finger", () => {
  it("press and drag: the day and both values in the legend line, no floating box; release goes back to the end", () => {
    act(() => root.render(<PotChart data={data} start={95_000} />));
    const svg = el.querySelector("svg")!;
    expect(legend()).toContain("$93,184");
    pointer(svg, "pointerdown", 64); // the plot's left edge: the first session
    expect(el.querySelector("[data-readout]")?.textContent).toBe("Mon 30 Nov");
    expect(legend()).toContain("$95,000");
    expect(el.querySelector(".tip")).toBeNull();
    pointer(svg, "pointermove", 668); // the right edge: the last session
    expect(el.querySelector("[data-readout]")?.textContent).toBe("Fri 11 Dec");
    expect(legend()).toContain("$93,184");
    pointer(svg, "pointerup", 668);
    expect(el.querySelector("[data-readout]")).toBeNull();
  });

  it("a vertical swipe (pointercancel) clears the read-out; a mouse keeps its floating box", () => {
    act(() => root.render(<PotChart data={data} start={95_000} />));
    const svg = el.querySelector("svg")!;
    pointer(svg, "pointerdown", 200);
    pointer(svg, "pointercancel", 200);
    expect(el.querySelector("[data-readout]")).toBeNull();
    pointer(svg, "pointermove", 200, "mouse");
    expect(el.querySelector(".tip")).not.toBeNull();
  });

  it("the legend keeps the end values under a mouse and a finger, so nothing under it moves (owner, 23 Dec 2026)", () => {
    width = 900;
    act(() => root.render(<PotChart data={data} start={95_000} />));
    const svg = el.querySelector("svg")!, keys = () => [...el.querySelectorAll(".chart-legend > span")].map((e) => e.textContent).join("|");
    const rest = keys();
    for (const x of [100, 300, 500, 700]) {
      pointer(svg, "pointermove", x, "mouse");
      expect(keys()).toBe(rest);
      expect(el.querySelector(".chart-read")).toBeNull();
    }
    pointer(svg, "pointerdown", 100);
    expect(keys()).toBe(rest);
    expect(el.querySelector(".chart-legend.reading .chart-read")).not.toBeNull();
    pointer(svg, "pointerup", 100);
    expect(css).toMatch(/\.chart-read \{ position: absolute;/);
  });

  it("the page keeps its vertical scroll: touch-action pan-y on every chart", () => {
    expect(css).toMatch(/\.chart svg, \.pricechart svg, \.result-chart svg \{ touch-action: pan-y;/);
  });
});

describe("S7-4: labels at their own size on a phone", () => {
  it("the full chart draws at its box's width: 350 px wide is a 350-unit viewBox, 200 high, end values in the legend", () => {
    width = 350;
    act(() => root.render(<PotChart data={data} start={95_000} />));
    expect(el.querySelector("svg")!.getAttribute("viewBox")).toBe("0 0 350 200");
    expect(svgText()).not.toContain("Pot $93,184"); // no room on the right: the legend above has it
    expect(legend()).toContain("$93,184");
    expect(svgText()).toContain("30 Nov"); // the first and last day stay on the axis, at 13 px
  });

  it("desktop keeps the end labels beside the line", () => {
    width = 900;
    act(() => root.render(<PotChart data={data} start={95_000} />));
    expect(el.querySelector("svg")!.getAttribute("viewBox")).toBe("0 0 900 240");
    expect(svgText()).toContain("Pot $93,184");
  });

  it("the compact Home chart keeps its stretched box and HTML labels", () => {
    width = 350;
    act(() => root.render(<PotChart data={data} start={95_000} compact />));
    expect(el.querySelector("svg")!.getAttribute("viewBox")).toBe("0 0 760 240");
  });

  it("the stock sheet's price chart: own width, last price and average above it, a finger shows its day", () => {
    width = 350;
    const pts = S.map((session, i) => ({ session, close: 170 + i, avg: i > 2 ? 168 + i / 2 : null }));
    act(() => root.render(<PriceChart pts={pts} mark={{ session: "2026-12-02", label: "Bought", price: 172 }} />));
    expect(el.querySelector("svg")!.getAttribute("viewBox")).toBe("0 0 350 180");
    expect(legend()).toContain("$179.00 at the close on 11 Dec");
    expect(legend()).toContain("100-day avg $172.50");
    expect(svgText()).not.toContain("now");
    expect(svgText()).toContain("Bought 2 Dec");
    pointer(el.querySelector("svg")!, "pointerdown", 56);
    expect(el.querySelector("[data-readout] .chart-at")?.textContent).toBe("30 Nov");
    expect(el.querySelector(".chart-read")?.textContent).toContain("$170.00");
    expect(legend()).toContain("$179.00 at the close on 11 Dec"); // still there, unseen: it holds the height
    pointer(el.querySelector("svg")!, "pointerup", 56);
    expect(el.querySelector("[data-readout]")).toBeNull();
  });
});

describe("S7-3 (C7-5, B7-14): the rule result chart", () => {
  const series = [
    { d: "2019-03-01", rule: 100, spy: 100 }, { d: "2019-12-31", rule: 120, spy: 110 },
    { d: "2020-03-20", rule: 90, spy: 80 }, { d: "2020-12-31", rule: 132, spy: 121 },
    { d: "2021-12-31", rule: 145.2, spy: 145.2 }, { d: "2022-06-30", rule: 130, spy: 120 },
  ];
  it("a year table from the same series: each year from the last close before it; part years say so", () => {
    const ys = yearRows(series);
    expect(ys.map((y) => y.year)).toEqual(["2019", "2020", "2021", "2022"]);
    expect(ys[0].rule).toBeCloseTo(20); expect(ys[0].part).toBe(true);
    expect(ys[1].rule).toBeCloseTo(10); expect(ys[1].spy).toBeCloseTo(10); expect(ys[1].part).toBe(false);
    expect(ys[2].rule).toBeCloseTo(10); expect(ys[2].spy).toBeCloseTo(20);
    expect(ys[3].part).toBe(true);
  });

  it("year marks: never more than four", () => {
    const long = Array.from({ length: 12 }, (_, k) => ({ d: `${2010 + k}-06-01`, rule: 100, spy: 100 }));
    expect(yearMarks(long).length).toBeLessThanOrEqual(4);
    expect(yearMarks(series).map((m) => m.label)).toEqual(["2020", "2021", "2022"]);
  });

  it("a scale, year marks, the deepest fall, the end values; a finger shows the day, both lines and the fall", () => {
    width = 340;
    act(() => root.render(<ResultChart series={series} />));
    expect(el.querySelector("svg")!.getAttribute("viewBox")).toBe("0 0 340 260");
    const t = svgText();
    for (const w of ["145", "80", "2020", "2021", "2022", "deepest fall"]) expect(t).toContain(w);
    expect(legend()).toMatch(/At the end rule 130 same in SPY 120 10\.5% below peak/);
    pointer(el.querySelector("svg")!, "pointerdown", 44 + ((340 - 54) * 2) / 5);
    expect(legend()).toMatch(/Fri 20 Mar 2020 rule 90 same in SPY 80 25\.0% below peak/);
    pointer(el.querySelector("svg")!, "pointerup", 0);
    expect(legend()).toContain("At the end");
    const rows = [...el.querySelectorAll(".result-years tbody tr")].map((r) => r.textContent);
    expect(rows[1]).toBe("2020+10.0%+10.0%");
  });

  it("C7-6 (#1614): shades the part kept unseen and names it; the frozen day is said, and drawn when inside", () => {
    expect(indexFrom(series, "2021-06-01")).toBe(4);
    expect(indexFrom(series, "2018-01-01")).toBeNull();
    expect(indexFrom(series, "2023-01-01")).toBeNull();
    width = 340;
    act(() => root.render(<ResultChart series={series} unseenFrom="2021-06-01" frozenOn="2026-12-10T21:00:00Z" />));
    expect(el.querySelector(".result-unseen rect")).not.toBeNull();
    expect(svgText()).toContain("kept unseen →");
    expect(el.querySelector(".result-frozen")).toBeNull();
    const cap = el.querySelector("figcaption")!.textContent!;
    expect(cap).toContain("shaded: kept unseen from Fri 31 Dec 2021 by this test");
    expect(cap).toMatch(/frozen on Thu 10 Dec( 2026)?, after the last price in this test/);
    expect(el.querySelector("svg")!.getAttribute("aria-label")).toContain("Shaded from Fri 31 Dec 2021: the prices this test kept unseen.");
    // the finger in the unseen part says so
    pointer(el.querySelector("svg")!, "pointerdown", 340 - 10);
    expect(legend()).toContain("kept unseen");
    pointer(el.querySelector("svg")!, "pointerup", 0);
    // the usual case: the unseen prices start after the series; a band at the right stands for them, with no line in it
    act(() => root.render(<ResultChart series={series} unseenFrom="2023-01-01" frozenOn="2020-06-01" />));
    expect(el.querySelector(".result-unseen rect")).not.toBeNull();
    expect(svgText()).toContain("unseen");
    expect(svgText()).toContain("from 2023");
    expect(el.querySelector("figcaption")!.textContent).toContain("right: kept unseen from Sun 1 Jan 2023, prices this test did not look at (not drawn)");
    expect(el.querySelector("svg")!.getAttribute("aria-label")).toContain("Prices from Sun 1 Jan 2023 on were kept unseen by this test and are not drawn.");
    expect(el.querySelector(".result-frozen text")!.textContent).toBe("frozen");
  });
});
