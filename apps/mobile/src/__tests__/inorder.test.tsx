// Nothing moves while a page loads (owner, 24 Dec 2026): late cards come in from the top, never above one already shown.
import { act, screen } from "@testing-library/react-native";
import { InOrder, useHold } from "../ui/InOrder";
import { T } from "../ui/Text";
import { draw } from "../testkit/render";

const Late = ({ name, waiting }: { name: string; waiting: boolean }) => { useHold(waiting); return waiting ? null : <T>{name}</T>; };
const page = (a: boolean, b: boolean) => <InOrder gap={16} parts={[<Late key="a" name="first" waiting={a} />, false, <Late key="b" name="second" waiting={b} />, <T key="c">third</T>]} />;
beforeEach(() => jest.useFakeTimers());
afterEach(() => jest.useRealTimers());

test("a card waits for every card above it", async () => {
  const p = await draw(page(true, true));
  expect(screen.queryByText("third")).toBeNull(); // the queries leave out what display: none hides
  await p.rerender(page(true, false));
  expect(screen.queryByText("second")).toBeNull();
  await p.rerender(page(false, false));
  for (const x of ["first", "second", "third"]) expect(screen.getByText(x)).toBeTruthy();
});
test("nothing late: all of it at once", async () => {
  await draw(page(false, false));
  for (const x of ["first", "second", "third"]) expect(screen.getByText(x)).toBeTruthy();
});
test("a card that never answers holds the others for four seconds at most", async () => {
  await draw(page(true, false));
  await act(async () => { jest.advanceTimersByTime(3_900); });
  expect(screen.queryByText("third")).toBeNull();
  await act(async () => { jest.advanceTimersByTime(200); });
  expect(screen.getByText("second")).toBeTruthy(); expect(screen.getByText("third")).toBeTruthy();
});
