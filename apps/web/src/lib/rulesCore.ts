// The builder's data (decision 25; #1341 #1342), on any client and any device storage: the owner-only storage functions
// (migration 0073), and until they are in the database, drafts kept on this device only, said so on screen. Nothing here
// can spend a test or freeze a rule without the server: freezing writes the written test plan and the test-budget row,
// which only the server may do (decision 25 section 4). Pure: shared by the web (lib/rulesApi.ts) and the native app.
import { newKey } from "./intentkey";
import type { RulesRpc } from "./rulesRpcCore";
import { budgetFrom, fieldsFrom, menuFrom, ruleFrom, setMenu, toWire, type Budget, type RuleFields, type SignalOpt, type StoredRule } from "./rules";

/** A small string store on the device (the web: localStorage; the app: its own, read once at start). `get` answers null and
 *  `set` does nothing when the device keeps nothing (private mode, full). */
export interface KeyValue { get: (key: string) => string | null; set: (key: string, value: string) => void }

export interface Library {
  storage: boolean; budget: Budget | null; ideasTested: number | null; rules: StoredRule[];
  menu: SignalOpt[]; lists: { id: number; name: string; size: number }[];
}

const KEY = "kb.rules.drafts.v1";
const LOCAL = "local-";
export const isLocal = (id: string) => id.startsWith(LOCAL);

const obj = (v: unknown) => (v && typeof v === "object" && !Array.isArray(v) ? v as Record<string, unknown> : {});

/** The server's refusals of a freeze, in words (0073: KB409 changed since read, KB429 budget used up). */
export function freezeError(e: unknown): string {
  const x = e as { code?: string; message?: string };
  if (x?.code === "KB409") return "The rule or its list changed since you read it. Read it again, then freeze";
  if (x?.code === "KB429") return "No tests left this month";
  if (x?.code === "55000") return "This rule is no longer a draft";
  return x?.message ?? String(e);
}

/** Also what the web and the app call: `library`, `getRule`, `saveDraft`, `freeze`, `retire`. */
export type RulesStore = ReturnType<typeof makeRulesStore>;
export function makeRulesStore(rulesRpc: RulesRpc, kv: KeyValue) {
  function readLocal(): StoredRule[] {
    try {
      const raw = JSON.parse(kv.get(KEY) ?? "[]") as unknown[];
      return (Array.isArray(raw) ? raw : []).flatMap((r) => { const x = ruleFrom(r); return x ? [{ ...x, local: true }] : []; });
    } catch { return []; }
  }
  function writeLocal(rules: StoredRule[]) {
    try {
      kv.set(KEY, JSON.stringify(rules.map((r) => ({ id: r.id, name: r.name, state: r.state, fields: r.fields, why: r.why,
        created_at: r.createdAt, updated_at: r.updatedAt, local: true }))));
    } catch { /* private mode or full: the draft stays on screen only */ }
  }


  /** R3: every rule, the budget, the menu and the lists. Without the storage: the device's drafts, no budget. */
  async function library(): Promise<Library> {
    const raw = await rulesRpc.rules();
    const local = readLocal();
    if (raw === null) return { storage: false, budget: null, ideasTested: null, rules: local, menu: menuFrom(null), lists: [] };
    const o = obj(raw);
    const menu = menuFrom(obj(o.menu).signals);
    setMenu(menu);
    const rules = (Array.isArray(o.rules) ? o.rules : []).flatMap((r) => { const x = ruleFrom(r); return x ? [x] : []; });
    const lists = (Array.isArray(o.lists) ? o.lists : []).flatMap((l) => {
      const q = obj(l); const id = Number(q.id);
      return Number.isFinite(id) && typeof q.name === "string" ? [{ id, name: q.name, size: Number(q.size) || 0 }] : [];
    });
    // ideas are numbered per user: the highest number given so far is how many ideas were tested
    const ideasTested = rules.reduce((m, r) => Math.max(m, r.ideaNo ?? 0), 0);
    // drafts made on this device before the storage existed stay listed (marked) until saved again
    return { storage: true, budget: budgetFrom(o.budget), ideasTested, rules: [...rules, ...local], menu, lists };
  }

  async function getRule(id: string): Promise<StoredRule | null> {
    if (isLocal(id)) return readLocal().find((r) => r.id === id) ?? null;
    return ruleFrom(await rulesRpc.rule(id));
  }

  /** Save a draft (the builder saves by itself). The server's when it is there; else this device. A local draft moves
   *  to the server on its first save once the storage exists (and leaves the device). Saving a frozen rule's id makes a
   *  new draft on the server (0073), never an edit. */
  async function saveDraft(id: string | null, name: string, fields: RuleFields, why: string, now = new Date()): Promise<StoredRule> {
    const raw = await rulesRpc.saveRule(id && !isLocal(id) ? id : null, toWire(name, fields, why));
    if (raw !== null) {
      const saved = ruleFrom(raw);
      if (!saved) throw new Error("the server's answer had no rule in it");
      if (id && isLocal(id)) writeLocal(readLocal().filter((r) => r.id !== id));
      return saved;
    }
    const all = readLocal();
    const at = now.toISOString();
    const prev = id ? all.find((r) => r.id === id) : undefined;
    const rule: StoredRule = { id: prev?.id ?? `${LOCAL}${newKey()}`, name, state: "draft", fields: fieldsFrom(fields), why,
      createdAt: prev?.createdAt ?? at, updatedAt: at, frozenAt: null, ideaNo: null, experimentEnds: null, result: null,
      readback: null, planSha: null, blockedBy: [], canFreeze: false, planText: null, preregText: null, resultNote: null, local: true };
    writeLocal([...all.filter((r) => r.id !== rule.id), rule]);
    return rule;
  }

  /** Freeze and submit one test, with the hash of the plan the owner read. Null when the storage is not there. */
  async function freeze(id: string, planSha: string | null): Promise<{ rule: StoredRule | null; budget: Budget | null } | null> {
    if (isLocal(id) || !planSha) return null;
    const raw = await rulesRpc.freezeRule(id, planSha);
    if (raw === null) return null;
    const o = obj(raw);
    return { rule: ruleFrom(o.rule), budget: budgetFrom(o.budget) };
  }

  async function retire(id: string): Promise<boolean> {
    if (isLocal(id)) {
      writeLocal(readLocal().map((r) => (r.id === id ? { ...r, state: "retired" as const } : r)));
      return true;
    }
    return (await rulesRpc.retireRule(id)) !== null;
  }
  return { library, getRule, saveDraft, freeze, retire };
}
