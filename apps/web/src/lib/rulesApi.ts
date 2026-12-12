// The builder's data (decision 25; #1341 #1342): the owner-checked kb_rule* storage functions, and until they are in
// the database, drafts kept on this device only (localStorage), said so on screen. Nothing here can spend a test or
// freeze a rule without the server: freezing writes the written test plan and the test-budget row, which only the
// server may do (decision 25 section 4: "the budget is enforced server-side, not only in the UI").
import { newKey } from "./intentkey";
import { api } from "./api";
import { budgetFrom, fieldsFrom, ruleFrom, type Budget, type RuleFields, type StoredRule } from "./rules";

export interface Library { storage: boolean; budget: Budget | null; ideasTested: number | null; rules: StoredRule[] }

const KEY = "kb.rules.drafts.v1";
const LOCAL = "local-";
export const isLocal = (id: string) => id.startsWith(LOCAL);

function readLocal(): StoredRule[] {
  try {
    const raw = JSON.parse(localStorage.getItem(KEY) ?? "[]") as unknown[];
    return (Array.isArray(raw) ? raw : []).flatMap((r) => { const x = ruleFrom(r); return x ? [{ ...x, local: true }] : []; });
  } catch { return []; }
}
function writeLocal(rules: StoredRule[]) {
  try {
    localStorage.setItem(KEY, JSON.stringify(rules.map((r) => ({ id: r.id, name: r.name, state: r.state, fields: r.fields, why: r.why,
      created_at: r.createdAt, updated_at: r.updatedAt, local: true }))));
  } catch { /* private mode or full: the draft stays on screen only */ }
}

/** R3: every rule, the budget and the number of ideas tested. Without the storage: the device's drafts, no budget. */
export async function library(): Promise<Library> {
  const raw = await api.rules();
  const local = readLocal();
  if (raw === null) return { storage: false, budget: null, ideasTested: null, rules: local };
  const o = (raw && typeof raw === "object" ? raw : {}) as Record<string, unknown>;
  const rules = (Array.isArray(o.rules) ? o.rules : []).flatMap((r) => { const x = ruleFrom(r); return x ? [x] : []; });
  const n = Number(o.ideas_tested);
  // drafts made on this device before the storage existed stay listed (marked) until saved again
  return { storage: true, budget: budgetFrom(o.budget), ideasTested: Number.isFinite(n) ? n : null, rules: [...rules, ...local] };
}

export async function getRule(id: string): Promise<StoredRule | null> {
  if (isLocal(id)) return readLocal().find((r) => r.id === id) ?? null;
  const raw = await api.rule(id);
  if (raw === null) return null;
  return ruleFrom((raw as { rule?: unknown })?.rule ?? raw);
}

/** Save a draft (the builder saves by itself). The server's when it is there; else this device. A local draft is moved
 *  to the server on its first save once the storage exists (and removed from the device). */
export async function saveDraft(id: string | null, name: string, fields: RuleFields, why: string, now = new Date()): Promise<StoredRule> {
  const wire = { universe: fields.universe, list_name: fields.list, signals: fields.signals, enter_n: fields.enterN, stay_m: fields.stayM,
    cadence: fields.cadence, weekday: fields.weekday, market_filter: fields.filter };
  const raw = await api.saveRule(id && !isLocal(id) ? id : null, name, wire, why);
  if (raw !== null) {
    const saved = ruleFrom((raw as { rule?: unknown })?.rule ?? raw);
    if (saved) {
      if (id && isLocal(id)) writeLocal(readLocal().filter((r) => r.id !== id));
      return saved;
    }
    throw new Error("The server's answer had no rule in it.");
  }
  const all = readLocal();
  const at = now.toISOString();
  const prev = id ? all.find((r) => r.id === id) : undefined;
  const rule: StoredRule = { id: prev?.id ?? `${LOCAL}${newKey()}`, name, state: "draft", fields: fieldsFrom(fields), why,
    createdAt: prev?.createdAt ?? at, updatedAt: at, frozenAt: null, ideaNo: null, experimentEnds: null, result: null, local: true };
  writeLocal([...all.filter((r) => r.id !== rule.id), rule]);
  return rule;
}

/** Freeze and submit one test. Null when the storage is not there (never frozen on the device). */
export async function freeze(id: string, idem: string): Promise<{ rule: StoredRule | null; budget: Budget | null } | null> {
  if (isLocal(id)) return null;
  const raw = await api.freezeRule(id, idem);
  if (raw === null) return null;
  const o = (raw && typeof raw === "object" ? raw : {}) as Record<string, unknown>;
  return { rule: ruleFrom(o.rule ?? o), budget: budgetFrom(o.budget) };
}

export async function retire(id: string): Promise<boolean> {
  if (isLocal(id)) {
    writeLocal(readLocal().map((r) => (r.id === id ? { ...r, state: "retired" as const } : r)));
    return true;
  }
  return (await api.retireRule(id)) !== null;
}

/** Delete a draft kept on this device (a server draft is retired instead). */
export function dropLocal(id: string) { writeLocal(readLocal().filter((r) => r.id !== id)); }
