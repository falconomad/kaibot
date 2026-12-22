// The rules' owner-only functions on the web's client (the calls themselves: lib/rulesRpcCore.ts, shared with the native
// app). Kept out of lib/api.ts on purpose: only the builder's pages (loaded on demand) import this, so it is not in the
// first load (size budget, #297).
import { optionalRpc as call, supa } from "./api";
import { makeRulesRpc } from "./rulesRpcCore";

export { drafterError, type DrafterError } from "./rulesRpcCore";
// The Edge Function rule-draft (PR #1505): the database cannot call the model, so the drafter is not an RPC.
export const rulesRpc = makeRulesRpc({ call, invoke: (fn, body) => supa.functions.invoke(fn, { body }) });
