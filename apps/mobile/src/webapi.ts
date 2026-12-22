// The web's `lib/api` inside this app: the same function names on the signed-in client. Modules shared with the web
// import it without knowing (webResolver.js). STUB: frontend B fills it with every kb_* function the screens call.
import { KbError, isMissingFunction } from "@kaibot/shared/kbapi";
import { getClient } from "./supabase";

const kb = () => { const c = getClient(); if (!c) throw new Error("no client"); return c.kb; };
export const api = {
  runs: () => kb().runs(),
  overview: (run: number) => kb().overview(run),
  book: (run: number) => kb().book(run),
  equitySeries: (run: number) => kb().equitySeries(run),
  health: () => kb().health(),
  me: () => kb().me(),
};
/** A kb_* function an older server may not have yet: null then, as the web's own `optionalRpc`. */
export async function optionalRpc(fn: string, args: Record<string, unknown> = {}): Promise<unknown> {
  const c = getClient();
  if (!c) throw new Error("no client");
  const { data, error } = await c.rpc(fn, args);
  if (error) { if (isMissingFunction(error)) return null; throw new KbError(error.message, error.code); }
  return data;
}
