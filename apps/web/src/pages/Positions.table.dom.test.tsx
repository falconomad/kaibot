// @vitest-environment jsdom
// #1324 (UI-06): the holdings table sorts by keyboard, says how it is sorted, and its total is the header's invested.
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { activate, all, mount, q, reducedMotionOn, unmount } from "../a11y/dom";
import { Positions } from "./Positions";
import { ctxFor, emptyOverview, paperRun } from "./testkit";
import { RAW_BOOK } from "./testkit-book";
import { parseBook } from "../lib/book";

vi.mock("../lib/api", async () => {
  const kit = await import("./testkit-api");
  const never = () => new Promise<never>(() => {});
  return { ...kit, api: new Proxy({}, { get: () => never }) };
});
vi.stubGlobal("localStorage", { getItem: () => null, setItem: () => {} });

const run = paperRun();
const symbols = () => all("table.pos-table tbody tr").map((tr) => tr.querySelector("b")?.textContent);
const th = (label: string) => all<HTMLTableCellElement>("table.pos-table th").find((x) => x.textContent?.startsWith(label))!;

beforeEach(() => { reducedMotionOn(); });
afterEach(async () => { await unmount(); });

describe("Positions table (desktop and tablet)", () => {
  it("weight first, largest first; a press on a header sorts by it and says so in aria-sort", async () => {
    await mount(<Positions />, { path: "/positions", route: "/positions", ctx: ctxFor(run, { overview: emptyOverview(run) }), seeds: [{ key: ["book", 1], data: parseBook(RAW_BOOK, 1) }] });
    expect(th("Weight").getAttribute("aria-sort")).toBe("descending");
    expect(symbols()).toEqual(["AAPL", "COST", "MSFT", "ZZZQ"]); // $952.40, $921.50, $883.80, $294.00
    await activate(th("Weight").querySelector("button")!);
    expect(th("Weight").getAttribute("aria-sort")).toBe("ascending");
    expect(symbols()).toEqual(["ZZZQ", "MSFT", "COST", "AAPL"]);
    await activate(th("Stock").querySelector("button")!);
    expect(th("Stock").getAttribute("aria-sort")).toBe("ascending");
    expect(th("Weight").getAttribute("aria-sort")).toBeNull();
    expect(symbols()).toEqual(["AAPL", "COST", "MSFT", "ZZZQ"]);
    await activate(th("Stock").querySelector("button")!);
    expect(symbols()).toEqual(["ZZZQ", "MSFT", "COST", "AAPL"]);
  });
  it("a total row equal to the invested amount in the header, and a cash row; no sector line under the table", async () => {
    await mount(<Positions />, { path: "/positions", route: "/positions", ctx: ctxFor(run, { overview: emptyOverview(run) }), seeds: [{ key: ["book", 1], data: parseBook(RAW_BOOK, 1) }] });
    const head = q(".pos-head p.num")!.textContent!.replace(/\s+/g, " ");
    const invested = head.match(/\$[\d,]+\.\d\d/)![0];
    const total = q("table.pos-table tfoot tr")!.textContent!.replace(/\s+/g, " ");
    expect(total).toContain(`Total`);
    expect(total).toContain(invested);
    expect(q("table.pos-table tfoot tr:nth-child(2)")!.textContent).toMatch(/^Cash/);
    expect(q(".pos-sectors")).toBeNull(); // the sector weights are web4's bars above the table, not a line under it
    expect(all("table.pos-table th[scope=col]").length).toBe(7);
  });
  it("a chip of the ring: the rows and the total are the sector's, the cash row stays the pot's cash (R1-WEBSITE-1)", async () => {
    const run = paperRun({ amount_usd: 10_000 });
    await mount(<Positions />, { path: "/positions", route: "/positions", ctx: ctxFor(run, { overview: emptyOverview(run) }), seeds: [{ key: ["book", 1], data: parseBook(RAW_BOOK, 1) }] });
    const cash = () => q("table.pos-table tfoot tr:nth-child(2)")!.textContent, was = cash();
    const chips = all<HTMLButtonElement>("button[aria-pressed]");
    expect(chips.length).toBeGreaterThan(1);
    const cashChip = chips.find((c) => /^Cash/.test(c.textContent ?? ""))!;
    await activate(cashChip); expect(symbols()).toEqual([]); await activate(cashChip);
    for (const c of chips) {
      await activate(c);
      expect(cash()).toBe(was);
      await activate(c);
    }
  });
});

describe("P7-15 (#1678): Positions draws one layout", () => {
  const width = (w: number) => {
    window.matchMedia = ((query: string) => {
      const m = /(min|max)-width: (\d+)px/.exec(query);
      const matches = /prefers-reduced-motion/.test(query) || (!!m && (m[1] === "min" ? w >= Number(m[2]) : w <= Number(m[2])));
      return { matches, media: query, onchange: null, addEventListener() {}, removeEventListener() {}, addListener() {}, removeListener() {}, dispatchEvent: () => false };
    }) as typeof window.matchMedia;
  };
  const show = () => mount(<Positions />, { path: "/positions", route: "/positions", ctx: ctxFor(run, { overview: emptyOverview(run) }), seeds: [{ key: ["book", 1], data: parseBook(RAW_BOOK, 1) }] });
  it("a phone: the rows only, one logo per holding", async () => {
    width(390);
    await show();
    expect(q("table.pos-table")).toBeNull();
    expect(all(".pos-list .lc > li").length).toBe(4);
  });
  it("a desktop: the table only", async () => {
    width(1440);
    await show();
    expect(q(".pos-list")).toBeNull();
    expect(symbols()).toEqual(["AAPL", "COST", "MSFT", "ZZZQ"]);
  });
});
