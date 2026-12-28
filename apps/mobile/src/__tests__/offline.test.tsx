// A start without a connection: the last visit's figures with their time, on Home only; the live answers replace them; a
// command pressed offline is refused, never kept for later.
import { QueryClient, QueryClientProvider, onlineManager, useMutation } from "@tanstack/react-query";
import { act, fireEvent, render, screen, waitFor } from "@testing-library/react-native";
import type { Snapshot } from "@kaibot/shared/snapshot";
import { NO_ANSWER, NOT_SENT } from "@kaibot/shared/writes";
import { useControls } from "../../../web/src/lib/useControls";
import { makeQueryClient } from "../queries";
import { RunProvider, useFrame } from "../run";
import { RUN, overview } from "../testkit/fixtures";
import { ThemeProvider } from "../theme";
import { T } from "../ui/Text";

const mockApi = { runs: jest.fn(async () => [RUN]), overview: jest.fn(async (_: number): Promise<unknown> => null), book: jest.fn(async () => null), health: jest.fn(async () => ({})), command: jest.fn(async (..._: unknown[]): Promise<unknown> => ({ id: 1 })) };
jest.mock("../webapi", () => ({ get api() { return mockApi; } }));

const at = Date.now() - 3_600_000;
const snap = { v: 1, uid: "u1", at, runs: [RUN], runId: RUN.id, overview: overview(), book: null, series: null } as unknown as Snapshot;
let qc: ReturnType<typeof makeQueryClient>;
const draw = async (ui: React.ReactNode) => { qc = makeQueryClient(); return render(<ThemeProvider scheme="dark"><QueryClientProvider client={qc}>{ui}</QueryClientProvider></ThemeProvider>); };
beforeEach(() => { jest.clearAllMocks(); mockApi.overview.mockImplementation(async () => overview()); });
afterEach(async () => { await act(() => { onlineManager.setOnline(true); }); qc.clear(); });

const Probe = () => { const f = useFrame(); return <T testID="probe">{!f ? "no run" : JSON.stringify({ stored: f.ctx.asOf?.at ?? null, readAt: f.readAt, has: !!f.ctx.overview, meters: !!f.ctx.meters, stops: f.ctx.stops !== undefined, red: f.facts.red.length })}</T>; };
const probe = () => JSON.parse(String(screen.getByTestId("probe").props.children)) as Record<string, unknown>;

test("stored figures carry their time and nothing live is worked out from them; the live answers take over by themselves", async () => {
  onlineManager.setOnline(false);
  await draw(<RunProvider snapshot={snap}><Probe /></RunProvider>);
  expect(probe()).toEqual({ stored: at, readAt: at, has: true, meters: false, stops: false, red: 0 });
  expect(mockApi.overview).not.toHaveBeenCalled();
  await act(() => { onlineManager.setOnline(true); });
  await waitFor(() => expect(probe().stored).toBeNull());
  expect(probe()).toMatchObject({ has: true, meters: true });
});
test("a dead spot: connected, nothing gets through. The figures stay while it is asked again, then the live ones come (R45-PHONE-2)", async () => {
  const lost = async () => { throw new TypeError("Network request failed"); };
  mockApi.runs.mockImplementation(lost); mockApi.overview.mockImplementation(lost);
  try {
    await draw(<RunProvider snapshot={snap}><Probe /></RunProvider>);
    await act(async () => { await new Promise((r) => setTimeout(r, 3_300)); });
    expect(mockApi.runs.mock.calls.length).toBeGreaterThan(2);
    expect(probe()).toMatchObject({ stored: at, has: true, red: 0 });
  } finally { mockApi.runs.mockImplementation(async () => [RUN]); mockApi.overview.mockImplementation(async () => overview()); }
  await waitFor(() => expect(probe().stored).toBeNull(), { timeout: 6_000 });
}, 15_000);
test("what gave up in the dead spot is asked again when the live figures come, not minutes later", async () => {
  const lost = async () => { throw new TypeError("Network request failed"); };
  mockApi.runs.mockImplementation(lost); mockApi.overview.mockImplementation(lost); mockApi.book.mockRejectedValueOnce(new Error("no reply")).mockRejectedValueOnce(new Error("no reply"));
  try {
    await draw(<RunProvider snapshot={snap}><Probe /></RunProvider>);
    await act(async () => { await new Promise((r) => setTimeout(r, 1_300)); });
    expect(qc.getQueryState(["book", RUN.id])?.status).toBe("error");
  } finally { mockApi.runs.mockImplementation(async () => [RUN]); mockApi.overview.mockImplementation(async () => overview()); }
  await waitFor(() => expect(qc.getQueryState(["book", RUN.id])?.status).toBe("success"), { timeout: 8_000 });
  expect(probe().stored).toBeNull();
}, 15_000);
test("without stored figures the pages wait", async () => {
  onlineManager.setOnline(false);
  await draw(<RunProvider><Probe /></RunProvider>);
  expect(screen.getByTestId("probe")).toHaveTextContent("no run");
});

function Controls() {
  const c = useControls(RUN, overview());
  return <><T accessibilityRole="button" onPress={c.onMain.tap}>pause</T><T accessibilityRole="button" onPress={c.sellEverything}>sell</T><T testID="error">{c.error ?? ""}</T></>;
}
test("Pause buying and Sell everything pressed offline: refused at once in one sentence, nothing sent, nothing sent later", async () => {
  onlineManager.setOnline(false);
  await draw(<Controls />);
  for (const b of ["pause", "sell"]) {
    await fireEvent.press(screen.getByRole("button", { name: b }));
    await waitFor(() => expect(screen.getByTestId("error")).toHaveTextContent(NOT_SENT));
  }
  await act(() => { onlineManager.setOnline(true); });
  await act(async () => { await new Promise((r) => setTimeout(r, 50)); });
  expect(mockApi.command).not.toHaveBeenCalled();
});
test("no answer: only that, never 'not sent' beside 'may have arrived'", async () => {
  mockApi.command.mockRejectedValue(new Error(NO_ANSWER));
  await draw(<Controls />);
  for (const b of ["pause", "sell"]) {
    await fireEvent.press(screen.getByRole("button", { name: b }));
    await waitFor(() => expect(screen.getByTestId("error")).toHaveTextContent(NO_ANSWER));
  }
});
test("why the setting is there: the library's own way holds the command and sends it when the connection is back", async () => {
  const send = jest.fn(async () => 1);
  const Held = () => { const m = useMutation({ mutationFn: send, networkMode: "online" }); return <T accessibilityRole="button" onPress={() => m.mutate()}>go</T>; };
  onlineManager.setOnline(false);
  qc = new QueryClient({ defaultOptions: { mutations: { gcTime: Infinity } } }); // the library as it comes
  await render(<QueryClientProvider client={qc}><ThemeProvider scheme="dark"><Held /></ThemeProvider></QueryClientProvider>);
  await fireEvent.press(screen.getByRole("button", { name: "go" }));
  expect(send).not.toHaveBeenCalled();
  await act(() => { onlineManager.setOnline(true); });
  await waitFor(() => expect(send).toHaveBeenCalledTimes(1));
});
