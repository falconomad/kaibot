// @vitest-environment jsdom
// Audit 8, round 7, on the web (the phones: apps/mobile/src/__tests__/audit8r7.test.tsx): failures say what they are.
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { all, doing, mount, q, reducedMotionOn, settle, unmount } from "./a11y/dom";
import { InviteCard } from "./components/InviteCard";
import { MfaCard } from "./components/MfaCard";
import { Register } from "./pages/Register";
import { SignIn } from "./pages/SignIn";
import CodeEntry from "./pwa/CodeEntry";

const h = vi.hoisted(() => ({ auth: null as unknown, rpc: null as unknown }));
vi.mock("./lib/api", async () => {
  const kit = await import("./pages/testkit-api");
  const fail = async () => ({ data: null, error: h.auth });
  return { ...kit, optionalRpc: async () => ({ required: false, ok: true, docs: null }),
    api: new Proxy({}, { get: (_t, k) => (k === "inviteCheck" ? async () => ({ ok: true }) : async () => { throw h.rpc; }) }),
    supa: { ...kit.supa, auth: { ...kit.supa.auth, signInWithOtp: fail, verifyOtp: fail, onAuthStateChange: () => ({ data: { subscription: { unsubscribe() {} } } }), mfa: { listFactors: async () => ({ data: null, error: h.rpc }) } } } };
});
const type = (sel: string, value: string) => doing(() => {
  const el = q<HTMLInputElement>(sel)!;
  Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, "value")!.set!.call(el, value);
  el.dispatchEvent(new Event("input", { bubbles: true }));
});
const go = async () => { await doing(() => { q<HTMLButtonElement>("button.primary")!.click(); }); await settle(20); };
const alert = () => q('[role="alert"]')?.textContent;
beforeEach(() => { reducedMotionOn(); localStorage.clear(); });
afterEach(async () => { await unmount(); });

const SERVER = "The server had a problem. Try again in a moment.", OFTEN = "The server was asked too often. Wait a while, then try again.";
describe.each([
  ["504", { name: "AuthRetryableFetchError", message: "{}", status: 504 }, SERVER],
  ["429", { code: "over_email_send_rate_limit", message: "email rate limit exceeded", status: 429 }, OFTEN],
  ["500", { code: "unexpected_failure", message: "Error sending magic link email", status: 500 }, SERVER],
])("the way in after a %s", (_n, error, words) => {
  beforeEach(() => { h.auth = error; });
  it("sign-in", async () => { await mount(<SignIn />); await type("#email", "a@example.com"); await go(); expect(alert()).toBe(words); });
  it("register", async () => { await mount(<Register search="?invite=ABCD" />); await settle(20); await type("#name", "Sam"); await type("#email", "a@example.com"); await go(); expect(alert()).toBe(words); });
  it("the code is not blamed", async () => { await mount(<CodeEntry email="a@example.com" />); await type("input", "123456"); await go(); expect(alert()).toBe(words); });
});

it.each([
  [{ code: "57014", message: "canceling statement due to statement timeout" }, "the database took too long to answer. Try again in a moment."],
  [{ code: "PGRST303", message: "JWT expired" }, "this sign-in is no longer valid. Sign out and in again."],
  [{ message: "TypeError: Failed to fetch" }, "no answer came. This device may be offline: check the connection, then try again."],
])("Settings: %o", async (e, words) => {
  h.rpc = Object.assign(new Error(e.message), e);
  await mount(<InviteCard />); await settle(20);
  expect(alert()).toBe(`Couldn't load your invites: ${words}`);
  await unmount(); await mount(<MfaCard />); await settle(20);
  await doing(() => { all<HTMLButtonElement>("button")[0].click(); }); await settle(20);
  expect(document.body.textContent).toContain(`Couldn't load your authenticator apps: ${words}`);
});
