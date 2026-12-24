// @vitest-environment jsdom
// Owner report, 5 Dec (iPhone, app on the Home Screen): the Sign in button stayed disabled with the emailed code, and
// the emailed link opened the browser instead of the app. The code field took at most 7 characters and wanted exactly
// 6 digits; Supabase's email code can be 6 to 10 digits (a project setting; 8 on some). These tests pin the fix: any length
// from 6 to 10, spaces and dashes dropped, autofill heard through the input event, verifyOtp with type "email", the
// code path first from the home screen, and the two-factor step after a code sign-in (#997).
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { activate, doing, mount, q, reducedMotionOn, settle, unmount } from "../a11y/dom";
import { auditNode, lines } from "../a11y/axe";
import { cleanEmailCode, isEmailCode } from "../lib/emailcode";
import { aalOf, needsCode } from "../lib/mfa";
import type { Session } from "../lib/supa";
import { SignIn } from "../pages/SignIn";
import CodeEntry from "./CodeEntry";

type Err = { code?: string; message: string } | null;
const auth = vi.hoisted(() => ({
  verifyOtp: vi.fn<(a: { email: string; token: string; type: string }) => Promise<{ data: unknown; error: Err }>>(),
  signInWithOtp: vi.fn<(a: unknown) => Promise<{ error: Err }>>(),
  said: new Set<(e: string) => void>(),
  onAuthStateChange: (f: (e: string) => void) => { auth.said.add(f); return { data: { subscription: { unsubscribe: () => { auth.said.delete(f); } } } }; },
}));
vi.mock("../lib/api", async () => {
  const kit = await import("../pages/testkit-api");
  return { ...kit, supa: { ...kit.supa, auth: { ...kit.supa.auth, ...auth } } };
});

const text = (el: Element | null) => (el?.textContent ?? "").replace(/\s+/g, " ").trim();
const standalone = (on: boolean, how: "media" | "navigator" = "media") => {
  window.matchMedia = ((query: string) => ({ matches: on && how === "media" && /display-mode: standalone/.test(query), media: query,
    addEventListener() {}, removeEventListener() {}, addListener() {}, removeListener() {}, onchange: null, dispatchEvent: () => false })) as typeof window.matchMedia;
  Object.defineProperty(window.navigator, "standalone", { value: on && how === "navigator" ? true : undefined, configurable: true });
};
const setValue = (el: HTMLInputElement, value: string) => Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, "value")!.set!.call(el, value);
/** What iOS autofill and typing do: the value changes and an `input` event follows. */
const fill = (el: HTMLInputElement, value: string) => doing(() => { setValue(el, value); el.dispatchEvent(new Event("input", { bubbles: true })); });
/** A paste: the clipboard's text lands in the field, then the same `input` event. */
const paste = (el: HTMLInputElement, value: string) => doing(() => {
  el.dispatchEvent(new Event("paste", { bubbles: true, cancelable: true }));
  setValue(el, value);
  el.dispatchEvent(new InputEvent("input", { bubbles: true, inputType: "insertFromPaste", data: value }));
});
const codeInput = () => q<HTMLInputElement>('input[autocomplete="one-time-code"]')!;
const signInButton = () => [...document.querySelectorAll<HTMLButtonElement>("button")].find((b) => text(b) === "Sign in")!;

beforeEach(() => {
  reducedMotionOn();
  localStorage.clear();
  standalone(true);
  auth.verifyOtp.mockReset().mockResolvedValue({ data: {}, error: null });
  auth.signInWithOtp.mockReset().mockResolvedValue({ error: null });
});
afterEach(async () => { await unmount(); standalone(false); });

describe("the emailed code", () => {
  it("6 to 10 digits; spaces and dashes are dropped; letters or too few/many digits are not a code", () => {
    expect(cleanEmailCode(" 1234 5678 ")).toBe("12345678");
    expect(cleanEmailCode("123-456")).toBe("123456");
    expect(cleanEmailCode("1234–5678")).toBe("12345678"); // an en dash, as some mail apps show it
    expect(cleanEmailCode("12 34 56")).toBe("123456"); // no-break and narrow spaces from autofill
    for (const ok of ["123456", "12345678", "1234567890", "123 456", "1234-5678"]) expect(isEmailCode(ok)).toBe(true);
    for (const no of ["", "12345", "12345678901", "12a456", "123.456"]) expect(isEmailCode(no)).toBe(false);
  });
});

describe("signing in with the code from the home screen", () => {
  it("right: the button stays on Checking… until the dashboard takes over; if the session ends before that, it works again", async () => {
    await mount(<CodeEntry email="owner@example.com" />);
    await fill(codeInput(), "123456");
    await activate(signInButton());
    await settle();
    expect(text(q("button.primary"))).toBe("Checking…");
    await doing(() => { for (const f of auth.said) f("SIGNED_OUT"); });
    expect(signInButton().disabled).toBe(false);
  });
  it.each([["6 digits", "123456"], ["8 digits", "12345678"]])("%s: typed, the button enables and verifyOtp gets type 'email'", async (_, code) => {
    await mount(<CodeEntry email="owner@example.com" />);
    expect(signInButton().disabled).toBe(true);
    await fill(codeInput(), code.slice(0, 5));
    expect(signInButton().disabled).toBe(true);
    await fill(codeInput(), code);
    expect(codeInput().value).toBe(code); // nothing cut off
    expect(signInButton().disabled).toBe(false);
    await activate(signInButton());
    await settle();
    expect(auth.verifyOtp).toHaveBeenCalledWith({ email: "owner@example.com", token: code, type: "email" });
    expect(q('[role="alert"]')).toBeNull();
  });

  it.each([["spaces", "1234 5678", "12345678"], ["a dash", "1234-5678", "12345678"], ["a dash, 6 digits", "123-456", "123456"],
    ["spaces around", " 123 456 ", "123456"]])("a pasted code with %s signs in with the digits only", async (_, pasted, sent) => {
    await mount(<CodeEntry email="owner@example.com" />);
    await paste(codeInput(), pasted);
    expect(signInButton().disabled).toBe(false);
    await activate(signInButton());
    await settle();
    expect(auth.verifyOtp).toHaveBeenCalledWith({ email: "owner@example.com", token: sent, type: "email" });
  });

  it("iOS autofill (the code from Mail, through an input event) enables the button; Enter signs in", async () => {
    await mount(<CodeEntry email="owner@example.com" />);
    const input = codeInput();
    expect(input.getAttribute("autocomplete")).toBe("one-time-code");
    expect(input.getAttribute("inputmode")).toBe("numeric");
    expect(input.hasAttribute("maxlength")).toBe(false);
    expect(input.hasAttribute("pattern")).toBe(false);
    await fill(input, "87654321");
    expect(signInButton().disabled).toBe(false);
    await doing(() => { input.dispatchEvent(new KeyboardEvent("keydown", { key: "Enter", bubbles: true })); });
    await settle();
    expect(auth.verifyOtp).toHaveBeenCalledTimes(1);
    expect(auth.verifyOtp.mock.calls[0][0]).toMatchObject({ token: "87654321", type: "email" });
  });

  it("a wrong code is said in words, and typing again clears it", async () => {
    auth.verifyOtp.mockResolvedValue({ data: {}, error: { message: "Token has expired or is invalid" } });
    await mount(<CodeEntry email="owner@example.com" />);
    await fill(codeInput(), "00000000");
    await activate(signInButton());
    await settle();
    expect(text(q('[role="alert"]'))).toMatch(/^That code didn't work\./);
    await fill(codeInput(), "0000000");
    expect(q('[role="alert"]')).toBeNull();
  });
});

describe("the sign-in page", () => {
  const sendTo = async (email: string) => {
    await fill(q<HTMLInputElement>("#email")!, email);
    await doing(() => { q<HTMLButtonElement>("button.primary")!.click(); });
    await settle(20);
  };

  it.each(["media", "navigator"] as const)("from the home screen (%s): the code comes first, with a note that the link opens the browser", async (how) => {
    standalone(true, how);
    await mount(<SignIn />);
    expect(text(q("button.primary"))).toBe("Email me a code");
    await sendTo("owner@example.com");
    expect(auth.signInWithOtp).toHaveBeenCalledTimes(1);
    expect(text(q("h1"))).toBe("Enter the code from your email");
    expect(text(document.body)).toContain("The link in the email opens your browser, not this app.");
    expect(text(document.body)).not.toContain("Check your email");
    expect(codeInput()).not.toBeNull();
    // The code field is the first field and its button the first one on the screen.
    expect(document.querySelector("input")).toBe(codeInput());
    expect(document.querySelector("button")).toBe(signInButton());
    await fill(codeInput(), "12345678");
    await activate(signInButton());
    await settle();
    expect(auth.verifyOtp).toHaveBeenCalledWith({ email: "owner@example.com", token: "12345678", type: "email" });
    expect(lines(await auditNode(document.body))).toEqual([]);
  });

  it("in a browser tab: the link, and the code field too, with a note that the link works only in this browser (M-3, #1230)", async () => {
    standalone(false);
    await mount(<SignIn />);
    expect(text(q("button.primary"))).toBe("Email me a link");
    await sendTo("owner@example.com");
    const arg = auth.signInWithOtp.mock.calls[0][0] as { options: { emailRedirectTo: string; shouldCreateUser: boolean } };
    expect(arg.options.emailRedirectTo).toBe(`${window.location.origin}/?from=signin`);
    expect(arg.options.shouldCreateUser).toBe(false);
    expect(text(q("h1"))).toBe("Check your email");
    expect(text(document.body)).toContain("Open the link in this same browser, or type the code from the email here.");
    expect(codeInput()).not.toBeNull();
    await fill(codeInput(), "12345678");
    await activate(signInButton());
    await settle();
    expect(auth.verifyOtp).toHaveBeenCalledWith({ email: "owner@example.com", token: "12345678", type: "email" });
    expect(lines(await auditNode(document.body))).toEqual([]);
  });
});

describe("two-factor after a code sign-in (#997)", () => {
  const b64 = (o: object) => btoa(JSON.stringify(o)).replace(/=+$/, "").replace(/\+/g, "-").replace(/\//g, "_");
  const session = (factors: object[]) => ({
    access_token: `${b64({ alg: "HS256" })}.${b64({ sub: "u1", aal: "aal1", amr: [{ method: "otp" }] })}.sig`,
    user: { id: "u1", email: "owner@example.com", factors },
  }) as unknown as Session;

  it("the session the code gives is aal1, so an account with an authenticator app is asked for its code next", () => {
    expect(needsCode(aalOf(session([{ id: "f1", factor_type: "totp", status: "verified" }])))).toBe(true);
    expect(needsCode(aalOf(session([])))).toBe(false);
  });

  it("the code field signs in only through Supabase Auth: the gate (main.tsx) still sees the session and asks for aal2", async () => {
    const src = (await import("../main.tsx?raw")).default;
    expect(src).toMatch(/onAuthStateChange\(\(e, s\) => \{ if \(s \|\| e !== "INITIAL_SESSION"\) go\(s\); \}\)/);
    expect(src.indexOf('if (code || entering === "code") return signing(<MfaCode')).toBeGreaterThan(-1);
    expect(src.indexOf('if (code || entering === "code") return signing(<MfaCode')).toBeLessThan(src.indexOf("if (owner.isPending)"));
  });
});
