// Owner's recording, 26 Dec 2026: the stock sheet jumped as its answers came in. It is as tall from the start as it can be,
// and the price chart has its own room before its answer, with it and without closes.
import { act, screen } from "@testing-library/react-native";
import { StyleSheet } from "react-native";
import { StockSummary } from "../portfolio/StockSummary";
import { draw } from "../testkit/render";
import { PriceChart, PriceChartBlock } from "../ui/PriceChart";
import { Sheet } from "../ui/Sheet";
import { T } from "../ui/Text";
import { api } from "../webapi";

let mockPut: (i: number | null) => void = () => {};
jest.mock("../ui/useScrub", () => {
  const { useState } = jest.requireActual("react"), { Gesture } = jest.requireActual("react-native-gesture-handler");
  return { useScrub: () => { const [index, set] = useState(null); mockPut = set; return { index, gesture: Gesture.Pan() }; } };
});
const wait = () => act(async () => { await new Promise((r) => setTimeout(r, 0)); });
const pts = [{ session: "2026-12-23", close: 510, avg: 450 }, { session: "2026-12-24", close: 515.47, avg: 451 }];

test("a sheet with answers to come has its height from the start; another is as tall as what it says", async () => {
  const one = await draw(<Sheet open hold="tall" onClose={() => {}} title="HCA" testID="s"><T>x</T></Sheet>);
  const held = StyleSheet.flatten(screen.getByTestId("s").props.style);
  expect(held.height).toBe(held.maxHeight);
  await one.unmount();
  await draw(<Sheet open onClose={() => {}} title="HCA" testID="s"><T>x</T></Sheet>);
  expect(StyleSheet.flatten(screen.getByTestId("s").props.style).height).toBeUndefined();
});

test("the closes are read where the database puts them, and the chart takes the grey chart's place", async () => {
  let answer: (v: unknown) => void = () => {};
  jest.spyOn(api, "priceHistory").mockImplementation(() => new Promise((r) => { answer = r; }));
  await draw(<PriceChartBlock symbol="HCA" />);
  expect(screen.getByLabelText("Loading the price history")).toBeTruthy();
  await act(async () => { answer({ points: [{ session: "2026-12-23", close: 510, sma100: 450 }, { session: "2026-12-24", close: 515.47, sma100: 451 }] }); });
  await wait();
  expect(screen.getByText("$515.47 at the close on 24 Dec")).toBeTruthy();
});

test("no closes: the words stand in the chart's own room", async () => {
  jest.spyOn(api, "priceHistory").mockResolvedValue({ points: [] });
  await draw(<PriceChartBlock symbol="HCA" />);
  await wait();
  const words = screen.getByText("Price history: not enough closes yet.");
  expect(StyleSheet.flatten(words.parent!.props.style).height).toBe(180);
});

test("a finger on the chart: the last close keeps its lines, the day lies over them", async () => {
  await draw(<PriceChart pts={pts} mark={null} />);
  await act(async () => mockPut(0));
  expect(screen.getByTestId("price-rest", { includeHiddenElements: true })).toHaveTextContent(/\$515\.47 at the close on 24 Dec/);
  expect(screen.getByTestId("price-read")).toHaveTextContent(/23 Dec.*\$510\.00/);
  expect(StyleSheet.flatten(screen.getByTestId("price-read").props.style).position).toBe("absolute");
});

test("the summary in grey has the card's lines, not two bars", async () => {
  jest.spyOn(api, "stockSummary").mockReturnValue(new Promise(() => {}));
  await draw(<StockSummary symbol="HCA" />);
  expect(screen.getAllByTestId("ghost-line", { includeHiddenElements: true })).toHaveLength(10);
});
