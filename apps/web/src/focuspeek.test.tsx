import { describe, expect, it } from "vitest";
import appCss from "./app.css?raw";
import listsCss from "./pages/lists.css?raw";
// #723: the list editor's rules come with its chunk (pages/lists.css); together they are what that page gets
const css = `${appCss}\n${listsCss}`;
import tokens from "./v4tokens.css?raw";

// 17 Nov 2026's focus groups lived on the retired Strategy page, removed in #1602; the text-size step stays.
describe("text sizes (17 Nov 2026)", () => {
  it("text is one step larger: captions 13 px, small 15 px, body 17 px", () => {
    expect(tokens).toContain("--t-md: 17px; --t-sm: 15px; --t-cap: 13px;");
    expect(css.replace(".intel .tag { font-size: 10px;", "")).not.toMatch(/font-size: 1[01]px/); // Intel's Beta tag: owner, 31 Dec 2026
  });
});
