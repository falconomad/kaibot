// Owner, 23 Dec 2026: nothing on Home moves while a finger goes along the chart. The legend keeps its words (and so its
// lines) and the day is read in a line laid over it.
import { act, screen } from "@testing-library/react-native";
import { StyleSheet } from "react-native";
import { draw } from "../testkit/render";
import { PotChart } from "../ui/PotChart";
import { PriceChart } from "../ui/PriceChart";

let mockPut: (i: number | null) => void = () => {};
jest.mock("../ui/useScrub", () => {
  const { useState } = jest.requireActual("react"), { Gesture } = jest.requireActual("react-native-gesture-handler");
  return { useScrub: () => { const [index, set] = useState(null); mockPut = set; return { index, gesture: Gesture.Pan() }; } };
});
const data = [95_000, 94_821, 93_100, 93_658].map((pot, i) => ({ session: `2026-12-1${i + 4}`, pot, spy: 95_000 - i * 90 }));

test("the legend keeps its words under a finger; the day lies over it and goes with the finger", async () => {
  await draw(<PotChart data={data} start={95_000} />);
  const legend = () => screen.getByTestId("chart-legend", { includeHiddenElements: true });
  expect(legend()).toHaveTextContent(/kaibo −1\.4%/);
  expect(screen.queryByTestId("chart-read")).toBeNull();
  for (const [i, day, pot] of [[0, "Mon 14 Dec", "$95,000"], [1, "Tue 15 Dec", "$94,821"]] as const) {
    await act(async () => mockPut(i));
    expect(legend()).toHaveTextContent(/kaibo −1\.4%/);
    expect(screen.getByTestId("chart-read")).toHaveTextContent(new RegExp(`${day}.*\\${pot}`));
    expect(StyleSheet.flatten(screen.getByTestId("chart-read").props.style).position).toBe("absolute");
  }
  await act(async () => mockPut(null));
  expect(screen.queryByTestId("chart-read")).toBeNull();
});

test("R1-PHONE-5: bought before the first close shown has no point; the last close has its date, never \"now\"", async () => {
  const pts = Array.from({ length: 90 }, (_, i) => ({ session: new Date(Date.UTC(2026, 6, 16) + i * 86_400_000).toISOString().slice(0, 10), close: 150 + i, avg: null }));
  const chart = (session: string) => draw(<PriceChart pts={pts} mark={{ session, label: "Bought", price: 40 }} />);
  const old = await chart("2026-04-02");
  expect(screen.getByRole("image").props.accessibilityLabel).toBe("Price $239.00 at the last close");
  expect(screen.getByText("$239.00 at the close on 13 Oct")).toBeTruthy();
  await old.unmount(); await chart("2026-07-16");
  expect(screen.getByRole("image").props.accessibilityLabel).toBe("Price $239.00 at the last close; bought 16 Jul at $40.00");
});
