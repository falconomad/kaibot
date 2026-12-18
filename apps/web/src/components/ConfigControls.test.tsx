// Accessibility contract of the config controls (#80; the Strategy / Fine-tune pages that used the slider, stepper and pill
// switch were removed in #1602). No DOM library is installed, so the markup is
// checked through react-dom/server and the keyboard logic through the pure helper the components call.
import { describe, expect, it } from "vitest";
import { renderToStaticMarkup } from "react-dom/server";
import { RadioGroup, Switch, radioKeyTarget } from "./ConfigControls";
import { Skeleton } from "./Skeleton";
import appCss from "../app.css?raw";
import listsCss from "../pages/lists.css?raw";
// #723: the list editor's rules come with its chunk (pages/lists.css); together they are what that page gets
const css = `${appCss}\n${listsCss}`;

const noop = () => {};
const tags = (html: string, tag: string) => html.match(new RegExp(`<${tag}\\b[^>]*>`, "g")) ?? [];
const attr = (tagHtml: string | undefined, name: string) => new RegExp(`\\s${name}="([^"]*)"`).exec(tagHtml ?? "")?.[1] ?? null;

describe("RadioGroup", () => {
  const opts = [{ value: "a", label: "Alpha" }, { value: "b", label: "Beta" }, { value: "c", label: "Gamma", disabled: true }, { value: "d", label: "Delta" }];
  const html = renderToStaticMarkup(<RadioGroup label="Pick one" options={opts} value="b" onChange={noop} />);
  const radios = tags(html, "button");

  it("is a labelled radiogroup of radios with exactly one checked", () => {
    expect(html).toMatch(/^<div role="radiogroup" aria-label="Pick one"/);
    expect(radios).toHaveLength(4);
    expect(radios.every((r) => attr(r, "role") === "radio" && attr(r, "type") === "button")).toBe(true);
    expect(radios.map((r) => attr(r, "aria-checked"))).toEqual(["false", "true", "false", "false"]);
  });

  it("has one tab stop, on the checked option (roving tabindex)", () => {
    expect(radios.map((r) => attr(r, "tabindex"))).toEqual(["-1", "0", "-1", "-1"]);
  });

  it("puts the tab stop on the first enabled option when nothing is checked, and never on a disabled one", () => {
    const none = tags(renderToStaticMarkup(<RadioGroup label="x" options={[{ ...opts[0], disabled: true }, ...opts.slice(1)]} value={null} onChange={noop} />), "button");
    expect(none.map((r) => attr(r, "tabindex"))).toEqual(["-1", "0", "-1", "-1"]);
    const onDisabled = tags(renderToStaticMarkup(<RadioGroup label="x" options={opts} value="c" onChange={noop} />), "button");
    expect(onDisabled.map((r) => attr(r, "tabindex"))).toEqual(["0", "-1", "-1", "-1"]);
  });

  it("marks disabled options with aria-disabled so they are still announced", () => {
    expect(radios.map((r) => attr(r, "aria-disabled"))).toEqual([null, null, "true", null]);
  });

  it("names a rich option by its label and reads the rest of the card as its description", () => {
    const rich = renderToStaticMarkup(<RadioGroup labelledBy="h" value="p" onChange={noop}
      options={[{ value: "p", label: "Steady", content: <span>card</span>, description: "Fewer, calmer trades. About 12 trades a month." }, { value: "q", label: "Plain" }]} />);
    expect(rich).toMatch(/^<div role="radiogroup" aria-labelledby="h"/);
    const [first, second] = tags(rich, "button");
    expect(attr(first, "aria-label")).toBe("Steady");
    const id = attr(first, "aria-describedby");
    expect(id).toBeTruthy();
    expect(rich).toContain(`<span id="${id}" class="sr-only">Fewer, calmer trades. About 12 trades a month.</span>`);
    expect(attr(second, "aria-label")).toBeNull();
    expect(attr(second, "aria-describedby")).toBeNull();
  });
});

describe("radioKeyTarget (keyboard)", () => {
  const enabled = [0, 1, 3];
  it("moves with the arrows, wraps around and skips disabled options", () => {
    expect(radioKeyTarget("ArrowRight", 0, enabled)).toBe(1);
    expect(radioKeyTarget("ArrowDown", 1, enabled)).toBe(3);
    expect(radioKeyTarget("ArrowRight", 3, enabled)).toBe(0);
    expect(radioKeyTarget("ArrowLeft", 0, enabled)).toBe(3);
    expect(radioKeyTarget("ArrowUp", 3, enabled)).toBe(1);
  });
  it("jumps with Home and End", () => {
    expect(radioKeyTarget("Home", 3, enabled)).toBe(0);
    expect(radioKeyTarget("End", 0, enabled)).toBe(3);
  });
  it("leaves every other key alone (Tab, Space, Enter, letters)", () => {
    for (const k of ["Tab", " ", "Enter", "a", "Escape"]) expect(radioKeyTarget(k, 1, enabled)).toBeNull();
  });
  it("recovers when focus sits on a disabled option", () => {
    expect(radioKeyTarget("ArrowRight", 2, enabled)).toBe(3);
    expect(radioKeyTarget("ArrowLeft", 2, enabled)).toBe(1);
    expect(radioKeyTarget("ArrowRight", 4, enabled)).toBe(0);
  });
  it("does nothing when no option is enabled", () => {
    expect(radioKeyTarget("ArrowRight", 0, [])).toBeNull();
    expect(radioKeyTarget("Home", 0, [])).toBeNull();
  });
});

describe("Switch", () => {
  it("is a native button with role switch, a name and its state", () => {
    const on = renderToStaticMarkup(<Switch label="Dip reversal" on onChange={noop} />);
    expect(on).toMatch(/^<button type="button" role="switch" aria-checked="true" aria-label="Dip reversal"/);
    expect(on).toContain('<span aria-hidden="true">');
    const off = renderToStaticMarkup(<Switch label="Dip reversal" on={false} disabled onChange={noop} />);
    expect(off).toContain('aria-checked="false"');
    expect(off).toMatch(/\sdisabled=""/);
  });
});

describe("Skeleton (Suspense fallback)", () => {
  it("announces loading in every variant", () => {
    for (const v of ["list", "detail", "dashboard", "center"] as const)
      expect(renderToStaticMarkup(<Skeleton variant={v} />)).toMatch(/role="status" aria-busy="true" aria-label="Loading"/);
  });
});

describe("page-level accessibility rules", () => {
  it("turns off animation and transitions for prefers-reduced-motion", () => {
    expect(css).toMatch(/@media \(prefers-reduced-motion: reduce\) \{\s*\*, \*::before, \*::after \{ animation: none !important; transition: none !important; \}/);
  });
  it("shows keyboard focus on every kind of control, including the search pills and the details summary", () => {
    expect(css).toMatch(/button:focus-visible, a:focus-visible, input:focus-visible, select:focus-visible \{ outline: 2px solid/);
    expect(css).toMatch(/summary:focus-visible \{ outline: 2px solid/);
    expect(css).toMatch(/\.kb-search:focus-within \{ outline: 2px solid/);
  });
});
