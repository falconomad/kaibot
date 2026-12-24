// The e-mail's button brings the app back from the browser: the first request then dies in a connection the iPhone closed
// meanwhile (appu's phone, 23 Dec 2026). It is sent again before the auth library throws the link's secret away.
import { patient, steady } from "../patient";
import { createNativeClient } from "../supabase";

const PKCE = "https://x.supabase.co/auth/v1/token?grant_type=pkce", dead = () => new TypeError("Network request failed");
const user = { id: "u1", aud: "authenticated", app_metadata: {}, user_metadata: {}, created_at: "2026-01-01T00:00:00Z" };
const body = { access_token: "a.b.c", refresh_token: "r", token_type: "bearer", expires_in: 3600, expires_at: 4_000_000_000, user };
const real = globalThis.fetch;
afterEach(() => { globalThis.fetch = real; });

test("the library signs in with the same link although the first request died", async () => {
  const kept = new Map<string, string>([["sb-x-auth-token-code-verifier", JSON.stringify("secret-1")]]), sent: string[] = [];
  globalThis.fetch = (async (_u: unknown, init: RequestInit) => {
    sent.push(String(init.body));
    if (sent.length === 1) throw dead();
    return new Response(JSON.stringify(body), { status: 200, headers: { "Content-Type": "application/json" } });
  }) as never;
  const c = createNativeClient("https://x.supabase.co", "k", { getItem: async (k) => kept.get(k) ?? null, setItem: async (k, v) => { kept.set(k, v); }, removeItem: async (k) => { kept.delete(k); } });
  const { data, error } = await c.auth.exchangeCodeForSession("code-1");
  expect(error).toBeNull();
  expect(data.session?.user.id).toBe("u1");
  expect(sent.map((b) => JSON.parse(b))).toEqual(Array(2).fill({ auth_code: "code-1", code_verifier: "secret-1" }));
  await c.auth.stopAutoRefresh();
});
test("only the link's own requests, only without an answer, and not for ever", async () => {
  const send = jest.fn(async () => { throw dead(); }), go = steady(send as never, [1, 1]);
  await expect(go(PKCE)).rejects.toThrow("Network request failed");
  expect(send).toHaveBeenCalledTimes(3);
  await expect(go("https://x.supabase.co/auth/v1/verify", {})).rejects.toThrow();
  expect(send).toHaveBeenCalledTimes(6);
  // a new e-mail, a code's password sign-in or the renewal: asked once, as before
  for (const p of ["otp?redirect_to=x", "token?grant_type=refresh_token", "logout?scope=local"]) await expect(go(`https://x.supabase.co/auth/v1/${p}`)).rejects.toThrow();
  expect(send).toHaveBeenCalledTimes(9);
  const refused = jest.fn(async () => new Response("{}", { status: 500 }));
  expect((await steady(refused as never, [1])(PKCE)).status).toBe(500);
  expect(refused).toHaveBeenCalledTimes(1);
});
test("the 15 seconds stand for all tries together, and nothing goes out after them", async () => {
  const send = jest.fn(async () => { throw dead(); });
  await expect(patient(steady(send as never, [40, 40]), 20)(PKCE)).rejects.toThrow("no answer within");
  await new Promise((ok) => setTimeout(ok, 80));
  expect(send).toHaveBeenCalledTimes(1);
});
