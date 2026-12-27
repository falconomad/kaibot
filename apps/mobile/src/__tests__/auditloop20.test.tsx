// Audit loop, round 20 on the phones.
import { fireEvent, screen } from "@testing-library/react-native";
import { useState } from "react";
import { potText } from "@kaibot/shared/profiles/startview";
import type { ProfileStart } from "@kaibot/shared/profiles/useStart";
import type { ProfileField } from "@kaibot/shared/profiles/custom/contract";
import { ValueSlider } from "../custom/rows";
import { StartFooter } from "../profiles/StartFooter";
import { draw } from "../testkit/render";
import { PriceChart } from "../ui/PriceChart";

test("R20, remark R1: the label has the first buy's own day, also when that day's close is missing", async () => {
  const pts = ["2026-11-17", "2026-11-19", "2026-11-20"].map((session, i) => ({ session, close: 100 + i, avg: null }));  // no close of 18 Nov
  await draw(<PriceChart pts={pts} mark={{ session: "2026-11-18", price: 106.92 }} />);
  expect(screen.getByRole("image").props.accessibilityLabel).toBe("Price $102.00 at the last close; first bought 18 Nov, average $106.92");
});

const sent = jest.fn(async () => ({}));
function Page({ from }: { from: number | null }) {
  const [amount, setAmount] = useState(from);
  const s = { start: { mutateAsync: sent, isPending: false, isError: false, error: null }, amount, setAmount, current: null, sideLive: false, runsKnown: true, held: null, since: false, fresh: true, unread: false,
    waiting: null, runs: { isError: false }, book: { isPending: false }, health: { data: { heartbeat: [], pending_commands: [] } } } as unknown as ProfileStart;
  return <StartFooter s={s} intent={{ kind: "guided", settings: { level: "balanced" } }} />;
}
const field = () => screen.getByTestId("pot"), now = () => field().props.value as string, put = (x: string) => fireEvent.changeText(field(), x);
/** a new amount over the selected one: the first key replaces it, the others go behind what the field shows */
const keys = async (text: string) => { await put(text[0] ?? ""); for (const k of text.slice(1)) await put(now() + k); };
/** all that was typed, without the signs the field itself writes */
const like = (s: string) => s.replace(/[$.,\s]/g, "");
/** what the button says is what is sent; null: nothing can be sent, and the button names no amount */
async function sends(amount: number | null) {
  const b = screen.getByTestId("start-run");
  expect(b).toHaveTextContent(`Start as the main run${amount === null ? "" : ` · ${potText(amount)}`}`);
  if (amount === null) expect(b).toBeDisabled(); else expect(b).toBeEnabled();
}
const CASES: [string, number | null][] = [["1000,00", 1000], ["1000.00", 1000], ["$1,000.00", 1000], ["1.000,00", 1000], ["1,000", 1000], ["1.000", 1000], ["950,00", null], ["95000,50", null], ["-5000", null], ["", null], ["abc", null]];
describe.each([["typed key by key", keys], ["pasted", put]] as const)("R20-APP-1: the pot, %s", (_how, enter) => {
  test.each(CASES)("%s gives %s", async (text, amount) => {
    await draw(<Page from={10_000} />);
    await enter(text); await sends(amount);
    expect(like(now())).toBe(like(text));
    await fireEvent(field(), "blur"); if (amount === null) expect(like(now())).toBe(like(text)); else expect(now()).toBe(potText(amount)); await sends(amount);
    if (amount === null) return;
    sent.mockClear(); await fireEvent.press(screen.getByTestId("start-run")); expect(sent).toHaveBeenCalledWith(expect.objectContaining({ amount }));
  });
});
test("R20-APP-1: a digit deleted from or added to an amount that stands there; cents say why not", async () => {
  await draw(<Page from={12_345} />);
  await put("$12,34"); expect(now()).toBe("$1,234"); await sends(1234);
  await put("$1,2345"); expect(now()).toBe("$12,345"); await sends(12_345);
  await put("$12,45"); expect(now()).toBe("$1,245"); await sends(1245);
  await put("$1,245,50"); await sends(null); expect(screen.getByText("The pot must be $1,000 to $100,000. Whole dollars only, without cents.")).toBeTruthy();
});
test("R20-APP-1: the rule builder's dollars: 10,000 is ten thousand", async () => {
  const put1 = jest.fn(), bad = jest.fn(), f = { key: "test_pot", type: "number", label: "Pot to start with", min: 1000, max: 1_000_000, step: 1000, unit: null } as unknown as ProfileField;
  await draw(<ValueSlider f={f} value={100_000} disabled={false} put={put1} bad={bad} colour="#000000" />);
  await fireEvent.changeText(screen.getByLabelText(/, the number$/), "10,000");
  expect(put1).toHaveBeenLastCalledWith(10_000); expect(bad).toHaveBeenLastCalledWith(false);
});
