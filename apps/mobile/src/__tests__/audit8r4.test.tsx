// Audit 8, round 4, on the phones (web audit8r4.dom.test.tsx): the same words from the same code, and the sign-in link that
// was opened without a connection.
import { QueryClient, QueryClientProvider, useQueryClient } from "@tanstack/react-query";
import { act, fireEvent, render, screen, waitFor } from "@testing-library/react-native";
import { AuthApiError, AuthRetryableFetchError, AuthUnknownError } from "@supabase/auth-js";
import { BAD_LINK } from "@kaibot/shared/signinwords";
import { AuthProvider, LINK_SPENT, LINK_UNANSWERED, NO_NET, NO_REPLY } from "../auth";
import { HomeScreen } from "../home/HomeScreen";
import { ResultsScreen } from "../results/ResultsScreen";
import { RunProvider, useFrame } from "../run";
import { OpenLink } from "../signin/OpenLink";
import { SafetyScreen } from "../safety/SafetyScreen";
import { createNativeClient } from "../supabase";
import { fakeClient } from "../testkit/client";
import { RUN, overview } from "../testkit/fixtures";
import { draw, makeFrame } from "../testkit/render";
import { ThemeProvider } from "../theme";
import { StatusStrip } from "../ui/AppHeader";
import { api } from "../webapi";

const { __route, router } = jest.requireMock("expo-router");
router.dismissTo = jest.fn();
jest.mock("../webapi", () => { const never = jest.fn(() => new Promise(() => {})); return { stopRealtime: jest.fn(), api: new Proxy({ health: jest.fn(), overview: jest.fn(), runs: jest.fn() } as Record<string, unknown>, { get: (t, k: string) => t[k] ?? never }), optionalRpc: jest.fn(async () => null) }; });

const DETAIL = { state: "managing", lease: "held", trading_state: "active", entry_block: null, account_clean: true, reconcile: { ok: true },
  multi_day: { book: "open", rules: { trend_momentum: { standing: { state: "sent", decided: "2026-12-22", fill_session: "2026-12-23" } } } } };
const beat = () => [{ process: "engine", ts: new Date(Date.now() - 5_000).toISOString(), detail: DETAIL }] as never;
const SALE = [{ kind: "flatten_and_stop", ts: "2026-12-28T15:59:30Z", payload: {} }] as never;
beforeEach(() => { jest.useFakeTimers({ now: new Date("2026-12-28T16:00:00Z"), doNotFake: ["setTimeout", "setInterval", "clearTimeout", "clearInterval", "setImmediate", "clearImmediate", "queueMicrotask", "nextTick", "performance", "requestAnimationFrame", "cancelAnimationFrame"] }); });
afterEach(() => { jest.useRealTimers(); __route.params = {}; });

test("Home: no change of the day while the book is not read", async () => {
  const o = overview({ heartbeat: beat(), daily: [], ledger: { ts: "2026-12-28T15:59:30Z", cash: 1, positions: {}, equity_venue: 111_617.35, equity_shadow: 111_617.35 } as never });
  await draw(<HomeScreen />, { frame: makeFrame(o) });
  expect(await screen.findByText(/16,617\.35 all time/)).toBeTruthy();
  expect(screen.queryByText(/ today$/)).toBeNull();
});
test("the strip: the next decision, and none while everything is being sold or after the run", async () => {
  const strip = async (f = makeFrame(overview({ heartbeat: beat() }))) => { const v = await draw(<StatusStrip f={f} />), l = screen.getByRole("link").props.accessibilityLabel as string; await v.unmount(); return l; };
  expect(await strip()).toContain("next decision Tue");
  expect(await strip(makeFrame(overview({ heartbeat: beat(), pending_commands: SALE })))).not.toContain("next decision");
  expect(await strip(makeFrame(overview({ heartbeat: beat() }), { ...RUN, status: "ended" }))).not.toContain("next decision");
});
test("Results: the overview could not be read: Home's error card, and it asks again", async () => {
  const retry = jest.fn(), f = makeFrame(undefined);
  await draw(<ResultsScreen />, { frame: { ...f, ctx: { ...f.ctx, overview: undefined, overviewError: new Error("boom"), retryOverview: retry } }, seeds: [{ key: ["equity_series", RUN.id], data: [] }] });
  await fireEvent.press(await screen.findByRole("button", { name: "Try again" }));
  expect(retry).toHaveBeenCalledTimes(1);
  expect(screen.queryByLabelText("Loading results")).toBeNull();
});
test("the header without an overview: what the health answer tells, as on Safety", async () => {
  (api.runs as jest.Mock).mockResolvedValue([RUN]); (api.overview as jest.Mock).mockRejectedValue(new Error("boom"));
  (api.health as jest.Mock).mockResolvedValue({ now: new Date().toISOString(), heartbeat: beat(), halts: [], events: [], deadman: { armed: true, jobs: [], runs: [] }, pending_commands: [] });
  const Strip = () => { const f = useFrame(); return f ? <StatusStrip f={f} /> : null; };
  await draw(<RunProvider><Strip /></RunProvider>);
  await waitFor(() => expect(screen.getByRole("link").props.accessibilityLabel).toMatch(/^Trading: Running/));
});

test.each([["a sale", { pending_commands: SALE }], ["a halt", { halts: [{ kind: "daily_stop", reason: "x", ts: "2026-12-28T15:00:00Z", session: "2026-12-28", run_id: RUN.id }] }]])("the overview fails after a good read: %s that only the health answer lists is on the strip and on Safety", async (_n, more) => {
  const health = (o: object = {}) => ({ now: new Date().toISOString(), heartbeat: beat(), halts: [], events: [], deadman: { armed: true, jobs: [], runs: [] }, pending_commands: [], ...o });
  (api.runs as jest.Mock).mockResolvedValue([RUN]); (api.overview as jest.Mock).mockResolvedValue(overview({ heartbeat: beat() })); (api.health as jest.Mock).mockResolvedValue(health());
  let ask: () => Promise<unknown> = async () => {};
  const Page = () => { const f = useFrame(), qc = useQueryClient(); ask = () => Promise.all([["overview"], ["health"]].map((queryKey) => qc.refetchQueries({ queryKey }))); return f ? <><StatusStrip f={f} /><SafetyScreen /></> : null; };
  await draw(<RunProvider><Page /></RunProvider>);
  expect(await screen.findByText("All good. New buys allowed.")).toBeTruthy();
  (api.overview as jest.Mock).mockRejectedValue(new Error("boom")); (api.health as jest.Mock).mockResolvedValue(health(more));
  await act(async () => { await ask(); });
  await waitFor(() => expect(screen.queryByText("All good. New buys allowed.")).toBeNull());
  expect(screen.getAllByRole("link").map((l) => String(l.props.accessibilityLabel)).find((l) => l.startsWith("Trading:"))).toMatch(/Selling only(?!.*next decision)/);
});

describe("a sign-in link opened without a connection", () => {
  const show = (o: ReturnType<typeof fakeClient>) => render(<ThemeProvider scheme="dark"><QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false, gcTime: Infinity } } })}><AuthProvider client={o.client}><OpenLink /></AuthProvider></QueryClientProvider></ThemeProvider>);
  const owner = { rpc: { kb_claim_owner: true } }, wait = () => new Promise((r) => setTimeout(r, 150));
  test.each([["offline", "Network request failed", NO_NET], ["no answer", "Network request failed: no answer within 15 seconds", NO_REPLY]])("%s: the same link tapped again is sent again", async (_n, message, words) => {
    __route.params = { token_hash: `pkce_again_${message.length}` };
    const a = fakeClient(owner);
    a.auth.verifyOtp.mockResolvedValue({ error: { message } });
    const v = await show(a);
    expect(await screen.findByText(words)).toBeTruthy();
    await wait();
    expect(a.auth.verifyOtp).toHaveBeenCalledTimes(1); // no loop by itself
    await v.unmount();
    const b = fakeClient(owner);
    await show(b);
    await waitFor(() => expect(b.auth.verifyOtp).toHaveBeenCalledTimes(1));
  });
  test("Try again on the page itself", async () => {
    __route.params = { token_hash: "pkce_samepage1" };
    const a = fakeClient(owner);
    a.auth.verifyOtp.mockResolvedValueOnce({ error: { message: "Network request failed" } });
    await show(a);
    await fireEvent.press(await screen.findByRole("button", { name: "Try again" }));
    await waitFor(() => expect(a.auth.verifyOtp).toHaveBeenCalledTimes(2));
  });
  test("a used or refused link is never sent a second time", async () => {
    __route.params = { token_hash: "pkce_used00001" };
    const a = fakeClient(owner);
    a.auth.verifyOtp.mockResolvedValue({ error: { message: "Email link is invalid or has expired" } });
    const v = await show(a);
    expect(await screen.findByText(BAD_LINK)).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Try again" })).toBeNull();
    await v.unmount();
    await show(a);
    expect(await screen.findByText(BAD_LINK)).toBeTruthy();
    await wait();
    expect(a.auth.verifyOtp).toHaveBeenCalledTimes(1);
  });
  test.each([["503", new AuthRetryableFetchError("Service Unavailable", 503)], ["500", new AuthRetryableFetchError("Database error", 500)], ["another 5xx", new AuthApiError("odd", 507, undefined)], ["429", new AuthApiError("Request rate limit reached", 429, "over_request_rate_limit")], ["a page instead of an answer", new AuthUnknownError("Unexpected token <", null)]])("%s: the server failed, not the link: Try again sends it again", async (n, error) => {
    __route.params = { token_hash: `pkce_server_${n.replace(/\W/g, "")}` };
    const a = fakeClient(owner);
    a.auth.verifyOtp.mockResolvedValueOnce({ error });
    await show(a);
    expect(await screen.findByText(LINK_UNANSWERED)).toBeTruthy();
    await wait();
    expect(a.auth.verifyOtp).toHaveBeenCalledTimes(1);
    await fireEvent.press(screen.getByRole("button", { name: "Try again" }));
    await waitFor(() => expect(a.auth.verifyOtp).toHaveBeenCalledTimes(2));
  });
  // with the real library: it deletes its verifier after any failure, so a second try would send nothing and blame the link
  // (a request that gets no answer goes out four times before the library hears of it: patient.ts, steady)
  test.each([["no connection", async () => { throw new TypeError("Network request failed"); }, 4], ["the server failed", async () => new Response("{}", { status: 503 }), 1]])("a `code` link, %s: only a new e-mail is offered, in true words, and the link is not tried again", async (n, answer, times) => {
    __route.params = { code: `code-lost-${n.length}` };
    const kept = new Map([["sb-x-auth-token-code-verifier", JSON.stringify("v".repeat(56))]]), was = global.fetch, net = jest.fn(answer);
    global.fetch = net as never;
    try {
      const client = createNativeClient("https://x.supabase.co", "k", { getItem: async (k) => kept.get(k) ?? null, setItem: async (k, v) => { kept.set(k, v); }, removeItem: async (k) => { kept.delete(k); } });
      const o = { ...fakeClient(owner), client }, v = await show(o);
      expect(await screen.findByText(LINK_SPENT)).toBeTruthy();
      expect(net).toHaveBeenCalledTimes(times);
      expect([...kept.keys()]).toEqual([]);
      expect(screen.queryByRole("button", { name: "Try again" })).toBeNull();
      expect(screen.getByRole("button", { name: "Go to sign-in" })).toBeTruthy();
      await v.unmount();
      await show(o);
      expect(await screen.findByText(LINK_SPENT)).toBeTruthy();
      expect(net).toHaveBeenCalledTimes(times);
      client.auth.stopAutoRefresh();
    } finally { global.fetch = was; }
  });
});
