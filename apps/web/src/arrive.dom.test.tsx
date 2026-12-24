// @vitest-environment jsdom
// The skeletons (owner, 24 Dec 2026): a wave passes over whatever is grey, two lines of words on their way stay apart, and
// what takes a skeleton's place fades in (lib/arrive.ts).
import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
vi.mock("./lib/api", async () => ({ ...(await import("./pages/testkit-api")), api: {} }));

import css from "./app.css?raw";
import { ExtendedPot } from "./components/Extended";
import { watchArrivals } from "./lib/arrive";

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;
let root: Root, stop: () => void, reduce = false, faded: Element[] = [];
beforeEach(() => {
  reduce = false; faded = [];
  window.matchMedia = ((q: string) => ({ matches: reduce && /prefers-reduced-motion/.test(q), media: q, addEventListener() {}, removeEventListener() {} })) as never;
  HTMLElement.prototype.animate = vi.fn(function (this: HTMLElement) { faded.push(this); return {} as Animation; });
  document.body.innerHTML = "<main></main>";
  root = createRoot(document.querySelector("main")!); stop = watchArrivals();
});
afterEach(async () => { stop(); await act(async () => root.unmount()); });
const draw = async (ui: React.ReactNode) => { await act(async () => root.render(ui)); await Promise.resolve(); };
const names = () => faded.map((e) => e.id || e.tagName.toLowerCase());

describe("what was on its way fades in", () => {
  it("a page in place of its skeleton, once; a later change does not fade", async () => {
    await draw(<div key="wait" className="psk"><i className="sk" /></div>);
    expect(names()).toEqual([]);
    await draw(<section key="page" id="page"><b>1</b></section>);
    expect(names()).toEqual(["page"]);
    await draw(<section key="page" id="page"><b>1</b><b id="late">2</b></section>);
    expect(names()).toEqual(["page"]);
  });
  it("not one skeleton after another", async () => {
    await draw(<div key="a" className="psk"><i className="sk" /></div>);
    await draw(<div key="b"><div className="psk"><i className="sk" /></div></div>);
    expect(names()).toEqual([]);
  });
  it("words in place of a bar: the line they stand in", async () => {
    await draw(<p id="line"><span className="sk sk-t">000</span></p>);
    await draw(<p id="line">NVIDIA</p>);
    expect(names()).toEqual(["line"]);
  });
  it("a part whose turn it is (Reserve's InOrder)", async () => {
    await draw(<div className="in-order" hidden><p id="part" /></div>);
    await draw(<div className="in-order" hidden={false}><p id="part" /></div>);
    expect(names()).toEqual(["part"]);
  });
  it("nothing with reduced motion", async () => {
    reduce = true;
    await draw(<i key="a" className="sk" />); await draw(<p key="b" />);
    expect(names()).toEqual([]);
  });
});

it("the extended-hours lines wait as bars of their own, one per line of words, and the words fade in", async () => {
  await draw(<ExtendedPot v={{ state: "hidden", waiting: true }} />);
  expect([...document.querySelectorAll(".ext-pot p")].map((p) => p.querySelectorAll(".sk-lines > .sk").length > 1)).toEqual([true, true]);
  await draw(<ExtendedPot v={{ state: "ok", pot: 95_840.12, delta: 0, pct: 0.3, at: 0, session: "pre", delayed: true, traded: 20, held: 20, by: {} }} />);
  expect(document.querySelector(".sk")).toBeNull();
  expect(names()).toEqual(["span", "span"]);
});

it("the wave moves by transform, over every kind of grey block; bars are lower than their line", () => {
  expect(css).toMatch(/@keyframes kb-wave \{ to \{ transform: translateX\(100%\); \} \}/);
  expect(css).toMatch(/:is\(\.sk, \.badge\.wait, \.reserve\[data-held\] > \.reserve-in:empty\)::before \{[^}]*animation: kb-wave/);
  expect(css).toMatch(/\.sk-lines \.sk \{[^}]*height: \.72em/);
  expect(css).not.toMatch(/kb-breathe/);
});
