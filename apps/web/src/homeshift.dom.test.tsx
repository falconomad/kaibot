// @vitest-environment jsdom
// The last mobile-audit follow-ups (owner, 4 Dec 2026): Home's late cards never move what is under them (the
// upcoming-earnings card came in ~600 ms after the first paint and pushed the pot chart down 133 px), and an experiment
// pill never breaks at the hyphen of "ten-year".
import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { renderToStaticMarkup } from "react-dom/server";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import css from "./app.css?raw";
import { Holding, InOrder, Reserve, reservedHeight, useHold } from "./components/Reserve";
import { Whole } from "./components/Experiment";

vi.mock("./lib/api", () => import("./pages/testkit-api"));

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;
let root: Root | null = null;
let resize: (() => void) | null = null;
let height = 0;
beforeEach(() => {
  localStorage.clear(); resize = null; height = 0;
  vi.stubGlobal("ResizeObserver", class { constructor(cb: () => void) { resize = cb; } observe() {} disconnect() {} });
  vi.spyOn(HTMLElement.prototype, "getBoundingClientRect").mockImplementation(() => ({ height } as DOMRect));
  Object.defineProperty(window, "innerWidth", { configurable: true, value: 390 });
});
afterEach(async () => { await act(async () => root?.unmount()); root = null; vi.unstubAllGlobals(); vi.restoreAllMocks(); });
async function mount(ui: React.ReactElement) {
  document.body.innerHTML = '<div id="r"></div>';
  root = createRoot(document.getElementById("r")!);
  await act(async () => root!.render(ui));
}
const box = () => document.querySelector<HTMLElement>("[data-reserve]")!;

describe("InOrder: a late card never pushes down one that is already there (owner, 24 Dec 2026)", () => {
  const Card = ({ name, waiting }: { name: string; waiting: boolean }) => { useHold(waiting); return <p>{name}</p>; };
  const ui = (a: boolean, b: boolean) => <InOrder parts={[<Card key="a" name="A" waiting={a} />, <Card key="b" name="B" waiting={b} />, <p key="c">C</p>]} />;
  const shown = () => [...document.querySelectorAll<HTMLElement>(".in-order")].filter((e) => !e.hidden).map((e) => e.textContent).join("");
  const more = () => document.querySelectorAll(".sk-more").length;
  it("a part shows once it and every part above it has its answer; one grey block stands for the rest", async () => {
    await mount(ui(true, true));
    expect([shown(), more()]).toEqual(["", 1]);
    await act(async () => root!.render(ui(true, false))); // B is ready first: it waits for A
    expect([shown(), more()]).toEqual(["", 1]);
    await act(async () => root!.render(ui(false, false)));
    expect([shown(), more()]).toEqual(["ABC", 0]);
    await act(async () => root!.render(ui(true, false))); // asked again later: what is shown stays
    expect([shown(), more()]).toEqual(["ABC", 0]);
  });
  it("the ones above are shown while a lower one still waits", async () => {
    await mount(ui(false, true));
    expect([shown(), more()]).toEqual(["A", 1]);
  });
  it("a part that never answers keeps nothing away for longer than four seconds", async () => {
    vi.useFakeTimers();
    try {
      await mount(ui(true, true));
      await act(async () => { vi.advanceTimersByTime(4_100); });
      expect([shown(), more()]).toEqual(["ABC", 0]);
    } finally { vi.useRealTimers(); }
  });
});

describe("Home's late blocks hold their space from the first paint", () => {
  it("a first visit holds `base`; the block's height is kept for this screen width", async () => {
    await mount(<Reserve id="lines" base={117}>{null}</Reserve>);
    expect(box().style.minHeight).toBe("117px"); // before the card arrives: its space is already there
    height = 139;
    await act(async () => resize?.());
    expect(localStorage.getItem("kb.reserve.lines.390")).toBe("139");
  });
  it("the next visit holds the kept height from its first render", async () => {
    localStorage.setItem("kb.reserve.lines.390", "139");
    await mount(<Reserve id="lines" base={117}><p>card</p></Reserve>);
    expect(box().style.minHeight).toBe("139px");
  });
  it("a width of its own: another screen width starts from `base`", async () => {
    localStorage.setItem("kb.reserve.lines.320", "139");
    await mount(<Reserve id="lines" base={117}>{null}</Reserve>);
    expect(box().style.minHeight).toBe("117px");
  });
  it("an expected block not here yet (0 px) never overwrites the kept height; a block with no base may keep 0", async () => {
    localStorage.setItem("kb.reserve.lines.390", "139");
    await mount(<Reserve id="lines" base={117}>{null}</Reserve>);
    height = 0;
    await act(async () => resize?.());
    expect(localStorage.getItem("kb.reserve.lines.390")).toBe("139");
    await act(async () => root!.unmount());
    await mount(<Reserve id="since">{null}</Reserve>);
    expect(box().hasAttribute("style")).toBe(false);
    await act(async () => resize?.());
    expect(localStorage.getItem("kb.reserve.since.390")).toBe("0");
  });
  it("gives the space back once every part inside has its answer, however little it shows (23 Dec 2026: ~300 px empty)", async () => {
    localStorage.setItem("kb.reserve.since.390", "340");
    const Part = ({ waiting }: { waiting: boolean }) => { useHold(waiting); return waiting ? null : <p>one line</p>; };
    const at = (ui: React.ReactElement) => act(async () => root!.render(<Reserve id="since">{ui}</Reserve>));
    await mount(<Reserve id="since"><Holding /></Reserve>); // the file is loading
    expect(box().style.minHeight).toBe("340px");
    await at(<><Part key="a" waiting /><Part key="b" waiting /></>); // loaded, both answers on their way
    expect(box().style.minHeight).toBe("340px");
    await at(<><Part key="a" waiting={false} /><Part key="b" waiting /></>);
    expect(box().style.minHeight).toBe("340px");
    await at(<><Part key="a" waiting={false} /><Part key="b" waiting={false} /></>);
    expect(box().style.minHeight).toBe("");
    expect(box().hasAttribute("data-held")).toBe(false); // app.css: an empty block that holds nothing is not drawn
  });
  it("a block that turns out empty takes no room, and so does one whose file never loads", async () => {
    localStorage.setItem("kb.reserve.since.390", "340");
    await mount(<Reserve id="since"><Holding /></Reserve>);
    await act(async () => root!.render(<Reserve id="since">{null}</Reserve>));
    expect(box().style.minHeight).toBe("");
    expect(box().hasAttribute("data-held")).toBe(false);
  });
  it("reads storage defensively: nothing, junk or a refusing store mean `base`", () => {
    expect(reservedHeight("x", 390, { getItem: () => null })).toBeUndefined();
    expect(reservedHeight("x", 390, { getItem: () => "abc" })).toBeUndefined();
    expect(reservedHeight("x", 390, { getItem: () => { throw new Error("denied"); } })).toBeUndefined();
    expect(reservedHeight("x", 390, { getItem: () => "94" })).toBe(94);
  });
  it("the wrapper keeps the page's gap, and takes no room (and no gap) with nothing to hold and nothing in it", () => {
    expect(css).toMatch(/\.reserve, \.reserve-in \{ display: flex; flex-direction: column; gap: inherit; min-width: 0; \}/);
    expect(css).toMatch(/\.reserve:not\(\[data-held\]\):has\(> \.reserve-in:empty\) \{ display: none; \}/);
  });
});

describe("an experiment pill never breaks at a hyphen", () => {
  it("keeps \"ten-year\" and \"re-run\" whole; the words are unchanged", () => {
    const html = renderToStaticMarkup(<Whole text="Experiment · ten-year test being re-run · paper only" />);
    expect(html).toBe('Experiment · <span class="nobr">ten-year</span> test being <span class="nobr">re-run</span> · paper only');
    expect(html.replace(/<[^>]+>/g, "")).toBe("Experiment · ten-year test being re-run · paper only");
    expect(css).toMatch(/\.nobr \{ white-space: nowrap; \}/);
  });
});
