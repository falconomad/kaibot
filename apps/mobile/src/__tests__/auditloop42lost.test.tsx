// R42: a removal whose answer was lost, and the second press.
import { act, fireEvent, render, screen } from "@testing-library/react-native";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { AuthProvider } from "../auth";
import { PeopleCard } from "../settings/People";
import { TwoFactorCard } from "../settings/TwoFactor";
import { fakeClient, sessionOf } from "../testkit/client";
import { ThemeProvider } from "../theme";
import { draw } from "../testkit/render";
import { api } from "../webapi";
jest.mock("../webapi", () => ({ stopRealtime: jest.fn(), optionalRpc: jest.fn(async () => null), api: { inviteList: jest.fn(), inviteRevoke: jest.fn() } }));
const wait = (ms: number) => act(async () => { await new Promise((r) => setTimeout(r, ms)); });
type N = string | null | N[] | { children: N }; const words = (n: N): string => (n == null ? "" : typeof n === "string" ? n : Array.isArray(n) ? n.map(words).join(" | ") : words(n.children));
test("two-factor", async () => {
  const o = fakeClient({ session: sessionOf({ aal: "aal2", factor: true }), rpc: {} }), qc = new QueryClient({ defaultOptions: { queries: { retry: false, gcTime: Infinity } } });
  const mfa = o.auth.mfa as unknown as Record<string, jest.Mock>;
  let on = [{ id: "f1", friendly_name: "Authenticator app 1", factor_type: "totp", status: "verified", created_at: "2026-12-01T10:00:00Z" }], n = 0;
  mfa.listFactors = jest.fn(async () => ({ data: { all: on }, error: null }));
  mfa.unenroll = jest.fn(async () => { if (n++ === 0) { on = []; return { error: Object.assign(new Error("Network request failed"), { name: "AuthRetryableFetchError", status: 0 }) }; } return { error: on.length ? null : Object.assign(new Error("Factor not found"), { code: "mfa_factor_not_found", status: 404 }) }; });
  await render(<ThemeProvider scheme="dark"><QueryClientProvider client={qc}><AuthProvider client={o.client}><TwoFactorCard /></AuthProvider></QueryClientProvider></ThemeProvider>);
  await wait(50); await fireEvent.press(screen.getByRole("button", { name: /Two-factor/ })); await wait(50);
  for (let k = 0; k < 2; k++) {
    if (!screen.queryByRole("button", { name: /^Remove Auth/ })) break;
    await fireEvent.press(screen.getByRole("button", { name: /^Remove Auth/ })); await fireEvent.press(screen.getByRole("button", { name: /^Yes, remove/ })); await wait(80);
  }
  expect(screen.queryAllByText(/Authenticator app 1/)).toHaveLength(0);
});
test("invite", async () => {
  let status = "open", n = 0; const err = (m: string, code?: string) => Object.assign(new Error(m), code ? { code } : {});
  (api.inviteList as jest.Mock).mockImplementation(async () => ({ cap: 5, taken: 1, invites: [{ id: 4, email: "sam@example.com", status, expires_at: "2026-12-31T10:00:00Z", created_at: "2026-12-24T10:00:00Z", can_revoke: status === "open" }] }));
  (api.inviteRevoke as jest.Mock).mockImplementation(async () => { if (n++ === 0) { status = "revoked"; throw err("Network request failed"); } throw err("no open invite of yours with that id", "22023"); });
  await draw(<PeopleCard />); await wait(50);
  for (let k = 0; k < 2; k++) {
    if (!screen.queryByRole("button", { name: /^Revoke invite/ })) break;
    await fireEvent.press(screen.getByRole("button", { name: /^Revoke invite/ })); await fireEvent.press(screen.getByRole("button", { name: /^Yes, revoke/ })); await wait(80);
  }
  expect(words(screen.toJSON() as N)).toContain("Revoked");
});
