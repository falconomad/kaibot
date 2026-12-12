// @vitest-environment jsdom
// #1347 / #1322 (docs/design/page_map_v5.md sections 3, 4 and 10): the header's menu button. It is a button (never a
// link) with aria-haspopup="menu" and aria-expanded; opening moves focus to the first item; arrow keys, Home and End
// move; Escape closes and returns focus to the button.
import { afterEach, describe, expect, it } from "vitest";
import { doing, mount, press, unmount } from "./a11y/dom";
import { NavMenu } from "./components/NavMenu";

afterEach(() => unmount());

const items = [{ to: "/gate", label: "Go / no-go" }, { to: "/health", label: "Engine", dot: "breach" as const, ariaLabel: "Engine, halted" },
  { to: "/how", label: "How it decides" }];
const btn = () => document.querySelector<HTMLButtonElement>(".navmenu-btn")!;
const focused = () => document.activeElement?.textContent;

describe("NavMenu", () => {
  it("is a button with aria-haspopup=menu and aria-expanded, and no link inside a button", async () => {
    await mount(<NavMenu label="More" items={items} />);
    expect(btn().tagName).toBe("BUTTON");
    expect(btn().getAttribute("aria-haspopup")).toBe("menu");
    expect(btn().getAttribute("aria-expanded")).toBe("false");
    expect(document.querySelector("[role=menu]")).toBeNull();
    await doing(() => btn().click());
    expect(btn().getAttribute("aria-expanded")).toBe("true");
    expect(btn().querySelector("a")).toBeNull();
    expect(document.querySelectorAll("[role=menu] a[role=menuitem]")).toHaveLength(3);
  });
  it("focus moves in; arrows, Home and End move; Escape closes and returns focus", async () => {
    await mount(<NavMenu label="More" items={items} />);
    btn().focus();
    await doing(() => btn().click());
    expect(focused()).toBe("Go / no-go");
    await press("ArrowDown"); expect(focused()).toBe("Engine");
    await press("ArrowUp"); await press("ArrowUp"); expect(focused()).toBe("How it decides");
    await press("Home"); expect(focused()).toBe("Go / no-go");
    await press("End"); expect(focused()).toBe("How it decides");
    await press("Escape");
    expect(document.querySelector("[role=menu]")).toBeNull();
    expect(document.activeElement).toBe(btn());
  });
  it("the dot is never the only cue: the item's name says it", async () => {
    await mount(<NavMenu label="More" items={items} dot="breach" buttonLabel="More, halted" />);
    expect(btn().getAttribute("aria-label")).toBe("More, halted");
    await doing(() => btn().click());
    expect(document.querySelector('[role=menuitem][aria-label="Engine, halted"] .nav-dot.breach')).not.toBeNull();
  });
  it("an action item (Sign out) is a button and runs once", async () => {
    let n = 0;
    await mount(<NavMenu label="Account" items={[{ label: "Sign out", onSelect: () => { n++; } }]} />);
    await doing(() => btn().click());
    const so = document.querySelector<HTMLButtonElement>("button[role=menuitem]")!;
    await doing(() => so.click());
    expect(n).toBe(1);
    expect(document.querySelector("[role=menu]")).toBeNull();
  });
});
