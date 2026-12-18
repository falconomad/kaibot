// @vitest-environment jsdom
// X7-2 (#1672): a reload of /register?code=<invite> after "Register" sent the e-mail must not spend the sign-in secret.
// The real auth-js (lockfile version) is driven through lib/supa.ts createClient with a recorded fetch.
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { createClient, detectsSignInReturn } from "./lib/supa";
import { codeFromUrl, inviteAddress } from "./pages/Register";

vi.mock("./lib/api", () => import("./pages/testkit-api"));

const URL_ = "https://p.supabase.co", KEY = "mock-key";
const VERIFIER = "sb-p-auth-token-code-verifier";
let calls: string[] = [];

beforeEach(() => {
  localStorage.clear(); calls = [];
  vi.stubGlobal("fetch", vi.fn(async (u: RequestInfo | URL) => {
    calls.push(String(u));
    return new Response(JSON.stringify({ error_code: "flow_state_not_found", msg: "invalid flow state" }), { status: 400, headers: { "content-type": "application/json" } });
  }));
});
afterEach(() => { vi.unstubAllGlobals(); window.history.replaceState(null, "", "/"); });

const load = async (path: string) => {
  window.history.replaceState(null, "", path);
  const c = createClient(URL_, KEY);
  await c.auth.initialize();
  return c;
};

describe("the invite page's ?code= is never a sign-in return", () => {
  it("a reload of /register?code=<invite> sends nothing to the token endpoint and keeps the sign-in secret", async () => {
    localStorage.setItem(VERIFIER, JSON.stringify("verifier-from-register"));
    await load("/register?code=AAAA-BBBB-CCCC-DDDD");
    expect(calls.filter((u) => u.includes("/token"))).toEqual([]);
    expect(localStorage.getItem(VERIFIER)).not.toBeNull();
  });

  it("the e-mailed link on / is still read as a sign-in return", async () => {
    localStorage.setItem(VERIFIER, JSON.stringify("verifier-from-register"));
    await load("/?from=signin&code=11111111-2222-3333-4444-555555555555");
    expect(calls.some((u) => u.includes("/token?grant_type=pkce"))).toBe(true);
  });

  it("only /register is excluded", () => {
    expect(detectsSignInReturn({ pathname: "/register" })).toBe(false);
    expect(detectsSignInReturn({ pathname: "/" })).toBe(true);
    expect(detectsSignInReturn({ pathname: "/settings" })).toBe(true);
  });

  it("the address keeps the invite as ?invite=; old ?code= links still work", () => {
    expect(codeFromUrl("?invite=AAAA-BBBB")).toBe("AAAA-BBBB");
    expect(codeFromUrl("?code=AAAA-BBBB")).toBe("AAAA-BBBB");
    expect(inviteAddress("?code=AAAA-BBBB")).toBe("/register?invite=AAAA-BBBB");
    expect(inviteAddress("?invite=AAAA-BBBB")).toBeNull();
  });
});
