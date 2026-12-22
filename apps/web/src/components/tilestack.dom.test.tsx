// @vitest-environment jsdom
// #1943: the shared pieces of the redesigned Rules screens: stacked company tiles and the two-handle slider.
import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { TileStack } from "./TileStack";
import { lane } from "../lib/builderPics";
import { DualRange } from "./DualRange";

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;
let host: HTMLDivElement, root: Root;
const draw = (el: React.ReactNode) => act(async () => { root.render(el); });
beforeEach(() => { vi.stubGlobal("fetch", vi.fn(async () => new Response("", { status: 404 }))); host = document.body.appendChild(document.createElement("div")); root = createRoot(host); });
afterEach(async () => { await act(async () => root.unmount()); host.remove(); vi.unstubAllGlobals(); });

describe("TileStack", () => {
  const SEVEN = ["ZQAA", "ZQABC", "ZQ.B", "ZQAD", "ZQAE", "ZQAF", "ZQAG"];
  it("draws four tiles and +N past five, all when they fit, and every one when fanned out", async () => {
    await draw(<TileStack symbols={SEVEN} />);
    expect(host.querySelectorAll(".badge")).toHaveLength(4);
    expect(host.querySelector("b")!.textContent).toBe("+3");
    expect(host.querySelector(".tstack")!.getAttribute("aria-hidden")).toBe("true");
    await draw(<TileStack symbols={SEVEN} full={3} show={3} />);
    expect(host.querySelector("b")!.textContent).toBe("+4");
    await draw(<TileStack symbols={SEVEN.slice(0, 5)} />);
    expect(host.querySelectorAll(".badge")).toHaveLength(5);
    expect(host.querySelector("b")).toBeNull();
    await draw(<TileStack symbols={SEVEN} open />);
    expect(host.querySelectorAll(".badge")).toHaveLength(7);
  });
  it("a tile without a logo shows its whole ticker, and a five-letter one is wider", async () => {
    await draw(<TileStack symbols={SEVEN.slice(0, 3)} />);
    for (let i = 0; i < 3; i++) await act(async () => { await new Promise((r) => setTimeout(r, 0)); });  // the lookup knows no site
    await act(async () => { host.querySelectorAll("img").forEach((x) => x.dispatchEvent(new Event("error"))); });
    const tiles = [...host.querySelectorAll<HTMLElement>(".badge.ini")];
    expect(tiles.map((t) => t.textContent)).toEqual(["ZQAA", "ZQABC", "ZQB"]);
    expect(parseInt(tiles[1].style.width)).toBeGreaterThan(parseInt(tiles[0].style.width));
  });
});

describe("DualRange", () => {
  it("puts both inputs on one axis, each with its own real limits", () => {
    expect(lane(1, 100, 1, 100)).toEqual({ "--l": 0, "--w": 1 });
    const l = lane(5, 30, 1, 100);
    expect(l["--l"]).toBeCloseTo(4 / 99); expect(l["--w"]).toBeCloseTo(25 / 99);
  });
  it("names both sliders, says their values, and steps by one with the buttons up to the limit", async () => {
    const lo = vi.fn(), hi = vi.fn();
    await draw(<DualRange from={1} to={100}
      lo={{ label: "Buys", value: 30, min: 5, max: 30, say: "30 stocks", fewer: "Fewer", more: "More", onChange: lo }}
      hi={{ label: "Keeps", value: 60, min: 30, max: 100, say: "rank 60", fewer: "Sooner", more: "Longer", onChange: hi }} />);
    const [a, b] = [...host.querySelectorAll<HTMLInputElement>("input[type=range]")];
    expect([a.getAttribute("aria-label"), a.min, a.max, a.getAttribute("aria-valuetext")]).toEqual(["Buys", "5", "30", "30 stocks"]);
    expect([b.getAttribute("aria-label"), b.min, b.max, b.getAttribute("aria-valuetext")]).toEqual(["Keeps", "30", "100", "rank 60"]);
    const press = (n: string) => act(async () => { host.querySelector<HTMLButtonElement>(`button[aria-label="${n}"]`)!.click(); });
    expect(host.querySelector<HTMLButtonElement>('button[aria-label="More"]')!.disabled).toBe(true);
    await press("Fewer"); await press("Longer");
    expect(lo).toHaveBeenCalledWith(29); expect(hi).toHaveBeenCalledWith(61);
  });
});
