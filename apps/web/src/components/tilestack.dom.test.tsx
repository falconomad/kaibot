// @vitest-environment jsdom
// #1943: the shared pieces of the redesigned Rules screens: stacked company tiles and the two-handle slider.
import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { TileStack } from "./TileStack";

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
