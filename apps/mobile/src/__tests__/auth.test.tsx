// Sign-in with the e-mail code, the second factor, and the session kept in SecureStore in chunks.
import { fireEvent, render, screen } from "@testing-library/react-native";
import type { ReactNode } from "react";
import { AuthProvider, signInError, stateOf } from "../auth";
import { CHUNK, secureStorage } from "../secureStorage";
import { SignIn } from "../signin/SignIn";
import type { NativeClient } from "../supabase";
import { ThemeProvider } from "../theme";

const b64 = (o: object) => Buffer.from(JSON.stringify(o)).toString("base64url");
const token = (aal: string) => `x.${b64({ aal })}.y`;
const session = (aal: string, verified: boolean) => ({ access_token: token(aal),
  user: { factors: verified ? [{ status: "verified" }] : [] } }) as never;

function fakeClient() {
  let listener: ((e: string, s: unknown) => void) | null = null;
  const auth = {
    getSession: jest.fn(async () => ({ data: { session: null } })),
    onAuthStateChange: jest.fn((f: (e: string, s: unknown) => void) => { listener = f; return { data: { subscription: { unsubscribe: jest.fn() } } }; }),
    signInWithOtp: jest.fn(async () => ({ error: null })),
    verifyOtp: jest.fn(async () => { listener?.("SIGNED_IN", session("aal1", false)); return { error: null }; }),
    signOut: jest.fn(async () => ({ error: null })),
    mfa: { listFactors: jest.fn(async () => ({ data: { totp: [{ id: "f1" }] } })), challengeAndVerify: jest.fn(async () => ({ error: null })) },
  };
  return { auth, rpc: jest.fn(), kb: {} } as unknown as NativeClient & { auth: typeof auth };
}
const wrap = async (c: NativeClient, ui: ReactNode) => render(<ThemeProvider scheme="light"><AuthProvider client={c}>{ui}</AuthProvider></ThemeProvider>);

test("e-mail, then the code: the code is sent only to an existing account, and checked as an e-mail OTP", async () => {
  const c = fakeClient();
  await wrap(c, <SignIn />);
  await fireEvent.changeText(await screen.findByLabelText("E-mail"), " owner@example.com ");
  await fireEvent.press(screen.getByRole("button", { name: "Email me a code" }));
  expect(c.auth.signInWithOtp).toHaveBeenCalledWith({ email: "owner@example.com", options: { shouldCreateUser: false } });
  await fireEvent.changeText(screen.getByLabelText("Code from the e-mail"), "123 456");
  await fireEvent.press(screen.getByRole("button", { name: "Sign in" }));
  expect(c.auth.verifyOtp).toHaveBeenCalledWith({ email: "owner@example.com", token: "123456", type: "email" });
});

test("a code that is not 6 to 10 digits is refused before it is sent", async () => {
  const c = fakeClient();
  await wrap(c, <SignIn />);
  await fireEvent.changeText(await screen.findByLabelText("E-mail"), "owner@example.com");
  await fireEvent.press(screen.getByRole("button", { name: "Email me a code" }));
  await fireEvent.changeText(screen.getByLabelText("Code from the e-mail"), "12");
  await fireEvent.press(screen.getByRole("button", { name: "Sign in" }));
  expect(c.auth.verifyOtp).not.toHaveBeenCalled();
  expect(screen.getByRole("alert")).toHaveTextContent(/6 to 10 digits/);
});

test("an account with a verified factor is asked for it; nothing of the dashboard before", () => {
  expect(stateOf(session("aal1", true)).kind).toBe("needsSecondFactor");
  expect(stateOf(session("aal2", true)).kind).toBe("signedIn");
  expect(stateOf(session("aal1", false)).kind).toBe("signedIn");
  expect(stateOf(null).kind).toBe("signedOut");
});

test("invite-only in plain words", () => {
  expect(signInError({ message: "Signups not allowed for otp" })).toMatch(/invite-only/);
  expect(signInError({ message: "Token has expired or is invalid", code: "otp_expired" })).toMatch(/expired/);
});

test("the session is kept in SecureStore in chunks and removed whole", async () => {
  const store = (jest.requireMock("expo-secure-store") as { __store: Map<string, string> }).__store;
  const big = "x".repeat(CHUNK * 2 + 10);
  await secureStorage.setItem("sb-abc-auth-token", big);
  expect(store.get("sb-abc-auth-token.n")).toBe(`a:3:${big.length}`);
  expect(await secureStorage.getItem("sb-abc-auth-token")).toBe(big);
  await secureStorage.setItem("sb-abc-auth-token", "short");
  expect(store.has("sb-abc-auth-token.a.1")).toBe(false);
  await secureStorage.removeItem("sb-abc-auth-token");
  expect(await secureStorage.getItem("sb-abc-auth-token")).toBeNull();
});
