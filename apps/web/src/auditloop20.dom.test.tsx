// @vitest-environment jsdom
// Audit loop, round 20 (the phones': apps/mobile/src/__tests__/auditloop20.test.tsx): what is typed in the pot field is what is sent.
import { useState } from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { doing, mount, q, reducedMotionOn, unmount } from "./a11y/dom";
import { StartFooter } from "./profiles/StartFooter";
import { potText } from "./profiles/startview";
import type { ProfileStart } from "./profiles/useStart";

const sent = vi.fn();
function Page({ from }: { from: number | null }) {
  const [amount, setAmount] = useState(from);
  const s = { start: { mutate: sent, isPending: false, isError: false, error: null }, amount, setAmount, current: null, sideLive: false, runsKnown: true, held: null, since: false, fresh: true, unread: false,
    waiting: null, runs: { isError: false }, book: { isPending: false }, health: { data: { heartbeat: [], pending_commands: [] } } } as unknown as ProfileStart;
  return <StartFooter s={s} intent={{ kind: "guided", settings: { level: "balanced" } }} />;
}
beforeEach(() => { reducedMotionOn(); sent.mockClear(); });
afterEach(async () => { await unmount(); });

const field = () => q<HTMLInputElement>("#pf-pot")!, button = () => q<HTMLButtonElement>(".pf-foot .primary")!;
/** as a browser does it: the text between `a` and `b` is replaced, the cursor stands behind what was put in, then the event */
const put = (text: string, a = field().selectionStart!, b = field().selectionEnd!, inputType = "insertText") => doing(() => {
  const f = field(), v = f.value;
  Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, "value")!.set!.call(f, v.slice(0, a) + text + v.slice(b));
  f.setSelectionRange(a + text.length, a + text.length);
  f.dispatchEvent(new InputEvent("input", { bubbles: true, inputType }));
});
const erase = (at = field().selectionStart!) => put("", at - 1, at, "deleteContentBackward");
const keys = async (text: string) => { await put(text[0] ?? "", 0, field().value.length); for (const k of text.slice(1)) await put(k); };
const paste = (text: string) => put(text, 0, field().value.length, "insertFromPaste");
const leave = () => doing(() => { field().dispatchEvent(new FocusEvent("focusout", { bubbles: true })); });
/** all that was typed, without the signs the field itself writes (and the zeros in front, which it never kept) */
const like = (s: string) => s.replace(/[$.,\s]/g, "").replace(/^0+/, "");
/** what the button says is what is sent; null: nothing can be sent, and the button names no amount */
async function sends(amount: number | null) {
  expect(button().textContent).toBe(`Start as the main run${amount === null ? "" : ` · ${potText(amount)}`}`);
  expect(button().disabled).toBe(amount === null);
  sent.mockClear(); await doing(() => { button().click(); });
  expect(sent.mock.calls.map((c) => c[0].amount)).toEqual(amount === null ? [] : [amount]);
}

const RANGE = "The pot must be $1,000 to $100,000.";
const CASES: [string, number | null, string?][] = [
  ["1000,00", 1000], ["1000.00", 1000], ["$1,000.00", 1000], ["1.000,00", 1000], ["1,000", 1000], ["1.000", 1000], ["1000", 1000], ["1000.", 1000], ["1000,5", null, "Whole dollars only"], ["95000", 95000], ["95.000,00", 95000],
  ["100,000", 100000], ["1 000", 1000], ["950,00", null, RANGE], ["950.00", null, RANGE], ["95000,50", null, "Whole dollars only, without cents."], ["-5000", null, RANGE], ["1000000", null, RANGE], ["", null, "Type the pot"], ["0", null, "Type the pot"], ["abc", null, "Type the pot"], ["5000abc", null, "Type the pot"],
  ["1000,000", null, "$1,000 to $100,000."], ["10,00,000", null, "Type the pot"], ["0,500", null, "Type the pot"]];
describe.each([["typed key by key", keys], ["pasted", paste]] as const)("R20-APP-1: the pot, %s", (_how, enter) => {
  it.each(CASES)("%s gives %s", async (text, amount, says) => {
    for (const from of [null, 10_000]) {
      await mount(<Page from={from} />);
      await enter(text); expect(like(field().value)).toBe(like(text)); await sends(amount);
      if (says) expect(q(".pf-foot")!.textContent).toContain(says);
      await leave(); if (amount === null) expect(like(field().value)).toBe(like(text)); else expect(field().value).toBe(potText(amount));
      await sends(amount); await unmount();
    }
  });
});

describe("R20-APP-1: an amount that stands there is changed", () => {
  it("a digit deleted at the end, in the middle and at the front; the cursor stays between the same digits", async () => {
    await mount(<Page from={12_345} />);
    await erase(7); expect([field().value, field().selectionStart]).toEqual(["$1,234", 6]); await sends(1234);
    await put("5"); expect([field().value, field().selectionStart]).toEqual(["$12,345", 7]); await sends(12_345);
    await erase(5); expect([field().value, field().selectionStart]).toEqual(["$1,245", 4]); await sends(1245);
    await put("3"); expect([field().value, field().selectionStart]).toEqual(["$12,345", 5]); await sends(12_345);
    await erase(2); expect([field().value, field().selectionStart]).toEqual(["$2,345", 1]); await sends(2345);
  });
  it("the comma can be deleted, and the digit before it after that", async () => {
    await mount(<Page from={12_345} />);
    await erase(4); expect([field().value, field().selectionStart]).toEqual(["$12345", 3]); await sends(12_345);
    await erase(); expect([field().value, field().selectionStart]).toEqual(["$1,345", 3]); await sends(1345);
  });
  it("cents typed behind it are cents; taken away again they leave the same amount", async () => {
    await mount(<Page from={1000} />);
    await put(",", 6, 6); await put("0"); await put("0"); expect(field().value).toBe("$1,000,00"); await sends(1000);
    await erase(); await erase(); await erase(); expect(field().value).toBe("$1,000"); await sends(1000);
    await put("0"); expect(field().value).toBe("$10,000"); await sends(10_000);
  });
  it("950,00 pasted over $950,000 is $950, not $95,000", async () => {
    await mount(<Page from={null} />);
    await keys("950,000"); await sends(null);
    await paste("950,00"); await sends(null); expect(field().value).toBe("950,00");
    await paste("$10,00"); await sends(null);
  });
  it("Less and More write the amount anew", async () => {
    await mount(<Page from={null} />);
    await keys("2000,00"); await doing(() => { q<HTMLButtonElement>('[aria-label="More"]')!.click(); }); expect(field().value).toBe("$2,500"); await sends(2500);
    await doing(() => { q<HTMLButtonElement>('[aria-label="Less"]')!.click(); }); expect(field().value).toBe("$2,000"); await sends(2000);
  });
});
