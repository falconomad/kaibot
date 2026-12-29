// A signed-in (or not) client for tests: auth-js's answers and the kb_* functions, both recorded.
import type { NativeClient } from "../supabase";

const b64 = (o: object) => Buffer.from(JSON.stringify(o)).toString("base64url");
export const token = (aal = "aal1") => `x.${b64({ aal })}.y`;
export const sessionOf = ({ id = "u1", aal = "aal1", factor = false }: { id?: string; aal?: string; factor?: boolean } = {}) => ({ access_token: token(aal), refresh_token: "r",
  user: { id, email: "someone@example.com", factors: factor ? [{ id: "f1", status: "verified", factor_type: "totp" }] : [] } }) as never;

type Rpc = Record<string, unknown | ((args?: Record<string, unknown>) => unknown)>;
/** `rpc`: what each kb_* function answers; an Error is the database's refusal; anything not named "does not exist". */
export function fakeClient({ session = null, stored = session, getError = null, rpc = {} }: { session?: unknown; stored?: unknown; getError?: unknown; rpc?: Rpc } = {}) {
  let now = session;
  const listeners = new Set<(e: string, s: unknown) => void>(), calls: { fn: string; args?: Record<string, unknown> }[] = [];
  const emit = (e: string, s: unknown) => { now = s; for (const f of [...listeners]) f(e, s); };
  const auth = {
    getSession: jest.fn(async () => ({ data: { session: now }, error: getError })),
    onAuthStateChange: jest.fn((f: (e: string, s: unknown) => void) => { listeners.add(f); return { data: { subscription: { unsubscribe: () => { listeners.delete(f); } } } }; }),
    signInWithOtp: jest.fn(async (_: unknown): Promise<{ error: unknown }> => ({ error: null })),
    verifyOtp: jest.fn(async (_: unknown): Promise<{ error: unknown }> => { emit("SIGNED_IN", sessionOf()); return { error: null }; }),
    exchangeCodeForSession: jest.fn(async (_: string): Promise<{ error: unknown }> => { emit("SIGNED_IN", sessionOf()); return { error: null }; }),
    /** the server's own copy of the session: what it knows of the account now (a test says what that is) */
    refreshSession: jest.fn(async (): Promise<{ data: { session: unknown }; error: unknown }> => { emit("TOKEN_REFRESHED", now); return { data: { session: now }, error: null }; }),
    signOut: jest.fn(async (_: unknown) => { emit("SIGNED_OUT", null); return { error: null }; }),
    mfa: {
      listFactors: jest.fn(async () => ({ data: { totp: [{ id: "f1" }] }, error: null })),
      challengeAndVerify: jest.fn(async (_: unknown): Promise<{ error: unknown }> => { emit("MFA_CHALLENGE_VERIFIED", sessionOf({ aal: "aal2", factor: true })); return { error: null }; }),
    },
  };
  const client = { auth, kb: {}, stored: jest.fn(async () => stored),
    rpc: jest.fn(async (fn: string, args?: Record<string, unknown>) => {
      calls.push({ fn, args });
      if (!(fn in rpc)) return { data: null, error: { code: "PGRST202", message: `Could not find the function public.${fn}` } };
      const a = rpc[fn], v = typeof a === "function" ? (a as (x?: unknown) => unknown)(args) : a;
      return v instanceof Error ? { data: null, error: v } : { data: v, error: null };
    }) };
  return { client: client as unknown as NativeClient, auth, calls, emit };
}
