// @vitest-environment jsdom
// Owner report, 14 Dec 2026: logos were fetched and drawn again on every tab switch (Home -> Results -> Home), the tile
// flashing its placeholder until the image's load event and the colour step ran. A logo that has loaded is now kept
// decoded in memory for the page's life (lib/logos.ts keepImage): a tile that mounts again draws it at once, on its
// stored colour, already faded in, and the colour step does not run again. Images never go to localStorage.
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { act } from "react";
import { mount, unmount } from "./a11y/dom";
import { StockBadge } from "./components/StockBadge";
import { TILES } from "./lib/tile";
import { MAX_IMAGES, _resetLogoCaches, firstSample, hasImage, isBroken, keepImage, markBroken } from "./lib/logos";

const APPLE = "https://cdn.tickerlogos.com/apple.com";
const APPLE_SRC = "/api/logo?t=apple.com"; // what the browser loads (P7-9, #1640); APPLE stays the logo's name
function storage() {
  const m = new Map<string, string>();
  return { m, api: { getItem: (k: string) => m.get(k) ?? null, setItem: (k: string, v: string) => void m.set(k, v), removeItem: (k: string) => void m.delete(k) } };
}
let store: ReturnType<typeof storage>;
// these stocks have no colour in the table here: what is tested must not change with the monthly reading of the logos
beforeEach(() => { const was = { ...TILES }; for (const s of ["AAPL", "DIS", "NBIS"]) delete TILES[s]; return () => { Object.assign(TILES, was); }; });
beforeEach(() => {
  store = storage();
  vi.stubGlobal("localStorage", store.api);
  store.m.set("kb.logo-tiles.v2", JSON.stringify({ "apple.com": { bg: "#1B1E23", fg: "#FAFAFA", pad: 12 } }));
  _resetLogoCaches({ keepStorage: true });
});
afterEach(async () => { await unmount(); vi.unstubAllGlobals(); _resetLogoCaches(); });

const tile = () => document.querySelector<HTMLSpanElement>(".badge.logo")!;
const img = () => tile().querySelector("img")!;
const fire = (type: "load" | "error") => act(async () => { img().dispatchEvent(new Event(type)); });

describe("the logo memory cache: a tile that mounts again draws at once", () => {
  it("first mount: lazy, faded out, on the stored colour; after the load the image is kept", async () => {
    await mount(<StockBadge symbol="AAPL" />);
    expect(img().getAttribute("src")).toBe(APPLE_SRC);
    expect(img().getAttribute("loading")).toBe("lazy");
    expect(img().className).toBe("");                               // not drawn until it has loaded
    expect(tile().style.getPropertyValue("--tile-bg")).toBe("#1B1E23"); // the colour is read at once, not after a sample
    expect(hasImage(APPLE)).toBe(false);
    await fire("load");
    expect(img().className).toBe("loaded");
    expect(hasImage(APPLE)).toBe(true);
  });

  it("a second mount needs no new load and shows no placeholder: drawn eager, already faded in, same colour", async () => {
    await mount(<StockBadge symbol="AAPL" />);
    await fire("load");
    await unmount();                                                // switching to another tab
    await mount(<StockBadge symbol="AAPL" />);                      // and back: no load event fired this time
    expect(img().getAttribute("src")).toBe(APPLE_SRC);
    expect(img().className).toBe("loaded");
    expect(img().getAttribute("loading")).toBe("eager");
    expect(tile().style.getPropertyValue("--tile-bg")).toBe("#1B1E23");
    expect(tile().style.getPropertyValue("--tile-bg")).not.toBe("var(--grey-50)");
    // the load the browser then sends from its memory cache changes nothing
    await fire("load");
    expect(img().className).toBe("loaded");
  });

  it("nothing of the image goes to localStorage: only the domain and colour entries that were there", async () => {
    await mount(<StockBadge symbol="AAPL" />);
    await fire("load");
    expect([...store.m.keys()]).toEqual(["kb.logo-tiles.v2"]);
    expect([...store.m.values()].join("")).not.toMatch(/data:|blob:|base64/);
  });

  it("a source that failed is skipped by the next mount: no second try, no flash of the failed one", async () => {
    await mount(<StockBadge symbol="AAPL" />);
    await fire("error");
    const second = img().getAttribute("src");
    expect(second).not.toBe(APPLE);
    expect(isBroken(APPLE)).toBe(true);
    await unmount();
    await mount(<StockBadge symbol="AAPL" />);
    expect(img().getAttribute("src")).toBe(second);
  });

  it("offline, a failed source is not remembered (tried again on the next mount)", () => {
    vi.stubGlobal("navigator", { onLine: false });
    markBroken(APPLE);
    expect(isBroken(APPLE)).toBe(false);
  });

  it("the colour step runs once per domain per page, even when the sample cannot be read", () => {
    expect(firstSample("apple.com")).toBe(true);
    expect(firstSample("apple.com")).toBe(false);
  });

  it(`holds at most ${MAX_IMAGES} images, letting go of the one used longest ago, and decodes each one kept`, () => {
    const decode = vi.fn(() => Promise.resolve());
    const el = () => ({ decode }) as unknown as HTMLImageElement;
    for (let i = 0; i < MAX_IMAGES; i++) keepImage(`u${i}`, el());
    expect(hasImage("u0")).toBe(true);                              // used now: the newest
    keepImage("one-more", el());
    expect(hasImage("u0")).toBe(true);
    expect(hasImage("u1")).toBe(false);                             // the oldest went
    expect(decode).toHaveBeenCalledTimes(MAX_IMAGES + 1);
  });
});
