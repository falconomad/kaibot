// Where the two controls keep what they sent (lib/commandstate.ts has every rule): in the browser's or the phone's storage, so
// it outlives the page and a reload, and is shared by Safety and what stands in for it. And the page's own order of what it
// asked and sent, which a clock set back cannot change.
import { useEffect, useMemo, useRef, useState, useSyncExternalStore } from "react";
import type { Overview, Run } from "./api";
import { type Facts, type Hand, type Kind, type Mark, type Memory, NOTHING, NO_HAND, QUIET_MS, answered, ask, drawn, lift, look, noFinger, over, refused, settle, tap, touch } from "./commandstate";
import { labelNow, levelPlan, liveRun } from "./derive";
import { newKey } from "./newkey";
import { serverNow } from "./serverclock";
import { flattenState } from "./enginebeat";
import { forRun, keyUsed, runRefused } from "./runname";
import { NOT_SENT, refusedBy } from "./writes";
import { useRunProfile } from "../profiles/runs";

const PAGE = newKey(), STORE = "kb.sent";
let place = 0, /** this page's place when it last sent something */ sentAt = 0, flight: Kind | null = null, /** the main button that went last, and when */ left = { label: "", at: -Infinity };
const next = (): Mark => ({ page: PAGE, n: ++place });

// --- when an overview was asked for: the query library only knows when it landed
const reads = new Map<number, { from: number; n: number; done: number }>();
export async function noteRead<T>(run: number, read: () => Promise<T>): Promise<T> {
  const from = Date.now(), { n } = next(), answer = await read();
  if (n > (reads.get(run)?.n ?? 0)) reads.set(run, { from, n, done: Date.now() });
  return answer;
}
/** `landed`: the query's dataUpdatedAt. A read that was dropped does not count. */
const readOf = (run: number, landed: number) => { const r = reads.get(run); return r && landed && r.done <= landed ? r : { from: 0, n: 0 }; };

// --- what is remembered
const heard = new Set<() => void>();
const listen = (f: () => void) => { heard.add(f); return () => { heard.delete(f); }; };
const good = (x: Memory | null): x is Memory => !!x && Array.isArray(x.sales) && x.sales.every((s) => typeof s.key === "string" && typeof s.made === "number" && !!s.mark);
/** `text`: what the storage held when `now` was read, or when it refused to take it: then this page's own memory counts. */
let text: string | null = null, now: Memory = NOTHING;
const stored = () => { try { return localStorage.getItem(STORE); } catch { return text; } };
/** Read each time: another tab may have sent something. The same object until it changes. */
function read(): Memory {
  const t = stored();
  if (t === text) return now;
  text = t;
  try { const x = JSON.parse(t ?? "null") as Memory | null; now = good(x) ? x : NOTHING; } catch { now = NOTHING; }
  return now;
}
function put(m: Memory) {
  now = m;
  try { localStorage.setItem(STORE, JSON.stringify(m)); } catch { /* full or blocked: it lasts as long as this page */ }
  text = stored();
  heard.forEach((f) => f());
}
/** The last command that was queued from this page: the engine may still refuse it (lib/commandresult.ts). */
export interface Went { key: string; kind: Kind; at: number }
let went: Went | null = null;
const setWent = (w: Went | null) => { if (w === went) return; went = w; heard.forEach((f) => f()); };
/** The engine refused it: it is not held back for, or said to be under way. */
const engineSaidNo = (key: string) => put(over(read(), key));
const setFlight = (k: Kind | null) => { flight = k; heard.forEach((f) => f()); };

/** The server said no, or the device is offline: the command surely did not arrive. */
const surelyNot = (e: unknown) => (e as { message?: unknown } | null)?.message === NOT_SENT || refusedBy(e);
/** One command at a time. `call` gets the key (rule f) and the payload that names the run on the screen. True: it was answered; false: another one is on its way, so nothing was
 *  sent and nothing may close (#2097, 3). */
async function send(kind: Kind, facts: Facts, call: (key: string, payload: { expected_run?: number }) => Promise<unknown>): Promise<boolean> {
  if (flight) return false;
  const was = read(), { memory, key, run } = ask(was, { ...facts, now: Date.now(), mark: next() }, kind, newKey());
  sentAt = place;
  put(memory); setWent(null); setFlight(kind);
  try {
    await call(key, forRun(run));
    put(answered(read(), key, Date.now(), next())); setWent({ key, kind, at: Date.now() });
    return true;
  } catch (e) { if (surelyNot(e)) put(refused(read(), was, key)); if (runRefused(e)) put(over(read(), key, keyUsed(e))); throw e; } finally { setFlight(null); }
}

type RunNow = Pick<Run, "id" | "status"> | null;
type Read = Pick<Overview, "heartbeat" | "pending_commands" | "segments"> & { run?: { status: string } } | null;
const factsOf = (run: RunNow, overview: Read, landed: number, sending: Kind | null): Facts => ({ now: Date.now(), skew: serverNow() - Date.now(), mark: { page: PAGE, n: place }, run, sending, engine: overview ? flattenState(overview) : "none",
  overview: overview && { status: overview.run?.status ?? run?.status ?? "", pending: overview.pending_commands, landed, ...readOf(run?.id ?? 0, landed) } });

/** The run is "paused" by the last read, and a resume may have changed that (lib/commandstate.ts, rule g): for what stands
 *  beside the controls. The page draws itself again every few seconds. */
export function usePauseUnsure(run: RunNow, overview: Read, landed = 0): boolean {
  const kept = useSyncExternalStore(listen, read, () => NOTHING), of = (o: Read) => { const f = factsOf(run, o, landed, flight); return look(settle(kept, f), f).unsure; };
  // an overview of a shape nobody can read tells nothing: it must not take the frame of the page down
  try { return of(overview); } catch { return of(null); }
}

/** The list of runs and the one on the screen, for the frame of every page: the run in progress carries `unsure`, so that whatever
 *  is said of the pause (header, strip, Home, Settings) follows the controls. `overview`: of the run on the screen, whose
 *  label was written when it started: it names the level the run is at now (R8-APP-5). The other runs by their own `level` (R9-APP-2). */
export function useLiveRun(runs: Run[], run: Run | undefined, overview: Read | undefined, landed: number): [Run[], Run | undefined] {
  const live = liveRun(runs), unsure = usePauseUnsure(live ?? null, (live?.id === run?.id && overview) || null, landed);
  // whose rule it follows (the header reads the same answer): `standard` only once that is known
  const rp = useRunProfile(run?.kind === "paper" ? run.id : null).data, standard = rp !== undefined && rp?.profile?.kind !== "custom";
  const at = run && overview ? levelPlan(run, overview.segments).current : null, id = run?.id;
  return useMemo(() => {
    const mark = (r: Run) => { const label = labelNow(r, (r.id === id && at) || r.level); return (unsure && r.id === live?.id) || label !== r.label ? { ...r, ...(unsure && r.id === live?.id && { unsure }), label } : r; };
    const own = run && standard ? { ...run, standard } : run, all = runs.map(mark);
    return [all.some((r, i) => r !== runs[i]) ? all : runs, own && mark(own)];
  }, [runs, run, live, unsure, standard, at, id]);
}

/** The two controls on this screen. `run` and `overview` null: neither could be read. `landed`: when the overview did. */
export function useCommands(run: RunNow, overview: Read, landed = 0) {
  const kept = useSyncExternalStore(listen, read, () => NOTHING), sending = useSyncExternalStore(listen, () => flight, () => null), last = useSyncExternalStore(listen, () => went, () => null), [, again] = useState(0);
  const facts = factsOf(run, overview, landed, sending);
  const memory = settle(kept, facts), view = look(memory, facts), hand = useRef<Hand>(NO_HAND), says = useRef("");
  useEffect(() => { if (memory !== kept && read() === kept) put(memory); });
  // the page takes the place of what stood in for it, or the other way round: a finger on its way to the old words must not land
  // on other ones, so "Resume buying" gets its quiet second too. A pause that lands by mistake
  // changes nothing that cannot be taken back, so those words wait for nobody (#2097, 8)
  useEffect(() => {
    if (view.main.kind === "resume" && Date.now() - left.at < QUIET_MS) hand.current = { ...NO_HAND, main: { label: left.label, since: -Infinity } };
    return () => { left = { label: says.current, at: Date.now() }; };
  }, []); // eslint-disable-line react-hooks/exhaustive-deps -- the first words only
  useEffect(() => { says.current = view.main.label; const h = drawn(hand.current, view, { ...facts, now: Date.now() }), moved = h.changed !== hand.current.changed; hand.current = h; if (moved) again((n) => n + 1); });
  // the two minutes pass also while nothing new is read
  const ticking = !view.main.on || !!view.back || memory.sales.length > 0 || view.sale.state !== null;
  useEffect(() => {
    if (!ticking) return;
    const id = setInterval(() => again((n) => n + 1), 5_000);
    return () => clearInterval(id);
  }, [ticking]);
  const finger = (button: "main" | "back") => ({
    down: () => { hand.current = touch(hand.current, view, button, Date.now()); },
    up: () => { hand.current = lift(hand.current, Date.now()); },
    /** a key press has no finger */ key: () => { hand.current = noFinger(hand.current); },
    /** what this tap sends; null: nothing */ tap: () => { const kind = tap(hand.current, view, button, Date.now()); hand.current = noFinger(hand.current); return kind; },
  });
  return { view, changed: hand.current.changed, sending, /** the overview was asked for after this page's last command went out */ reread: (facts.overview?.n ?? 0) > sentAt, main: finger("main"), back: finger("back"), /** the last command that was queued, until `heard` */ went: last, heard: (key: string) => { if (went?.key === key) setWent(null); }, engineSaidNo, send: (kind: Kind, call: (key: string, payload: { expected_run?: number }) => Promise<unknown>) => send(kind, facts, call) };
}
