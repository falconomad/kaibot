// A page three minutes after its last answer, with each reason for the silence. Read by both apps' tests (lostlink).
export const LOST_AT = "2026-12-16T17:31:00Z";
const LAST = Date.parse(LOST_AT) - 180_000, last = new Date(LAST).toISOString();
/** kb_health as it was then: a difference to accept, and the trade-halt list read. */
export const lostHealth = () => ({ now: last, events: [], halts: [], pending_commands: [], deadman: { armed: true, jobs: [], runs: [] }, heartbeat: [{ process: "engine", ts: last, detail: { state: "managing", trading_state: "reducing_only", entry_block: "reconcile_difference", entry_block_why: "ledger and broker differ (reconciliation)",
  halted: false, account_clean: true, lease: "held", halts: { state: "ok", last_known: "2026-12-16T17:20:00Z", last_read: "2026-12-16T17:20:00Z" },
  reconcile: { ok: false, checked: true, ts: "2026-12-16T17:20:00Z", diffs: [{ kind: "quantity", symbol: "AAA", offset: -1, ledger: 5, broker: 4 }] } } }] });
const off = { offline: true, dbDown: false, since: LAST }, silent = { offline: false, dbDown: true, since: LAST }, there = { offline: false, dbDown: false, since: null };
export const LINKS = [
  { name: "this device is offline", link: off, lost: true, rule: "Connection lost: a change can't be sent until it is back." },
  { name: "the database is silent", link: silent, lost: true, rule: "Connection lost: a change can't be sent until it is back." },
  { name: "the database answers with an error", link: { ...silent, answered: true }, lost: true, rule: "A change can't be sent now: kaibo's database answers with an error." },
  { name: "the connection is there and the engine is off", link: there, lost: false, rule: "kaibo is not running now; a change is picked up when it is back." },
];
const pending = [{ kind: "new_run", ts: last, payload: { amount_usd: 5000, level: "balanced" } }], beat = /more than 90 seconds old/, unseen = /can't see (?:that )?right now/;
export const STARTS = [
  { name: "a queued run, no connection", link: off, status: "running", pending, says: "This page can't see right now whether the engine is running or has picked it up.", never: beat },
  { name: "a queued run, the engine off", link: there, status: "running", pending, says: "It waits for the engine: its last heartbeat is more than 90 seconds old.", never: unseen },
  { name: "a scheduled run, no connection", link: silent, status: "scheduled", pending: [], says: "it starts once the market is open and the engine is running. This page can't see that right now.", never: beat },
  { name: "a scheduled run, the engine off", link: there, status: "scheduled", pending: [], says: "if the engine is running then (its last heartbeat is more than 90 seconds old)", never: unseen },
];
