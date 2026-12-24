// Nothing moves while a page loads (owner's recording, 24 Dec 2026): the extended-hours lines and the company logos have a
// grey place from the first moment, and what comes takes that place.
import { act, fireEvent, screen } from "@testing-library/react-native";
import { StyleSheet } from "react-native";
import { EXT_GHOST, OFF_TEXT } from "@kaibot/shared/extended";
import { META } from "@kaibot/shared/tile";
import { ExtendedPot } from "../home/HomeScreen";
import { draw } from "../testkit/render";
import { FactStrip } from "../ui/Cards";
import { CompanyTile } from "../ui/CompanyTile";
import { Ghost } from "../ui/Skeleton";

jest.mock("../env", () => ({ ...jest.requireActual<object>("../env"), WEB_URL: "https://kaibo.example" }));
jest.mock("expo-image", () => { const { View } = jest.requireActual<typeof import("react-native")>("react-native"); return { Image: (p: object) => <View testID="logo" {...p} /> }; });

let land: (r: Response) => void = () => {};
beforeEach(() => { globalThis.fetch = (() => new Promise<Response>((r) => { land = r; })) as typeof fetch; });
const size = () => { const s = StyleSheet.flatten(screen.getByLabelText(/^[A-Z]+$/).props.style) as { width: number; height: number }; return [s.width, s.height]; };
const reply = (status: number, body: object = {}) => act(async () => { land({ ok: status < 400, status, json: () => Promise.resolve(body) } as Response); await new Promise((r) => setTimeout(r, 0)); });

test("the extended-hours lines: grey while on their way, then in the same room; outside the window nothing", async () => {
  const room = () => EXT_GHOST.map((x) => screen.getByText(x, { includeHiddenElements: true })).length;
  await draw(<ExtendedPot v={{ state: "hidden", waiting: true }} />);
  expect(screen.getByTestId("ext-wait")).toBeTruthy();
  expect([room(), screen.queryByText(EXT_GHOST[0])]).toEqual([2, null]); // held, not read aloud
  await screen.rerender(<ExtendedPot v={{ state: "none", delayed: false, off: true }} />);
  expect([room(), !!screen.getByText(OFF_TEXT)]).toEqual([2, true]);
  await screen.rerender(<ExtendedPot v={{ state: "none", delayed: false }} waiting />); // stored figures: today's answer is still to come
  expect(screen.getByTestId("ext-wait")).toBeTruthy();
  await screen.rerender(<ExtendedPot v={{ state: "hidden" }} />);
  expect([screen.queryByTestId("ext-wait"), screen.queryByTestId("ext-pot")]).toEqual([null, null]);
});
test("a logo: grey until it is drawn, and at once the next time; the tile keeps its size", async () => {
  delete META.QS;
  await draw(<CompanyTile symbol="QS" label />);
  expect([!!screen.getByTestId("tile-wait", { includeHiddenElements: true }), screen.queryByText("QS")]).toEqual([true, null]);
  const was = size();
  await reply(200, { domain: "qs.com" });
  expect(screen.getByTestId("tile-wait")).toBeTruthy();
  await fireEvent(screen.getByTestId("logo"), "load");
  expect(screen.queryByTestId("tile-wait")).toBeNull();
  expect(size()).toEqual(was);
  await screen.unmount();
  await draw(<CompanyTile symbol="QS" label />);
  expect(screen.queryByTestId("tile-wait")).toBeNull();
});
test("a stock with no logo: its letters, once that is known", async () => {
  delete META.QT;
  await draw(<CompanyTile symbol="QT" label />);
  expect(screen.queryByText("QT")).toBeNull();
  await reply(404);
  await fireEvent(screen.getByTestId("logo"), "error"); // the last source, by its ticker, has none either
  expect(screen.getByText("QT", { includeHiddenElements: true })).toBeTruthy();
});
test("a figure on its way is a grey bar, never a word that changes", async () => {
  await draw(<FactStrip facts={[{ label: "Orders", value: "Loading…", wait: true }]} />);
  expect([!!screen.getByText("Orders"), screen.queryByText("Loading…")]).toEqual([true, null]);
});

test("two lines of words on their way are two bars, each lower than its line, and what replaces a grey block fades in", async () => {
  await draw(<Ghost size="sm">{"one long line of words that wraps"}</Ghost>);
  expect(screen.getAllByTestId("ghost-line", { includeHiddenElements: true })).toHaveLength(1); // before the phone has said where its lines are
  await fireEvent(screen.getByText(/one long line/, { includeHiddenElements: true }), "textLayout", { nativeEvent: { lines: [{ y: 0, width: 200, height: 22 }, { y: 22, width: 90, height: 22 }] } });
  const bars = screen.getAllByTestId("ghost-line", { includeHiddenElements: true });
  expect(bars.map((b) => [b.props.style.top, b.props.style.width])).toEqual([[0, 200], [22, 90]]);
  expect(screen.getAllByTestId("wave", { includeHiddenElements: true })).toHaveLength(2);
});
