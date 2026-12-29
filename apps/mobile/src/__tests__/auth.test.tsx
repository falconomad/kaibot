// The way in, state by state: the e-mail code, the second factor, an invite, whose dashboard it is, a start without a
// connection, and what sign-out leaves on the phone. Every sentence is the web's (lib/signinwords.ts).
import { QueryClient, QueryClientProvider, onlineManager } from "@tanstack/react-query";
import { act, fireEvent, render, screen, waitFor } from "@testing-library/react-native";
import { AuthApiError, AuthRetryableFetchError } from "@supabase/auth-js";
import { NO_ACCOUNT } from "@kaibot/shared/attempts";
import { WRONG_CODE } from "@kaibot/shared/errorwords";
import { ABOUT, BAD_EMAIL_CODE, EMAIL_NEEDED, NO_FACTOR, NOT_OPEN, NOT_USABLE, REFUSED } from "@kaibot/shared/signinwords";
import { SNAP_KEY } from "@kaibot/shared/snapshot";
import { AuthProvider, NO_NET, useAuth } from "../auth";
import { CHUNK, secureStorage } from "../secureStorage";
import { Register } from "../signin/Register";
import { SignIn } from "../signin/SignIn";
import { codeDone, codeSent, codeWaits } from "../signin/step";
import { createNativeClient, type NativeClient } from "../supabase";
import { fakeClient, sessionOf } from "../testkit/client";
import { RUN, overview } from "../testkit/fixtures";
import { ThemeProvider } from "../theme";
import { T } from "../ui/Text";

jest.mock("expo-router/react-navigation", () => ({ useIsFocused: () => true }));

let qc: QueryClient;
const Inside = () => { const { state, snapshot } = useAuth(); return state.kind === "loading" ? <T>one moment</T> : state.kind === "signedIn" ? <T>{`inside${snapshot ? " on stored figures" : ""}`}</T> : <SignIn />; };
const show = async (client: NativeClient | null, ui = <Inside />) => {
  qc = new QueryClient({ defaultOptions: { queries: { retry: false, retryDelay: 1, gcTime: Infinity } } });
  return render(<ThemeProvider scheme="dark"><QueryClientProvider client={qc}><AuthProvider client={client}>{ui}</AuthProvider></QueryClientProvider></ThemeProvider>);
};
const press = (name: string) => fireEvent.press(screen.getByRole("button", { name }));
const type = (label: string, v: string) => fireEvent.changeText(screen.getByLabelText(label), v);
const alert = () => screen.getByRole("alert");
// the blue glow: at signing in and registering only (owner, 23 Dec 2026)
const lit = () => screen.queryByTestId("glow", { includeHiddenElements: true }) !== null;
const mem = new Map<string, string>();
const quiet = ["log", "info", "warn", "error"] as const;
let logged: unknown[][];

beforeEach(() => {
  mem.clear();
  Object.defineProperty(globalThis, "localStorage", { configurable: true, value: { getItem: (k: string) => mem.get(k) ?? null, setItem: (k: string, v: string) => { mem.set(k, v); }, removeItem: (k: string) => { mem.delete(k); },
    key: (i: number) => [...mem.keys()][i] ?? null, get length() { return mem.size; }, clear: () => mem.clear() } });
  logged = [];
  for (const k of quiet) jest.spyOn(console, k).mockImplementation((...a: unknown[]) => { logged.push(a); });
});
afterEach(async () => {
  await codeDone();
  await act(() => { onlineManager.setOnline(true); });
  qc?.clear();
  // no address, code or invite is ever written to the phone's log
  expect(JSON.stringify(logged)).not.toMatch(/owner@example|123456|ABCD-1234/);
  jest.restoreAllMocks();
});

describe("the e-mail and its code", () => {
  const start = async (o = fakeClient({ rpc: { kb_claim_owner: true } })) => { await show(o.client); await screen.findByText(ABOUT); expect(lit()).toBe(true); return o; };

  test("the phone ended the app while she read the e-mail: the code is asked for at once, for the same address", async () => {
    await codeSent("owner@example.com");
    const o = fakeClient({ rpc: { kb_claim_owner: true } });
    await show(o.client);
    expect(await screen.findByText(/^We sent a sign-in code to owner@example\.com\./)).toBeTruthy();
    expect(o.auth.signInWithOtp).not.toHaveBeenCalled();
    await press("Use a different email");
    expect(await codeWaits()).toBeNull();
  });
  test("the session ends before the server has answered: the card is not left busy", async () => {
    const o = fakeClient({ rpc: { kb_claim_owner: true } }), answer = o.client.rpc;
    let say = () => {};
    const asked = new Promise<void>((r) => { say = r; });
    (o.client as { rpc: unknown }).rpc = async (...a: Parameters<typeof answer>) => { await asked; return answer(...a); };
    await start(o);
    await type("Email", "owner@example.com");
    await press("Email me a code");
    await type("Code from the email", "123456");
    await press("Sign in");
    await waitFor(() => expect(o.auth.verifyOtp).toHaveBeenCalled());
    expect(screen.queryByText("one moment")).toBeNull();
    expect(screen.getByRole("button", { name: "Checking…" })).toBeTruthy();
    expect(lit()).toBe(true);
    await act(async () => { o.emit("SIGNED_OUT", null); });
    expect(screen.queryByRole("button", { name: "Checking…" })).toBeNull();
    say();
  });
  test("the way in is one movement: the card stays, busy, until the server has said whose dashboard it is", async () => {
    const o = fakeClient({ rpc: { kb_claim_owner: true } }), answer = o.client.rpc;
    let say = () => {};
    const asked = new Promise<void>((r) => { say = r; });
    (o.client as { rpc: unknown }).rpc = async (...a: Parameters<typeof answer>) => { await asked; return answer(...a); };
    await start(o);
    await type("Email", "owner@example.com");
    await press("Email me a code");
    await type("Code from the email", "123456");
    await press("Sign in");
    await waitFor(() => expect(o.auth.verifyOtp).toHaveBeenCalled());
    expect(screen.queryByText("one moment")).toBeNull();
    expect(screen.getByRole("button", { name: "Checking…" })).toBeTruthy();
    expect(lit()).toBe(true);
    await act(async () => { say(); });
    expect(await screen.findByText("inside")).toBeTruthy();
  });
  test("the code is asked for an account that exists, checked as an e-mail code, and opens the app", async () => {
    const o = await start();
    await type("Email", " owner@example.com ");
    await press("Email me a code");
    expect(o.auth.signInWithOtp).toHaveBeenCalledWith({ email: "owner@example.com", options: { shouldCreateUser: false } });
    expect(screen.getByText(/^We sent a sign-in code to owner@example\.com\./)).toBeTruthy();
    expect(screen.getByRole("button", { name: "Sign in" })).toBeDisabled();
    await type("Code from the email", " 123 456 ");
    await press("Sign in");
    expect(o.auth.verifyOtp).toHaveBeenCalledWith({ email: "owner@example.com", token: "123456", type: "email" });
    expect(await screen.findByText("inside")).toBeTruthy();
  });

  test("no address, no account, a wrong code and a different e-mail each in the web's words", async () => {
    const o = await start();
    await press("Email me a code");
    expect(alert()).toHaveTextContent(EMAIL_NEEDED);
    expect(o.auth.signInWithOtp).not.toHaveBeenCalled();
    o.auth.signInWithOtp.mockResolvedValueOnce({ error: { code: "otp_disabled", message: "Signups not allowed for otp" } });
    await type("Email", "owner@example.com");
    await press("Email me a code");
    expect(alert()).toHaveTextContent(NO_ACCOUNT);
    await press("Email me a code");
    o.auth.verifyOtp.mockResolvedValueOnce({ error: { code: "otp_expired", message: "Token has expired or is invalid" } });
    await type("Code from the email", "123456");
    await press("Sign in");
    expect(alert()).toHaveTextContent(BAD_EMAIL_CODE);
    await press("Use a different email");
    expect(screen.getByLabelText("Email")).toHaveDisplayValue("owner@example.com");
  });

  test("five tries in 15 minutes, then a wait; no connection is said as such", async () => {
    const o = await start();
    await type("Email", "owner@example.com");
    o.auth.signInWithOtp.mockResolvedValue({ error: { message: "Network request failed" } });
    for (let i = 0; i < 5; i++) await press("Email me a code");
    expect(alert()).toHaveTextContent(NO_NET);
    await press("Email me a code");
    expect(alert()).toHaveTextContent(/^Too many tries from this phone\. Try again in 15 minutes\./);
    expect(o.auth.signInWithOtp).toHaveBeenCalledTimes(5);
  });
});

describe("the second factor", () => {
  test("R27-APP-1: with two apps on the account, the code of either one gets in", async () => {
    const o = fakeClient({ session: sessionOf({ factor: true }), rpc: { kb_claim_owner: true } }), asked: string[] = [];
    const two = [{ id: "f-old", factor_type: "totp", status: "verified" }, { id: "f-new", factor_type: "totp", status: "verified" }];
    o.auth.mfa.listFactors.mockResolvedValue({ data: { all: two, totp: two }, error: null } as never);
    const right = o.auth.mfa.challengeAndVerify.getMockImplementation() as unknown as (a: unknown) => Promise<unknown>;
    o.auth.mfa.challengeAndVerify.mockImplementation((async (a: { factorId: string }) => { asked.push(a.factorId); return a.factorId === "f-new" ? right(a) : { error: { code: "mfa_verification_failed", message: "Invalid TOTP code entered" } }; }) as never);
    await show(o.client);
    await screen.findByText(/^Two-factor sign-in is on/);
    await type("6-digit code", "123456"); await press("Continue");
    expect(asked).toEqual(["f-old", "f-new"]);
    expect(screen.queryByText("inside")).toBeTruthy();
  });
  test("R28-APP-2: the last app was removed elsewhere: the session is renewed and the app opens, no code asked", async () => {
    const o = fakeClient({ session: sessionOf({ factor: true }), rpc: { kb_claim_owner: true } });
    o.auth.mfa.listFactors.mockResolvedValue({ data: { all: [], totp: [] }, error: null } as never);
    o.auth.refreshSession.mockImplementation(async () => { const s = sessionOf(); o.emit("TOKEN_REFRESHED", s); return { data: { session: s }, error: null }; });
    await show(o.client);
    expect(await screen.findByText("inside")).toBeTruthy();
    expect(o.auth.refreshSession).toHaveBeenCalledTimes(1);
    expect(o.auth.mfa.challengeAndVerify).not.toHaveBeenCalled();
  });
  test("R28-APP-2: that renewal fails: the form stays and is not renewed again by itself; the next code tries once more", async () => {
    const o = fakeClient({ session: sessionOf({ factor: true }), rpc: { kb_claim_owner: true } });
    o.auth.mfa.listFactors.mockResolvedValue({ data: { all: [], totp: [] }, error: null } as never);
    o.auth.refreshSession.mockResolvedValue({ data: { session: null }, error: new AuthRetryableFetchError("Network request failed", 0) });
    await show(o.client);
    await screen.findByText(/^Two-factor sign-in is on/);
    expect(o.auth.refreshSession).toHaveBeenCalledTimes(1);
    expect(o.calls).toEqual([]);
    await type("6-digit code", "123456"); await press("Continue");
    expect(o.auth.refreshSession).toHaveBeenCalledTimes(2);
    expect(alert()).toHaveTextContent(/offline|connection|reach/i);
    o.auth.refreshSession.mockImplementation(async () => ({ data: { session: sessionOf({ factor: true }) }, error: null }));
    await type("6-digit code", "123456"); await press("Continue");
    expect(alert()).toHaveTextContent(NO_FACTOR);
    o.auth.refreshSession.mockImplementation(async () => ({ data: { session: sessionOf() }, error: null }));
    await type("6-digit code", "123456"); await press("Continue");
    expect(await screen.findByText("inside")).toBeTruthy();
  });
  test("asked for before anything of the dashboard; a wrong code is said, a right one opens the app", async () => {
    const o = fakeClient({ session: sessionOf({ factor: true }), rpc: { kb_claim_owner: true } });
    await show(o.client);
    expect(await screen.findByText(/^Two-factor sign-in is on for someone@example\.com\./)).toBeTruthy();
    expect(lit()).toBe(true);
    expect(o.calls).toEqual([]);
    o.auth.mfa.challengeAndVerify.mockResolvedValueOnce({ error: { code: "mfa_verification_failed", message: "Invalid TOTP code entered" } });
    await type("6-digit code", "123 456");
    await press("Continue");
    expect(alert()).toHaveTextContent(WRONG_CODE);
    expect(screen.getByLabelText("6-digit code")).toHaveDisplayValue("");
    await type("6-digit code", "123456");
    await press("Continue");
    expect(o.auth.mfa.challengeAndVerify).toHaveBeenLastCalledWith({ factorId: "f1", code: "123456" });
    expect(await screen.findByText("inside")).toBeTruthy();
  });
  test("R4-APP-1: turned on with another device: the session is renewed once and the code asked for, never \"Not your dashboard\"", async () => {
    let now: "aal1" | "aal2" = "aal1";
    const no = { owner: false, member: false, helper: false, name: null, can_invite: false };
    const o = fakeClient({ session: sessionOf(), rpc: { kb_claim_owner: () => now === "aal2", kb_me: no, kb_profile_repair: false } });
    o.auth.refreshSession.mockImplementation(async () => { const s = sessionOf({ factor: true }); o.emit("TOKEN_REFRESHED", s); return { data: { session: s }, error: null }; });
    await show(o.client);
    expect(await screen.findByText(/^Two-factor sign-in is on for someone@example\.com\./)).toBeTruthy();
    expect(screen.queryByText("Not your dashboard")).toBeNull();
    expect(o.auth.refreshSession).toHaveBeenCalledTimes(1);
    await type("6-digit code", "123456");
    now = "aal2";
    await press("Continue");
    expect(await screen.findByText("inside")).toBeTruthy();
    expect(o.auth.refreshSession).toHaveBeenCalledTimes(1);
    expect(o.calls.filter((c) => c.fn === "kb_claim_owner")).toHaveLength(2);
  });
  test.each([[true, "Two-factor sign-in was turned on. Sign in again."], [false, "Your sign-in has ended. Sign in again."]])("R4-APP-1: the server ended this session (this phone had the dashboard: %s): the form, with why, then the code", async (had, words) => {
    if (had) mem.set(SNAP_KEY, JSON.stringify({ v: 1, uid: "u1", at: Date.now(), runs: [RUN], runId: RUN.id, overview: overview(), book: null, series: null }));
    const no = { owner: false, member: false, helper: false, name: null, can_invite: false };
    const o = fakeClient({ session: sessionOf(), rpc: { kb_claim_owner: false, kb_me: no, kb_profile_repair: false } });
    // the real answer: Supabase ends every other session when a factor is verified
    o.auth.refreshSession.mockResolvedValue({ data: { session: null }, error: new AuthApiError("Invalid Refresh Token: Refresh Token Not Found", 400, "refresh_token_not_found") });
    await show(o.client);
    expect(await screen.findByText(words, {}, { timeout: 8000 })).toBeTruthy();
    expect(screen.getByText(ABOUT)).toBeTruthy();
    expect(o.auth.signOut).toHaveBeenCalledWith({ scope: "local" });
    expect(screen.queryByText(/Not your dashboard|Couldn't check/)).toBeNull();
    await type("Email", "owner@example.com");
    await press("Email me a code");
    o.auth.verifyOtp.mockImplementationOnce(async () => { o.emit("SIGNED_IN", sessionOf({ factor: true })); return { error: null }; });
    await type("Code from the email", "123456");
    await press("Sign in");
    expect(await screen.findByText(/^Two-factor sign-in is on for someone@example\.com\./)).toBeTruthy();
    await press("Sign out");
    expect(await screen.findByText(ABOUT)).toBeTruthy();
    expect(screen.queryByText(words)).toBeNull();
  });
  test("R4-APP-1: the renewal does not get through: the check failed, it is not a no", async () => {
    const o = fakeClient({ session: sessionOf(), rpc: { kb_claim_owner: false } });
    o.auth.refreshSession.mockResolvedValue({ data: { session: null }, error: new AuthRetryableFetchError("Network request failed", 0) });
    await show(o.client);
    expect(await screen.findByText("You seem to be offline.", {}, { timeout: 8000 })).toBeTruthy();
    expect(screen.queryByText("Not your dashboard")).toBeNull();
  });
});

describe("register with an invite", () => {
  const fill = async (o: ReturnType<typeof fakeClient>) => {
    await show(o.client, <Register />);
    expect(lit()).toBe(true);
    expect(screen.getByRole("button", { name: "Register" })).toBeDisabled();
    await type("Invite code", "ABCD-1234 "); await type("Your name", " Sam "); await type("Email", "owner@example.com");
    await press("Register");
  };
  test("the invite is checked, then the code of the e-mail makes the account", async () => {
    const o = fakeClient({ rpc: { kb_invite_check: { ok: true }, kb_claim_owner: false } });
    await fill(o);
    expect(o.calls).toEqual([{ fn: "kb_invite_check", args: { p_code: "ABCD-1234 ", p_email: "owner@example.com" } }]);
    expect(o.auth.signInWithOtp).toHaveBeenCalledWith({ email: "owner@example.com", options: { shouldCreateUser: true, data: { name: "Sam", invite_code: "ABCD-1234" } } });
    await type("Code from the email", "123456");
    await press("Finish registering");
    expect(o.auth.verifyOtp).toHaveBeenCalledWith({ email: "owner@example.com", token: "123456", type: "email" });
  });
  test.each([["a used or mistyped code", { ok: false }, NOT_USABLE], ["invites not in the database yet", undefined, NOT_OPEN]])("%s: no account is asked for", async (_n, answer, text) => {
    const o = fakeClient({ rpc: answer ? { kb_invite_check: answer } : {} });
    await fill(o);
    expect(alert()).toHaveTextContent(text as string);
    expect(o.auth.signInWithOtp).not.toHaveBeenCalled();
  });
  test("the database refuses the account", async () => {
    const o = fakeClient({ rpc: { kb_invite_check: { ok: true } } });
    o.auth.signInWithOtp.mockResolvedValueOnce({ error: { code: "unexpected_failure", message: "Database error saving new user" } });
    await fill(o);
    expect(alert()).toHaveTextContent(REFUSED);
  });
});

describe("whose dashboard it is", () => {
  const session = sessionOf();
  test("another account: nothing of it, and a way out", async () => {
    const o = fakeClient({ session, rpc: { kb_claim_owner: false, kb_me: { owner: false, member: false, helper: false, name: null, can_invite: false }, kb_profile_repair: false } });
    await show(o.client);
    expect(await screen.findByText("Not your dashboard")).toBeTruthy();
    expect(lit()).toBe(false);
    expect(o.calls.map((c) => c.fn)).toEqual(["kb_claim_owner", "kb_me", "kb_profile_repair"]);
    await press("Sign out");
    expect(await screen.findByText(ABOUT)).toBeTruthy();
  });
  test("a member whose profile was missing gets it made, and their own page", async () => {
    let asked = 0;
    const o = fakeClient({ session, rpc: { kb_claim_owner: false, kb_profile_repair: true, kb_me: () => ({ owner: false, member: asked++ > 0, helper: false, name: "Sam", can_invite: false }) } });
    await show(o.client);
    expect(await screen.findByText("Welcome, Sam")).toBeTruthy();
    expect(lit()).toBe(false);
  });
  test("a member, and only the question who they are fails: said, not \"not yours\"; Try again opens their page", async () => {
    let up = false;
    const o = fakeClient({ session, rpc: { kb_claim_owner: false, kb_me: () => (up ? { owner: false, member: true, helper: false, name: "Sam", can_invite: false } : Object.assign(new Error("boom"), { code: "XX000" })) } });
    await show(o.client);
    expect(await screen.findByText("Couldn't check who owns this dashboard", {}, { timeout: 8000 })).toBeTruthy();
    expect(screen.queryByText("Not your dashboard")).toBeNull();
    up = true;
    await press("Try again");
    expect(await screen.findByText("Welcome, Sam")).toBeTruthy();
    expect(o.calls.filter((c) => c.fn === "kb_claim_owner")).toHaveLength(1);
  });
  test("the check fails: said, not taken for a no; Try again asks again", async () => {
    let up = false;
    const o = fakeClient({ session, rpc: { kb_claim_owner: () => (up ? true : Object.assign(new Error("boom"), { code: "XX000" })) } });
    await show(o.client);
    expect(await screen.findByText("Couldn't check who owns this dashboard", {}, { timeout: 8000 })).toBeTruthy();
    up = true;
    await press("Try again");
    expect(await screen.findByText("inside")).toBeTruthy();
  });
});

describe("a start without a connection", () => {
  const snap = (over = {}) => JSON.stringify({ v: 1, uid: "u1", at: Date.now() - 3600_000, runs: [RUN], runId: RUN.id, overview: overview(), ...over });
  const offline = () => fakeClient({ stored: sessionOf(), session: null, getError: new AuthRetryableFetchError("Network request failed", 0), rpc: { kb_claim_owner: true } });

  test("the session on the phone still stands, and the last figures open", async () => {
    mem.set(SNAP_KEY, snap());
    onlineManager.setOnline(false);
    const o = offline();
    await show(o.client);
    expect(await screen.findByText("inside on stored figures")).toBeTruthy();
    expect(o.calls).toEqual([]);
  });
  test("no figures kept: says it is offline, offers no sign-out, and goes on by itself when the connection is back", async () => {
    onlineManager.setOnline(false);
    await show(offline().client);
    expect(await screen.findByText("You seem to be offline.")).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Sign out" })).toBeNull();
    await act(() => { onlineManager.setOnline(true); });
    expect(await screen.findByText("inside")).toBeTruthy();
  });
  test("another account's figures, or older than a day, are never shown", async () => {
    onlineManager.setOnline(false);
    for (const over of [{ uid: "someone-else" }, { at: Date.now() - 25 * 3600_000 }]) {
      mem.set(SNAP_KEY, snap(over));
      const r = await show(offline().client);
      expect(await screen.findByText("You seem to be offline.")).toBeTruthy();
      await r.unmount();
    }
  });
  test("the owner's check says no: the stored figures close", async () => {
    mem.set(SNAP_KEY, snap());
    const o = fakeClient({ session: sessionOf(), rpc: { kb_claim_owner: false } });
    await show(o.client);
    expect(await screen.findByText("Not your dashboard")).toBeTruthy();
  });
});

test("the figures are kept for the owner while the app is open, and signing out leaves nothing of the account", async () => {
  const o = fakeClient({ session: sessionOf(), rpc: { kb_claim_owner: true } });
  await show(o.client, <><Inside /><Out /></>);
  await screen.findByText("inside");
  await act(async () => { qc.setQueryData(["runs"], [RUN]); qc.setQueryData(["overview", RUN.id], overview()); });
  await waitFor(() => expect(mem.has(SNAP_KEY)).toBe(true), { timeout: 5000 });
  expect(mem.get(SNAP_KEY)).not.toContain("access_token");
  mem.set("kb.run", "7"); mem.set("kb-theme", "dark");
  await press("leave");
  expect(o.auth.signOut).toHaveBeenCalledWith({ scope: "local" });
  expect([...mem.keys()]).toEqual(["kb-theme"]);
  expect(qc.getQueryData(["overview", RUN.id])).toBeUndefined();
});
function Out() { const { signOut } = useAuth(); return <T accessibilityRole="button" onPress={() => void signOut()}>leave</T>; }

test("no project set: the page says where the two values go", async () => {
  await show(null);
  expect(screen.getByText(/README\.md says where they go/)).toBeTruthy();
});

describe("the session in the keychain (iPhone) or the keystore (Android)", () => {
  const store = (jest.requireMock("expo-secure-store") as { __store: Map<string, string> }).__store;
  test("kept in chunks under both phones' size limit, and removed whole", async () => {
    const big = "x".repeat(CHUNK * 2 + 10);
    await secureStorage.setItem("sb-abc-auth-token", big);
    expect(store.get("sb-abc-auth-token.n")).toBe(`a:3:${big.length}`);
    expect(Math.max(...[...store.values()].map((v) => v.length))).toBeLessThanOrEqual(2048);
    expect(await secureStorage.getItem("sb-abc-auth-token")).toBe(big);
    await secureStorage.setItem("sb-abc-auth-token", "short");
    expect(store.has("sb-abc-auth-token.a.1")).toBe(false);
    await secureStorage.removeItem("sb-abc-auth-token");
    expect([...store.keys()]).toEqual([]);
  });
  test("the client reads its own session back, whole or not at all; it is in no other storage", async () => {
    const c = createNativeClient("https://abc.example.test", "k");
    expect(await c.stored()).toBeNull();
    await secureStorage.setItem("sb-abc-auth-token", JSON.stringify(sessionOf()));
    expect((await c.stored())?.user.id).toBe("u1");
    store.set("sb-abc-auth-token.a.0", "{");
    store.set("sb-abc-auth-token.b.0", "{");
    expect(await c.stored()).toBeNull();
    expect([...mem.keys()]).toEqual([]);
    await secureStorage.removeItem("sb-abc-auth-token");
  });
});
