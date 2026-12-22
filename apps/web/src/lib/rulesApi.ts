// The builder's data on the web: lib/rulesCore.ts (shared with the native app) on this client and localStorage.
import { rulesRpc } from "./rulesRpc";
import { makeRulesStore, type KeyValue } from "./rulesCore";

export { freezeError, isLocal, type Library } from "./rulesCore";
/** localStorage, or nothing in private mode or when it is full: a draft then stays on screen only. */
export const deviceStore: KeyValue = {
  get: (k) => { try { return localStorage.getItem(k); } catch { return null; } },
  set: (k, v) => { try { localStorage.setItem(k, v); } catch { /* private mode or full */ } },
};
export const { library, getRule, saveDraft, freeze, retire } = makeRulesStore(rulesRpc, deviceStore);
