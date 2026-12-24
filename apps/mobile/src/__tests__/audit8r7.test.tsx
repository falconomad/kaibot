// Audit 8, round 7, on the phones (the web: apps/web/src/audit8r7.dom.test.tsx): failures say what they are.
import { fireEvent, render, screen } from "@testing-library/react-native";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { useEffect } from "react";
import { AuthProvider, useAuth } from "../auth";
import { ResultsScreen } from "../results/ResultsScreen";
import { PeopleCard } from "../settings/People";
import { TwoFactorCard } from "../settings/TwoFactor";
import { fakeClient } from "../testkit/client";
import { overview, seriesRaw } from "../testkit/fixtures";
import { ThemeProvider } from "../theme";
import { draw, makeFrame } from "../testkit/render";
import { api, optionalRpc } from "../webapi";

jest.mock("../webapi", () => ({ stopRealtime: jest.fn(), optionalRpc: jest.fn(async () => null), api: { equitySeries: jest.fn(), book: jest.fn(async () => null), bookAt: jest.fn(async () => null), bookClosed: jest.fn(async () => []), tape: jest.fn(async () => []), inviteList: jest.fn() } }));
const SLOW = Object.assign(new Error("canceling statement due to statement timeout"), { code: "57014" });
const series = seriesRaw.map((s) => ({ session: s.session, closeEquity: s.close_equity, marked: s.marked, gross: s.gross }));

test.each([["failed", "Orders not loaded.", /orders not loaded$/], ["on their way", null, /* a grey bar, not a word that changes (owner, 24 Dec 2026) */ /orders loading$/]])("Results: orders %s are never \"no orders\"", async (n, words, spoken) => {
  (api.equitySeries as jest.Mock).mockResolvedValue(series);
  (optionalRpc as jest.Mock).mockImplementation(() => (n === "failed" ? Promise.reject(SLOW) : new Promise(() => {})));
  await draw(<ResultsScreen />, { frame: makeFrame(overview()) });
  const row = await screen.findByRole("button", { name: /^8–10 Dec/ });
  if (words) expect(screen.getAllByText(words).length).toBeGreaterThan(0);
  else expect(screen.queryByText(/loading…/i)).toBeNull();
  expect(row.props.accessibilityLabel).toMatch(spoken);
  await fireEvent.press(row);
  expect(await screen.findByText("Day by day")).toBeTruthy();
  expect(screen.queryByText(/no orders/i)).toBeNull();
});

const SERVER = "The server had a problem. Try again in a moment.", OFTEN = "The server was asked too often. Wait a while, then try again.";
test.each([
  ["504", { name: "AuthRetryableFetchError", message: "{}", status: 504 }, SERVER],
  ["429", { code: "over_email_send_rate_limit", message: "email rate limit exceeded", status: 429 }, OFTEN],
  ["500", { code: "unexpected_failure", message: "Error sending magic link email", status: 500 }, SERVER],
])("the way in after a %s: plain words, and the code is not blamed", async (_n, error, words) => {
  localStorage.clear();
  const o = fakeClient({ rpc: { kb_invite_check: { ok: true } } }), said: (string | null)[] = [];
  o.auth.signInWithOtp.mockResolvedValue({ error }); o.auth.verifyOtp.mockResolvedValue({ error });
  let done: () => void; const all = new Promise<void>((ok) => { done = ok; });
  const Ask = () => {
    const { sendCode, register, verifyCode } = useAuth();
    useEffect(() => { void (async () => { said.push(await sendCode("a@example.com"), await register("ABCD", "Sam", "a@example.com"), await verifyCode("a@example.com", "123456")); done(); })(); }, []); // eslint-disable-line react-hooks/exhaustive-deps
    return null;
  };
  await render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false, gcTime: Infinity } } })}><AuthProvider client={o.client}><Ask /></AuthProvider></QueryClientProvider>);
  await all;
  expect(said).toEqual([words, words, words]);
});

test("Settings: a stopped statement in plain words", async () => {
  (api.inviteList as jest.Mock).mockRejectedValue(SLOW);
  await draw(<PeopleCard />);
  expect(await screen.findByText("Couldn't load your invites: the database took too long to answer. Try again in a moment.")).toBeTruthy();
});
test("Settings: the authenticator apps after an expired sign-in, in plain words", async () => {
  const o = fakeClient({ rpc: {} }), qc = new QueryClient({ defaultOptions: { queries: { retry: false, gcTime: Infinity } } });
  o.auth.mfa.listFactors.mockResolvedValue({ data: null, error: Object.assign(new Error("JWT expired"), { code: "bad_jwt" }) } as never);
  await render(<ThemeProvider scheme="dark"><QueryClientProvider client={qc}><AuthProvider client={o.client}><TwoFactorCard /></AuthProvider></QueryClientProvider></ThemeProvider>);
  await fireEvent.press(await screen.findByRole("button", { name: /Two-factor sign-in/ }));
  expect(await screen.findByText("Couldn't load your authenticator apps: this sign-in is no longer valid. Sign out and in again.")).toBeTruthy();
});
