// R4-APP-1: who is here, after the server said "not the owner". It says so of the owner too when two-factor was turned on with
// another device: this session is from before and does not know of the factor. Its own file: only someone who is not let in
// as the owner needs it, so it is not in the first load.
import type { AuthError } from "@supabase/auth-js";
import { aalOf, needsCode } from "./mfa";
import type { Session } from "./supa";

/** The sign-in server's own no to this session (Supabase ends every other session when a factor is verified). Not one: a
 *  request that did not get through, a server that failed or was asked too often, or a session that another tab just renewed. */
const refused = (e: AuthError) => e.status === 400 || e.status === 401 || e.status === 403;

/** For anyone who is no member the session is renewed, once, before "Not your dashboard" may be said. With a verified factor
 *  in it the gate asks for the code. If the server no longer knows the session, `ended` signs out here: the way in is the
 *  sign-in form, then the code. In both cases this never answers (what the server says after that is asked anew). A renewal
 *  that did not get through is an error, never a "no". */
export async function meOrCode<T extends { member?: boolean } | null>(me: () => Promise<T>,
  renew: () => Promise<{ data: { session: Session | null }; error: AuthError | null }>, ended: () => Promise<unknown>): Promise<T> {
  const m = await me();
  if (m?.member) return m;
  const { data, error } = await renew();
  if (error && !refused(error)) throw error;
  if (error) await ended();
  if (error || needsCode(aalOf(data.session))) return new Promise<T>(() => undefined);
  // the renewed session may carry a code this device's token did not know of (the answer to the code was lost): ask again
  return aalOf(data.session).currentLevel === "aal2" ? me() : m;
}
