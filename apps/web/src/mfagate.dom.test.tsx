// @vitest-environment jsdom
// R4-APP-1: two-factor was turned on with another device. This one is signed in from before: the server refuses it (rightly),
// and its session does not know of the factor yet. The code is asked for, never "Not your dashboard". The phones':
// apps/mobile/src/__tests__/auth.test.tsx.
import { AuthApiError, AuthRefreshDiscardedError } from "@supabase/auth-js";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { act } from "react";
import { reducedMotionOn, settle, unmount } from "./a11y/dom";
import { meOrCode } from "./lib/meorcode";

const token = (aal: string) => `x.${btoa(JSON.stringify({ aal })).replace(/=+$/, "")}.y`;
const sess = (aal: string, factor = false, id = "u1") => ({ access_token: token(aal), user: { id, email: `${id}@example.com`, factors: factor ? [{ id: "f1", factor_type: "totp", status: "verified" }] : [] } });
/** auth-js's error for a session the server ended (GoTrue: 400 refresh_token_not_found). */
const REVOKED = () => new AuthApiError("Invalid Refresh Token: Refresh Token Not Found", 400, "refresh_token_not_found");
const net = vi.hoisted(() => ({ session: null as unknown, tell: [] as ((e: string, s: unknown) => void)[], claims: 0, renewed: 0, outs: [] as unknown[], renew: (): unknown => null, mine: () => false as boolean }));
const emit = (e: string, s: unknown) => { net.session = s; for (const f of net.tell) f(e, s); };
vi.mock("./lib/api", async () => {
  const kit = await import("./pages/testkit-api");
  return { ...kit, stopRealtime: () => {}, supa: { ...kit.supa, auth: { ...kit.supa.auth, getSession: async () => ({ data: { session: net.session }, error: null }),
    onAuthStateChange: (f: (e: string, s: unknown) => void) => { net.tell.push(f); return { data: { subscription: { unsubscribe: () => {} } } }; },
    refreshSession: async () => { net.renewed++; return net.renew(); }, signOut: async (o?: unknown) => { net.outs.push(o); emit("SIGNED_OUT", null); return { error: null }; }, mfa: { listFactors: async () => ({ data: { totp: [{ id: "f1" }] }, error: null }) } } },
    api: new Proxy({}, { get: (_t, k) => k === "claimOwner" ? async () => { net.claims++; return net.mine(); }
      : k === "meAtSignIn" ? async () => ({ owner: false, member: false, helper: false, name: null, can_invite: false }) : () => new Promise(() => {}) }) };
});
const page = () => (document.body.textContent ?? "").replace(/\s+/g, " ");
const until = (words: string) => vi.waitFor(async () => { await settle(30); expect(page()).toContain(words); }, { timeout: 5000 });
beforeEach(() => { reducedMotionOn(); localStorage.clear(); });
afterEach(async () => { await unmount(); });

it("the code is asked for, once and without a wrong word; after it the server is asked again; a stranger is still refused", async () => {
  net.session = sess("aal1");
  net.mine = () => net.session !== null && (net.session as { access_token: string }).access_token === token("aal2");
  net.renew = () => { const s = sess("aal1", true); emit("TOKEN_REFRESHED", s); return { data: { session: s }, error: null }; };
  document.body.innerHTML = '<div id="root"></div>';
  window.scrollTo = () => {};
  const seen: string[] = [], look = new MutationObserver(() => seen.push(page()));
  look.observe(document.body, { childList: true, subtree: true, characterData: true });
  await act(async () => { await import("./main"); });
  await until("Enter your code");
  expect([net.claims, net.renewed]).toEqual([1, 1]);
  await settle(300); expect([net.claims, net.renewed]).toEqual([1, 1]); // it waits for the person, and asks nothing meanwhile
  await act(async () => { emit("MFA_CHALLENGE_VERIFIED", sess("aal2", true)); });
  await vi.waitFor(async () => { await settle(30); expect(net.claims).toBe(2); expect(page()).not.toContain("Enter your code"); }, { timeout: 5000 });
  await settle(100);
  expect(net.renewed).toBe(1);
  expect(seen.filter((x) => x.includes("Not your dashboard"))).toEqual([]);
  look.disconnect();
  // another person's account, with no factor: renewed once, and refused as before
  await act(async () => { emit("SIGNED_OUT", null); });
  await until("Sign in");
  net.renew = () => { emit("TOKEN_REFRESHED", net.session); return { data: { session: net.session }, error: null }; };
  await act(async () => { emit("SIGNED_IN", sess("aal1", false, "u2")); });
  await until("Not your dashboard");
  await settle(300); expect(net.renewed).toBe(2);
  // what the real server answers (it ended the other sessions when the factor was verified): this account's device had its
  // dashboard, so the reason is known; signed out here only, and the form says why, never "Not your dashboard"
  net.renew = () => ({ data: { session: null }, error: REVOKED() });
  for (const [had, words] of [[true, "Two-factor sign-in was turned on. Sign in again."], [false, "Your sign-in has ended. Sign in again."]] as const) {
    if (had) { await act(async () => { emit("SIGNED_OUT", null); }); await until("We'll email you"); expect(page()).not.toContain("Sign in again."); }
    if (had) localStorage.setItem("kb.snap.v1", JSON.stringify({ v: 1, uid: "u3", at: Date.now(), runs: [], runId: 1, overview: { run: {}, daily: [], heartbeat: [], pending_commands: [], ledger: null, today: null } }));
    seen.length = 0; net.outs = [];
    look.observe(document.body, { childList: true, subtree: true, characterData: true });
    await act(async () => { emit("SIGNED_IN", sess("aal1", false, "u3")); });
    await until(words);
    await settle(200); look.disconnect();
    expect(page()).toContain("We'll email you");
    expect(net.outs).toEqual([{ scope: "local" }]);
    expect(seen.filter((x) => /Not your dashboard|Couldn't check/.test(x))).toEqual([]);
  }
  // signed in again: the sentence is over
  net.renew = () => ({ data: { session: net.session }, error: null });
  await act(async () => { emit("SIGNED_IN", sess("aal1", false, "u2")); });
  await until("Not your dashboard");
  await act(async () => { emit("SIGNED_OUT", null); });
  await until("We'll email you");
  expect(page()).not.toContain("Sign in again.");
}, 20_000);

it("a member is not asked for more; a renewal that did not get through is an error, never a no", async () => {
  const renew = vi.fn(async () => ({ data: { session: null }, error: Object.assign(new Error("Failed to fetch"), { name: "AuthRetryableFetchError" }) as never }));
  const ended = vi.fn(async () => undefined);
  expect(await meOrCode(async () => ({ member: true }), renew, ended)).toEqual({ member: true });
  expect(renew).not.toHaveBeenCalled();
  await expect(meOrCode(async () => ({ member: false }), renew, ended)).rejects.toThrow("Failed to fetch");
  // asked too often, a server that failed, a session that another tab just renewed: none of them is the server's no
  for (const e of [new AuthApiError("Request rate limit reached", 429, "over_request_rate_limit"), new AuthApiError("Database error", 500, "unexpected_failure"), new AuthRefreshDiscardedError("changed under us")])
    await expect(meOrCode(async () => ({ member: false }), async () => ({ data: { session: null }, error: e }), ended)).rejects.toBe(e);
  expect(ended).not.toHaveBeenCalled();
  void meOrCode(async () => ({ member: false }), async () => ({ data: { session: null }, error: REVOKED() }), ended);
  await vi.waitFor(() => expect(ended).toHaveBeenCalledTimes(1));
});
