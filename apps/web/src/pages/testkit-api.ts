// Stand-in for lib/api in the page state tests (#166): the real module builds a Supabase client from env at import time.
// Every RPC returns a promise that never settles, so a test can only see what it seeded into the query cache.
export { coerce } from "../lib/coerce";
export { fixInviteList } from "../lib/invites";

const never = () => new Promise<never>(() => {});
export const api = new Proxy({}, { get: (_t, k) => (k === "commandResult" ? async () => null : never) }) as typeof import("../lib/api").api;
/** An older server: the function is not in the database (null), as lib/api answers it. */
export const optionalRpc: typeof import("../lib/api").optionalRpc = async () => null;
export const supa = {
  auth: { signOut: never, signInWithOtp: never, getSession: never, onAuthStateChange: () => ({ data: { subscription: { unsubscribe() {} } } }),
    mfa: { listFactors: never, enroll: never, challengeAndVerify: never, unenroll: never, getAuthenticatorAssuranceLevel: never },
    refreshSession: never },
  rpc: never,
} as unknown as typeof import("../lib/api").supa;
