// @vitest-environment jsdom
// R4-APP-1: two-factor was turned on with another device. This one is signed in from before: the server refuses it (rightly),
// and its session does not know of the factor yet. The code is asked for, never "Not your dashboard". The phones':
// apps/mobile/src/__tests__/auth.test.tsx.
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { act } from "react";
import { reducedMotionOn, settle, unmount } from "./a11y/dom";
import { meOrCode } from "./lib/mfa";

const token = (aal: string) => `x.${btoa(JSON.stringify({ aal })).replace(/=+$/, "")}.y`;
const sess = (aal: string, factor = false, id = "u1") => ({ access_token: token(aal), user: { id, email: `${id}@example.com`, factors: factor ? [{ id: "f1", factor_type: "totp", status: "verified" }] : [] } });
const net = vi.hoisted(() => ({ session: null as unknown, tell: [] as ((e: string, s: unknown) => void)[], claims: 0, renewed: 0, renew: (): unknown => null, mine: () => false as boolean }));
const emit = (e: string, s: unknown) => { net.session = s; for (const f of net.tell) f(e, s); };
vi.mock("./lib/api", async () => {
  const kit = await import("./pages/testkit-api");
  return { ...kit, stopRealtime: () => {}, supa: { ...kit.supa, auth: { ...kit.supa.auth, getSession: async () => ({ data: { session: net.session }, error: null }),
    onAuthStateChange: (f: (e: string, s: unknown) => void) => { net.tell.push(f); return { data: { subscription: { unsubscribe: () => {} } } }; },
    refreshSession: async () => { net.renewed++; return net.renew(); }, mfa: { listFactors: async () => ({ data: { totp: [{ id: "f1" }] }, error: null }) } } },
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
}, 20_000);

it("a member is not asked for more; a renewal that did not get through is an error, never a no", async () => {
  const renew = vi.fn(async () => ({ data: { session: null }, error: Object.assign(new Error("Failed to fetch"), { name: "AuthRetryableFetchError" }) as never }));
  expect(await meOrCode(async () => ({ member: true }), renew)).toEqual({ member: true });
  expect(renew).not.toHaveBeenCalled();
  await expect(meOrCode(async () => ({ member: false }), renew)).rejects.toThrow("Failed to fetch");
});
