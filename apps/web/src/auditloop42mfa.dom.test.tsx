// @vitest-environment jsdom
// Audit round 42: the two-factor card with Supabase Auth's calls replaced by recorders.
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { doing, mount, q, reducedMotionOn, settle, unmount } from "./a11y/dom";
import { MfaCard } from "./components/MfaCard";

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


const text = (el: Element | null) => (el?.textContent ?? "").replace(/\s+/g, " ").trim();
const button = (label: string) => [...document.querySelectorAll("button")].find((b) => text(b) === label || b.getAttribute("aria-label") === label);
const click = async (label: string) => { await doing(() => { button(label)!.click(); }); await settle(); };
const ok = (data: unknown = {}) => Promise.resolve({ data, error: null });

beforeEach(() => {
  reducedMotionOn();
  for (const f of Object.values(rec)) f.mockReset();
  rec.refresh.mockImplementation(() => ok());
});
afterEach(async () => { await unmount(); });

it("the second key does not say copied before it is", async () => {
  let n = 0;
  rec.list.mockImplementation(() => ok({ all: [], totp: [] })); rec.unenroll.mockImplementation(() => ok());
  rec.enroll.mockImplementation(() => ok({ id: `f${++n}`, type: "totp", totp: { qr_code: "data:x", secret: `KEY${n}`, uri: "" } }));
  let clip = ""; Object.defineProperty(navigator, "clipboard", { value: { writeText: async (s: string) => { clip = s; } }, configurable: true });
  await mount(<MfaCard />); await settle();
  await doing(() => { [...document.querySelectorAll("button")].find((b) => text(b).startsWith("Two-factor sign-in"))!.click(); }); await settle();
  await click("Add an authenticator app"); await click("Copy the key"); await click("Cancel"); await click("Add an authenticator app");
  expect([text(q('[aria-label="Secret key"]')), clip]).toEqual(["KEY2", "KEY1"]);
  const says = text(document.body).includes("Key copied.");
  expect(says).toBe(false);
});

it("a code whose answer was lost: the account's list says that it is on (R44-WEB-6)", async () => {
  let on = false;
  const factor = () => ({ id: "f1", factor_type: "totp", status: "verified", friendly_name: "Phone", created_at: "2026-12-27T10:00:00Z" });
  rec.list.mockImplementation(() => ok({ all: on ? [factor()] : [], totp: on ? [factor()] : [] })); rec.unenroll.mockImplementation(() => ok());
  rec.enroll.mockImplementation(() => ok({ id: "f1", type: "totp", totp: { qr_code: "data:x", secret: "KEY1", uri: "" } }));
  rec.verify.mockImplementation(async () => { on = true; return { data: null, error: { message: "Failed to fetch" } }; });
  await mount(<MfaCard />); await settle();
  await doing(() => { [...document.querySelectorAll("button")].find((b) => text(b).startsWith("Two-factor sign-in"))!.click(); }); await settle();
  await click("Add an authenticator app");
  const field = q<HTMLInputElement>('input[inputmode="numeric"]')!;
  await doing(() => { Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, "value")!.set!.call(field, "123456"); field.dispatchEvent(new Event("input", { bubbles: true })); }); await settle();
  if (!rec.verify.mock.calls.length) await doing(() => { field.form!.requestSubmit(); });
  await settle(40);
  expect(rec.verify).toHaveBeenCalledTimes(1);
  expect(text(document.body)).toContain("Two-factor sign-in is on.");
  expect(rec.refresh).toHaveBeenCalled();
});
