// Home's four states and its content, rendered natively with React Native Testing Library against a fake kb_* API.
import { QueryClient, QueryClientProvider, onlineManager } from "@tanstack/react-query";
import { act, render, screen } from "@testing-library/react-native";
import type { ReactNode } from "react";
import type { KbApi } from "@kaibot/shared/kbapi";
import { parseSeries } from "@kaibot/shared/book";
import { HomeScreen } from "../home/HomeScreen";
import { ThemeProvider } from "../theme";
import { RUN, overview, seriesRaw } from "../testkit/fixtures";

const at = () => new Date("2026-12-12T15:00:00Z");
let qc: QueryClient;
async function wrap(ui: ReactNode) {
  qc = new QueryClient({ defaultOptions: { queries: { retry: false, gcTime: Infinity } } });
  return render(<ThemeProvider scheme="dark"><QueryClientProvider client={qc}>{ui}</QueryClientProvider></ThemeProvider>);
}
const kb = (over: Partial<KbApi> = {}): KbApi => ({
  me: jest.fn(async () => null), runs: jest.fn(async () => [RUN]), overview: jest.fn(async () => overview()),
  book: jest.fn(async () => ({ runId: RUN.id, session: null, positions: [] }) as never), equitySeries: jest.fn(async () => parseSeries(seriesRaw)),
  health: jest.fn(async () => ({}) as never), ...over,
});

afterEach(() => { qc?.clear(); onlineManager.setOnline(true); });

test("loading, then the pot, its change, the comparison with SPY and the experiment row", async () => {
  await wrap(<HomeScreen kb={kb()} now={at} />);
  expect(screen.getByLabelText("Loading Home")).toBeTruthy();
  expect(await screen.findByTestId("pot")).toHaveTextContent("$95,600.00");
  expect(screen.getByText(/all time/)).toHaveTextContent("+$600.00 all time");
  expect(screen.getByTestId("vs")).toHaveTextContent(/the same amount in SPY by \$/);
  expect(screen.getByText("Test phase: paper only, testing the systems")).toBeTruthy();
  expect(screen.getByLabelText("Chart view")).toBeTruthy();
  expect(screen.getByRole("radio", { name: "Below peak" })).toBeTruthy();
  expect(screen.getByLabelText(/^Pot chart: pot \$95,600\.00/)).toBeTruthy();
});

test("no run yet: an empty state, not a zero pot", async () => {
  await wrap(<HomeScreen kb={kb({ runs: jest.fn(async () => []) })} now={at} />);
  expect(await screen.findByText("No run yet")).toBeTruthy();
  expect(screen.queryByTestId("pot")).toBeNull();
});

test("an error says what failed and offers a retry", async () => {
  await wrap(<HomeScreen kb={kb({ overview: jest.fn(async () => { throw new Error("permission denied for function kb_overview"); }) })} now={at} />);
  expect(await screen.findByText("The run overview could not be loaded")).toBeTruthy();
  expect(screen.getByText(/permission denied/)).toBeTruthy();
  expect(screen.getByRole("button", { name: "Try again" })).toBeTruthy();
});

test("offline: the strip says the figures are the last ones read", async () => {
  await wrap(<HomeScreen kb={kb()} now={at} />);
  await screen.findByTestId("pot");
  await act(() => onlineManager.setOnline(false));
  expect(await screen.findByText(/^Offline\. These figures are from/)).toBeTruthy();
  expect(screen.getByTestId("pot")).toHaveTextContent("$95,600.00");
});
