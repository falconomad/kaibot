// @vitest-environment jsdom
// Two-factor sign-in (#892; owner steps Dec, step 18). The gate's decision (lib/mfa.ts) is pinned against auth-js's own
// getAuthenticatorAssuranceLevel; the code screen and the Settings card are mounted in jsdom with Supabase Auth's MFA
// calls replaced by recorders, so the tests see what is sent. An account without a verified factor is never asked.
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { AuthClient } from "@supabase/auth-js";
import { doing, mount, q, reducedMotionOn, settle, unmount } from "./a11y/dom";
import { LOST_AUTHENTICATOR, aalOf, cleanCode, isCode, needsCode, tokenAal } from "./lib/mfa";
import { WRONG_CODE, codeError } from "./lib/errorwords";
import { NO_FACTOR } from "./lib/signinwords";
import { MfaCode } from "./pages/SignIn";
import { MfaCard } from "./components/MfaCard";
import type { Session } from "./lib/supa";
import src from "./main.tsx?raw";

type R = Promise<{ data: unknown; error: { code?: string; message: string } | null }>;
const rec = vi.hoisted(() => ({
  list: vi.fn<() => R>(),
  enroll: vi.fn<(a: Record<string, unknown>) => R>(),
  verify: vi.fn<(a: { factorId: string; code: string }) => R>(),
  unenroll: vi.fn<(a: { factorId: string }) => R>(),
  refresh: vi.fn<() => R>(),
  signOut: vi.fn(),
}));
vi.mock("./lib/api", async () => {
  const kit = await import("./pages/testkit-api");
  return {
    ...kit,
    supa: { ...kit.supa, auth: { ...kit.supa.auth, signOut: rec.signOut, refreshSession: rec.refresh,
      mfa: { listFactors: rec.list, enroll: rec.enroll, challengeAndVerify: rec.verify, unenroll: rec.unenroll } } },
  };
});

const b64 = (o: object) => btoa(JSON.stringify(o)).replace(/=+$/, "").replace(/\+/g, "-").replace(/\//g, "_");
const jwt = (claims: object) => `${b64({ alg: "HS256", typ: "JWT" })}.${b64({ sub: "u1", exp: 4102444800, ...claims })}.sig`;
const factor = (status: "verified" | "unverified", id = "f1", name = "Phone") =>
  ({ id, friendly_name: name, factor_type: "totp", status, created_at: "2026-12-04T10:00:00Z", updated_at: "2026-12-04T10:00:00Z" });
const session = (aal: string, factors: ReturnType<typeof factor>[] = []) => ({
  access_token: jwt({ aal }), refresh_token: "r", token_type: "bearer", expires_in: 3600, expires_at: 4102444800,
  user: { id: "u1", email: "owner@example.com", aud: "authenticated", app_metadata: {}, user_metadata: {}, created_at: "", factors },
}) as unknown as Session;

const text = (el: Element | null) => (el?.textContent ?? "").replace(/\s+/g, " ").trim();
const type = (sel: string, value: string) => doing(() => {
  const el = q<HTMLInputElement>(sel)!;
  Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, "value")!.set!.call(el, value);
  el.dispatchEvent(new Event("input", { bubbles: true }));
});
const button = (label: string) => [...document.querySelectorAll("button")].find((b) => text(b) === label || b.getAttribute("aria-label") === label);
const click = async (label: string) => { await doing(() => { button(label)!.click(); }); await settle(); };
const submit = async () => { await doing(() => { q<HTMLButtonElement>("button.primary")!.click(); }); await settle(); };
const ok = (data: unknown = {}) => Promise.resolve({ data, error: null });

beforeEach(() => {
  reducedMotionOn();
  for (const f of Object.values(rec)) f.mockReset();
  rec.refresh.mockImplementation(() => ok());
});
afterEach(async () => { await unmount(); });

describe("the gate's decision", () => {
  it("asks only when the account has a verified factor and the session is aal1", () => {
    expect(needsCode(aalOf(session("aal1")))).toBe(false);                          // no factor: as before, no lock-out
    expect(needsCode(aalOf(session("aal1", [factor("unverified")])))).toBe(false); // an unfinished enrolment doesn't count
    expect(needsCode(aalOf(session("aal1", [factor("verified")])))).toBe(true);
    expect(needsCode(aalOf(session("aal2", [factor("verified")])))).toBe(false);   // the code was given
    expect(needsCode(aalOf(null))).toBe(false);
  });

  it("an unreadable token with a verified factor still asks (fails closed)", () => {
    const s = { ...session("aal1", [factor("verified")]), access_token: "not-a-jwt" } as Session;
    expect(tokenAal(s.access_token)).toBeNull();
    expect(needsCode(aalOf(s))).toBe(true);
  });

  it.each([
    ["aal1, no factor", session("aal1")],
    ["aal1, unverified factor", session("aal1", [factor("unverified")])],
    ["aal1, verified factor", session("aal1", [factor("verified")])],
    ["aal2, verified factor", session("aal2", [factor("verified")])],
  ])("%s: the same levels as auth-js's getAuthenticatorAssuranceLevel", async (_n, s) => {
    const mem = new Map<string, string>([["sb-test-auth-token", JSON.stringify(s)]]);
    const auth = new AuthClient({ url: "http://localhost:54321/auth/v1", storageKey: "sb-test-auth-token", autoRefreshToken: false,
      persistSession: true, detectSessionInUrl: false,
      storage: { getItem: (k) => mem.get(k) ?? null, setItem: (k, v) => { mem.set(k, v); }, removeItem: (k) => { mem.delete(k); } } });
    const { data, error } = await auth.mfa.getAuthenticatorAssuranceLevel();
    expect(error).toBeNull();
    expect(aalOf(s)).toEqual({ currentLevel: data!.currentLevel, nextLevel: data!.nextLevel });
  });

  it("main.tsx asks for the code before the owner check, so nothing of the dashboard is fetched first", () => {
    expect(src).toContain("const asksCode = (s: Session | null | undefined) => !!s && needsCode(aalOf(s));");
    expect(src).toContain("const code = asksCode(session);");
    expect(src).toMatch(/if \(s && !asksCode\(s\)\) \{\s*askFirst\(\)/); // the first questions too
    expect(src).toMatch(/queryFn: api\.claimOwner, enabled: !!session && !code/);
    const ask = src.indexOf('if (code || entering === "code") return signing(<MfaCode session={session} />);');
    expect(ask).toBeGreaterThan(0);
    expect(ask).toBeLessThan(src.indexOf("if (owner.isPending)"));
  });

  it("codes: six digits, spaces dropped; a wrong code gets plain words", () => {
    expect(isCode("123456")).toBe(true); expect(isCode("123 456")).toBe(true); expect(cleanCode("123 456")).toBe("123456");
    expect(isCode("12345")).toBe(false); expect(isCode("12345a")).toBe(false);
    expect(codeError({ code: "mfa_verification_failed", message: "Invalid TOTP code entered" })).toBe(WRONG_CODE);
    expect(codeError({ message: "Network down" })).toBe("Network down");
  });
});

describe("the code screen at sign-in", () => {
  it("sends the code for the account's verified factor; Continue waits for six digits", async () => {
    rec.list.mockImplementation(() => ok({ all: [factor("verified", "f9")], totp: [factor("verified", "f9")] }));
    rec.verify.mockImplementation(() => ok());
    await mount(<MfaCode session={session("aal1", [factor("verified", "f1")])} />);
    await settle();
    expect(text(document.body)).toContain("Enter your code");
    expect(q<HTMLButtonElement>("button.primary")!.disabled).toBe(true);
    await type("#mfa-code", "123 456");
    await submit();
    expect(rec.verify).toHaveBeenCalledWith({ factorId: "f9", code: "123456" });   // the server's list wins
  });

  it("a wrong code says so, clears the box and keeps the form", async () => {
    rec.list.mockImplementation(() => new Promise(() => {}));
    rec.verify.mockImplementation(() => Promise.resolve({ data: null, error: { code: "mfa_verification_failed", message: "Invalid TOTP code entered" } }));
    await mount(<MfaCode session={session("aal1", [factor("verified")])} />);
    await type("#mfa-code", "000000");
    await submit();
    expect(rec.verify).toHaveBeenCalledWith({ factorId: "f1", code: "000000" });
    expect(text(q('[role="alert"]'))).toBe(WRONG_CODE);
    expect(q<HTMLInputElement>("#mfa-code")!.value).toBe("");
  });

  // R28-APP-2: the last app was removed (in Settings elsewhere, or in Supabase after a lost phone); this session's copy still names it
  const none = () => ok({ all: [], totp: [] });
  it("R28-APP-2: no app left on the account: the session is renewed, once, so that the gate can let it in", async () => {
    rec.list.mockImplementation(none);
    await mount(<MfaCode session={session("aal1", [factor("verified")])} />);
    await settle();
    expect(rec.refresh).toHaveBeenCalledTimes(1);
    expect(q<HTMLButtonElement>("button.primary")!.disabled).toBe(true); // no code is asked of an app that is gone
  });
  it("a red line about a missing app is not shown while the renewal is under way", async () => {
    let done: (v: Awaited<R>) => void = () => {};
    rec.list.mockImplementation(none); rec.refresh.mockImplementation(() => new Promise((ok) => { done = ok; }));
    await mount(<MfaCode session={session("aal1", [factor("verified")])} />);
    await settle();
    expect(rec.refresh).toHaveBeenCalledTimes(1); expect(q('[role="alert"]')).toBeNull();
    expect(q<HTMLButtonElement>("button.primary")!.disabled).toBe(true);
    await doing(() => done({ data: { session: null }, error: { message: "Invalid Refresh Token" } })); await settle();
    expect(text(q('[role="alert"]'))).toBe(NO_FACTOR);
  });
  it("nor when the renewal let the device in: the card stands until the server has answered who it is", async () => {
    rec.list.mockImplementation(none); rec.refresh.mockImplementation(() => ok({ session: session("aal1") }));
    await mount(<MfaCode session={session("aal1", [factor("verified")])} />);
    await settle(); await settle();
    expect(rec.refresh).toHaveBeenCalledTimes(1); expect(q('[role="alert"]')).toBeNull();
  });
  it("removed while the card was open: 'Checking…' stands until the renewal is through", async () => {
    let left = [factor("verified")], done: (v: Awaited<R>) => void = () => {};
    rec.list.mockImplementation(() => ok({ all: left, totp: left })); rec.refresh.mockImplementation(() => new Promise((ok) => { done = ok; }));
    rec.verify.mockImplementation(() => { left = []; return Promise.resolve({ data: null, error: { code: "mfa_factor_not_found", message: "Factor not found" } }); });
    await mount(<MfaCode session={session("aal1", [factor("verified")])} />);
    await settle(); await type("#mfa-code", "123456"); await submit(); await settle();
    expect(q('[role="alert"]')).toBeNull(); expect(text(q("button.primary"))).toBe("Checking…");
    await doing(() => done({ data: { session: null }, error: { message: "Invalid Refresh Token" } })); await settle();
    expect([...document.querySelectorAll('[role="alert"]')].map(text)).toEqual([NO_FACTOR]);
  });
  it.each([["is refused", () => ok({ session: null }).then((r) => ({ ...r, error: { message: "Invalid Refresh Token" } }))], ["does not get through", () => Promise.reject(new Error("Failed to fetch"))]])("R28-APP-2: the renewal %s: said, and not tried again and again", async (_n, answer) => {
    rec.list.mockImplementation(none); rec.refresh.mockImplementation(answer);
    await mount(<MfaCode session={session("aal1", [factor("verified")])} />);
    await settle(); await settle();
    expect(rec.refresh).toHaveBeenCalledTimes(1); expect(rec.list).toHaveBeenCalledTimes(1);
    expect(text(q('[role="alert"]'))).toBe(NO_FACTOR);
  });
  it("R28-APP-2: a list that could not be read renews nothing and keeps the app the session names", async () => {
    rec.list.mockImplementation(() => Promise.resolve({ data: null, error: { message: "Failed to fetch" } }));
    rec.verify.mockImplementation(() => ok());
    await mount(<MfaCode session={session("aal1", [factor("verified")])} />);
    await settle();
    expect(rec.refresh).not.toHaveBeenCalled();
    await type("#mfa-code", "123456"); await submit();
    expect(rec.verify).toHaveBeenCalledWith({ factorId: "f1", code: "123456" });
  });
  it("R28-APP-2: removed while the card was open: the code looks again, and one message says it", async () => {
    let left = [factor("verified")];
    rec.list.mockImplementation(() => ok({ all: left, totp: left }));
    rec.verify.mockImplementation(() => { left = []; return Promise.resolve({ data: null, error: { code: "mfa_factor_not_found", message: "Factor not found" } }); });
    await mount(<MfaCode session={session("aal1", [factor("verified")])} />);
    await settle();
    expect(rec.refresh).not.toHaveBeenCalled();
    await type("#mfa-code", "123456"); await submit(); await settle();
    expect(rec.list).toHaveBeenCalledTimes(2); expect(rec.refresh).toHaveBeenCalledTimes(1);
    expect([...document.querySelectorAll('[role="alert"]')].map(text)).toEqual([NO_FACTOR]);
  });

  it("offers sign-out", async () => {
    rec.list.mockImplementation(() => new Promise(() => {}));
    await mount(<MfaCode session={session("aal1", [factor("verified")])} />);
    await click("Sign out");
    expect(rec.signOut).toHaveBeenCalledTimes(1);
  });

  it("says how to get back in without the app (W4-13, #1227)", async () => {
    rec.list.mockImplementation(() => new Promise(() => {}));
    await mount(<MfaCode session={session("aal1", [factor("verified")])} />);
    expect(text(document.body)).toContain("Lost the phone with your authenticator app? In the Supabase dashboard open Authentication, Users, this account, and delete its MFA factor.");
  });
});

describe("Settings: Two-factor sign-in", () => {
  /** The apps and the form are in the row's sheet. */
  const openIt = async () => { await doing(() => { [...document.querySelectorAll("button")].find((b) => text(b).startsWith("Two-factor sign-in"))!.click(); }); await settle(); };

  it("off: add an app, see the QR code and the key, confirm with a code", async () => {
    let factors: ReturnType<typeof factor>[] = [];
    rec.list.mockImplementation(() => ok({ all: factors, totp: factors.filter((f) => f.status === "verified") }));
    rec.enroll.mockImplementation(() => ok({ id: "new", type: "totp",
      totp: { qr_code: "data:image/svg+xml;utf-8,<svg/>", secret: "JBSWY3DPEHPK3PXP", uri: "otpauth://totp/x" } }));
    rec.verify.mockImplementation(() => { factors = [factor("verified", "new", "Authenticator app")]; return ok(); });
    await mount(<MfaCard />);
    await settle();
    await openIt();
    expect(text(document.body)).toContain("Off.");
    await click("Add an authenticator app");
    expect(rec.enroll).toHaveBeenCalledTimes(1);
    expect(rec.enroll.mock.calls[0][0]).toMatchObject({ factorType: "totp" });
    expect(q<HTMLImageElement>("img")!.getAttribute("src")).toBe("data:image/svg+xml;utf-8,<svg/>");
    expect(text(q('[aria-label="Secret key"]'))).toBe("JBSWY3DPEHPK3PXP");
    // M-11 (#1268): on the phone itself, a link that opens the authenticator app and a copy button for the key
    expect(q<HTMLAnchorElement>('a[href^="otpauth://"]')!.getAttribute("href")).toBe("otpauth://totp/x");
    expect(text(q('a[href^="otpauth://"]'))).toBe("Open in your authenticator app");
    const wrote = vi.fn(async () => {});
    Object.defineProperty(navigator, "clipboard", { value: { writeText: wrote }, configurable: true });
    await click("Copy the key");
    expect(wrote).toHaveBeenCalledWith("JBSWY3DPEHPK3PXP");
    expect(text(document.body)).toContain("Key copied.");
    await type("#mfa-new-code", "654321");
    await submit();
    expect(rec.verify).toHaveBeenCalledWith({ factorId: "new", code: "654321" });
    await settle();
    expect(text(document.body)).toContain("Two-factor sign-in is on.");
    expect(text(q('[aria-label="Authenticator apps"]'))).toContain("Authenticator app");
    expect(q("img")).toBeNull();
  });

  it("a wrong code at confirmation keeps the QR code up", async () => {
    rec.list.mockImplementation(() => ok({ all: [], totp: [] }));
    rec.enroll.mockImplementation(() => ok({ id: "new", type: "totp", totp: { qr_code: "data:x", secret: "S", uri: "" } }));
    rec.verify.mockImplementation(() => Promise.resolve({ data: null, error: { code: "mfa_verification_failed", message: "Invalid TOTP code entered" } }));
    await mount(<MfaCard />);
    await settle();
    await openIt();
    await click("Add an authenticator app");
    await type("#mfa-new-code", "111111");
    await submit();
    expect(text(q('[role="alert"]'))).toBe(WRONG_CODE);
    expect(q("img")).not.toBeNull();
  });

  it("cancel removes the unfinished factor", async () => {
    rec.list.mockImplementation(() => ok({ all: [], totp: [] }));
    rec.enroll.mockImplementation(() => ok({ id: "new", type: "totp", totp: { qr_code: "data:x", secret: "S", uri: "" } }));
    rec.unenroll.mockImplementation(() => ok());
    await mount(<MfaCard />);
    await settle();
    await openIt();
    await click("Add an authenticator app");
    await click("Cancel");
    expect(rec.unenroll).toHaveBeenCalledWith({ factorId: "new" });
    expect(q("img")).toBeNull();
  });

  it("on: lists the app; Remove asks once more, then unenrolls and renews the session", async () => {
    let factors = [factor("verified", "f1", "Phone")];
    rec.list.mockImplementation(() => ok({ all: factors, totp: factors }));
    rec.unenroll.mockImplementation(() => { factors = []; return ok(); });
    await mount(<MfaCard />);
    await settle();
    await openIt();
    expect(text(document.body)).toContain("On.");
    expect(text(document.body)).toContain(LOST_AUTHENTICATOR); // W4-13 (#1227)
    expect(text(q('[aria-label="Authenticator apps"]'))).toContain("Phone");
    await click("Remove Phone");
    expect(rec.unenroll).not.toHaveBeenCalled();
    await click("Yes, remove Phone");
    expect(rec.unenroll).toHaveBeenCalledWith({ factorId: "f1" });
    expect(rec.refresh).toHaveBeenCalledTimes(1);
    await settle();
    expect(text(document.body)).toContain("Phone removed. Sign-in no longer asks for a code.");
    expect(text(document.body)).toContain("Off.");
  });

  it("a refused removal shows Supabase's words", async () => {
    rec.list.mockImplementation(() => ok({ all: [factor("verified")], totp: [factor("verified")] }));
    rec.unenroll.mockImplementation(() => Promise.resolve({ data: null, error: { message: "AAL2 required to unenroll verified factor" } }));
    await mount(<MfaCard />);
    await settle();
    await openIt();
    await click("Remove Phone");
    await click("Yes, remove Phone");
    expect(text(q('[role="alert"]'))).toBe("AAL2 required to unenroll verified factor");
  });
});
