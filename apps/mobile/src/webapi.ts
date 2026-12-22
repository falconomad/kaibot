// The web's `lib/api` inside this app: the same function names on the signed-in client. Modules shared with the web
// import it without knowing (webResolver.js). STUB: frontend B fills it with every kb_* function the screens call.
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
