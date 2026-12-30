// @vitest-environment jsdom
// 30 Dec 2026, the nightly browser check (#2160): a sheet of text only could not be scrolled with the keyboard.
import { act } from "react";
import { afterEach, expect, it } from "vitest";
import { mount, q, unmount } from "./a11y/dom";
import { Sheet } from "./components/Sheet";

afterEach(async () => { await unmount(); });
const body = () => q<HTMLElement>(".sheet-body")!;

it("a sheet with only text can be focused and scrolled; one with a control has no extra stop", async () => {
  await mount(<Sheet open onClose={() => {}} title="PLTR"><p>Long text</p></Sheet>);
  expect(body().getAttribute("tabindex")).toBe("0");
  await unmount();
  await mount(<Sheet open onClose={() => {}} title="PLTR"><button type="button">More</button></Sheet>);
  expect(body().hasAttribute("tabindex")).toBe(false);
});

it("follows content that comes after the sheet opens, and never takes the focus away", async () => {
  await mount(<Sheet open onClose={() => {}} title="PLTR"><p>Loading</p></Sheet>);
  const add = async () => { await act(async () => { body().append(document.createElement("button")); await Promise.resolve(); }); };
  body().focus();
  await add();
  expect(document.activeElement).toBe(body());
  body().blur();
  await add();
  expect(body().hasAttribute("tabindex")).toBe(false);
});
