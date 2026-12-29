// @vitest-environment jsdom
// Audit round 44: a key kept after a lost answer meets the same press later. The server here is kb_command, kb_new_run and
// kb_command_result in small: a key it has seen queues nothing new.
import { act, useState } from "react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { client, doing, mount, settle, unmount } from "./a11y/dom";
import { reconcileFrom, type ReconState } from "./lib/reconcile";
import { emptyOverview, paperRun } from "./pages/testkit";

const db = vi.hoisted(() => ({ queued: [] as { kind: string; idem: string; payload: unknown; done: boolean }[], runs: [] as object[], lose: false }));
const write = vi.hoisted(() => async (kind: string, idem: string, payload: unknown) => {
  if (!db.queued.some((q) => q.idem === idem)) db.queued.push({ kind, idem, payload, done: false });
  if (db.lose) { db.lose = false; throw new Error("No answer came within 20 seconds. The command may still have arrived: look at Safety before you try again."); }
  return { queued: true };
});
vi.mock("./lib/api", async () => {
  const kit = await import("./pages/testkit-api"), never = () => new Promise<never>(() => {});
  const api: Record<string, unknown> = { command: (kind: string, payload: unknown, idem: string) => write(kind, idem, payload), runs: async () => db.runs,
    commandResult: async (idem: string) => { const q = db.queued.find((x) => x.idem === idem); return q ? { state: q.done ? "done" : "waiting" } : null; },
    newRun: (amount: number, level: string, idem: string) => write("new_run", idem, { amount, level }) };
  return { ...kit, api: new Proxy({}, { get: (_t, k: string) => api[k] ?? never }) };
});
vi.mock("./profiles/rpc", async (orig) => ({ ...(await orig<object>()), profilesRpc: { list: async () => [], capabilities: async () => null, sideList: async () => [], runProfile: async () => null } }));
const { useLevelChange } = await import("./lib/useLevelChange"), { useProfileStart } = await import("./profiles/useStart"), { useReconcile } = await import("./lib/useReconcile");

const waiting = () => db.queued.filter((q) => !q.done).length, engine = () => { for (const q of db.queued) q.done = true; };
beforeEach(() => { db.queued = []; db.runs = []; db.lose = false; });
afterEach(async () => { await unmount(); });

it("a level asked again after another one is a new change (R44-WEB-1)", async () => {
  const run = paperRun({ level: "balanced" }); let x!: ReturnType<typeof useLevelChange>;
  const Use = () => { x = useLevelChange({ run, overview: emptyOverview(run), offline: false, onSent: () => {} }); return null; };
  await mount(<Use />, {}); await settle(20);
  const press = async (level: string) => { await doing(() => { x.cmd.mutate(level as never); }); await settle(40); const n = waiting(); engine(); return n; };
  db.lose = true;
  expect([await press("conservative"), await press("balanced"), await press("conservative")]).toEqual([1, 1, 1]);
});

it("the same press after a lost answer is one change", async () => {
  const run = paperRun({ level: "balanced" }); let x!: ReturnType<typeof useLevelChange>;
  const Use = () => { x = useLevelChange({ run, overview: emptyOverview(run), offline: false, onSent: () => {} }); return null; };
  await mount(<Use />, {}); await settle(20);
  db.lose = true;
  for (let i = 0; i < 2; i++) { await doing(() => { x.cmd.mutate("conservative" as never); }); await settle(40); }
  expect(db.queued).toHaveLength(1);
});

it("a difference the engine refused can be accepted again after a lost answer (R44-WEB-2)", async () => {
  const gap = { kind: "quantity", symbol: "NVDA", ledger: 20, broker: 18, offset: -2 };
  const at = (refused?: object) => reconcileFrom({ reconcile: { ok: false, ts: "2026-12-16T15:00:00Z", diffs: [gap], refused } })!;
  let r!: ReturnType<typeof useReconcile>, put!: (s: ReconState) => void;
  const Use = () => { const [s, set] = useState(at()); put = set; r = useReconcile(s, true, waiting() > 0); return null; };
  await mount(<Use />, {});
  const send = async () => { await act(async () => r.setReason("checked it")); await act(async () => r.tick(true)); await act(async () => r.send()); await settle(40); };
  db.lose = true; await send(); expect(waiting()).toBe(1);
  engine(); await act(async () => put(at({ ts: "2026-12-16T15:00:10Z", why: "nothing to accept" })));
  await send(); expect(waiting()).toBe(1);
});

it("a main run started again after its first start is over is a new run (R44-WEB-3)", async () => {
  let x!: ReturnType<typeof useProfileStart>;
  const Use = () => { x = useProfileStart(() => {}); return null; };
  await mount(<Use />, {}); await settle(60);
  const press = async () => { await doing(() => { x.start.mutate({ kind: "default", settings: {}, amount: 10000, role: "main" }); }); await settle(80); };
  db.lose = true; await press(); expect(waiting()).toBe(1);
  db.lose = true; await press(); expect(db.queued).toHaveLength(1); // it is still on its way: the same start
  engine(); await act(async () => { void client.invalidateQueries(); }); await settle(40);
  await press(); expect(waiting()).toBe(1);
});
