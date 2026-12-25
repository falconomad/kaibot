// What the two controls say, allow and send (audit 8, W8-2, W8-7; two reviews of #2073). One pure module: no React, no
// clock, no storage. In goes what was sent and is remembered, what the server last said and when it was asked, where the
// finger went down, and the time; out come the words, whether a button works, what a tap sends and with which key, and
// what the question must say. Safety, what stands in for it and the phone app all draw from here.
//
// The rules it keeps whatever happens (commandstate.test.ts plays random days against them):
//  a  a tap sends what the words said when the finger went down, and only if they still say it: else nothing
//  b  a command that was sent holds its button back for two minutes at most; a time in the future counts as over
//  c  Sell everything can be sent again after two minutes at the latest
//  d  while it is not known what became of a sale, the question names it with its time, answered or not
//  e  a sale is forgotten only when a later answer of the server no longer has it, or after a day
//  f  a new wish has a new key; a retry of the same wish that got no answer keeps its key for a minute. A key always names the
//     same run (`ask`: `run`), and one that was refused because of the run is never used again (`over`)
//  g  while a resume may still apply, and no overview asked for after it says what happened, a paused run is not called paused for
//     certain, and it can be told to stay paused, however long the silence lasts (#2119)
import { NAME } from "../brand/brand";
import { clock } from "./fmt";
import { SENT_LABEL, STAY_PAUSED, lastPauseCommand, pauseControl } from "./pausewords";

export const HOLD_MS = 2 * 60_000, RETRY_MS = 60_000, QUIET_MS = 1_000, DAY_MS = 24 * 60 * 60_000;
/** A sale without an answer may still arrive for this long (lib/writes ANSWER_MS, and some room). */
const ON_ITS_WAY_MS = 60_000;
/** A finger that was never reported lifted is forgotten after this; one that was lifted, after LIFTED_MS. */
const FINGER_MS = 30_000, LIFTED_MS = 1_000;
const JUST_SENT_MS = 15_000;

export type PauseKind = "pause" | "resume";
export type Kind = PauseKind | "flatten_and_stop";
/** A place in the order of what one page did: a clock can be set back, this cannot. */
export interface Mark { page: string; n: number }
/** A sale whose outcome is not known. `first`: when it was first asked for; `answered`: the server took one of the tries. */
export interface Sale { run: number | null; first: number; answered: boolean; /** the key, and since when */ key: string; made: number;
  /** the last time it was sent, and when that was answered */ tried: number; at: number | null;
  /** how often it went out with this key and was not refused (another tab may have done it too); none: once */ tries?: number;
  /** the clock was set back behind it: its two minutes are over for good */ spent?: boolean; mark: Mark }
/** The last pause or resume. `status`: the run's state when it was asked; `done`: that state was seen to change, or a later
 *  answer of the server no longer has the command. */
export interface Wish { run: number | null; kind: PauseKind; key: string; made: number; at: number | null; status: string | null; done: boolean; tries?: number; mark: Mark }
/** The last resume, until an overview asked for after it shows no command waiting: it outlives its two minutes, and the pause
 *  that takes it back. `at`: when it was last sent or answered; `until`: without an answer it may still arrive up to then;
 *  `older`: the same of another one before it. Without its run: the doubt is kept for any run on the screen. */
export interface Open { key: string; at: number; until: number; older: number; mark: Mark }
export interface Memory { sales: Sale[]; pause: Wish | null; resume?: Open | null }
export const NOTHING: Memory = { sales: [], pause: null };

export interface Command { kind: string; ts: string; payload: Record<string, unknown> }
export interface Facts {
  now: number;
  /** the next place in this page's order */ mark: Mark;
  /** the server's clock minus this one's */ skew: number;
  /** the run on the screen, by the list of runs; null: none could be read */ run: { id: number; status: string } | null;
  /** the last overview; null: none. `landed` 0: when it came is not known. `from`, `n`: when it was asked for, by the clock and in
   *  this page's order; 0: not known */
  overview: { status: string; pending: readonly Command[]; landed: number; from: number; n: number } | null;
  /** what the engine is doing with a sale the overview lists (lib/startstate flattenState) */
  engine?: "none" | "sent" | "waiting" | "engine_off";
  /** the command on its way from this page */ sending: Kind | null;
}
/** The finger and the words it saw. */
export interface Hand {
  down: { button: "main" | "back"; label: string; ok: boolean; at: number; lifted: number | null } | null;
  main: { label: string; since: number }; back: { label: string; since: number };
  /** the run, its state, and when that was seen to change */ run: number | null; status: string | null; changed: number | null;
}
export const NO_HAND: Hand = { down: null, main: { label: "", since: -Infinity }, back: { label: "", since: -Infinity }, run: null, status: null, changed: null };

const LIVE = ["scheduled", "running", "paused"];
const within = (now: number, at: number, ms: number) => now - at >= 0 && now - at < ms;
const meets = (a: number | null, b: number | null) => a === null || b === null || a === b;
/** Sent twice with one key, the server takes only the first and answers both alike (#2097, 5): the first may be long done, and
 *  what became of it is not known. So an answer to a retry counts from when its key was new. */
const twice = (s: { tries?: number }) => (s.tries ?? 1) > 1;
const since = (s: { at: number | null; made: number; tries?: number }) => (s.at !== null && twice(s) ? s.made : s.at);
const lastTry = (s: Sale) => since(s) ?? s.made;

/** The overview, while it was read within two minutes: an old one must not hold a control back. */
const good = (f: Facts) => (f.overview && (!f.overview.landed || within(f.now, f.overview.landed, HOLD_MS)) ? f.overview : null);
const listOf = (f: Facts) => good(f)?.pending ?? [];
/** The run is over by the overview, and the list of runs does not say so yet. */
const behind = (f: Facts) => !!f.overview && !!f.run && LIVE.includes(f.run.status) && !LIVE.includes(f.overview.status);
const sellsIn = (list: readonly Command[]) => list.find((p) => p.kind === "flatten_and_stop");

/** Was the overview asked for after this? By the page's own order; for what another page (or this one before a reload) did,
 *  by the clock. */
const later = (f: Facts, s: { at: number | null; made: number; mark: Mark }) => { const o = f.overview; return !!o && o.n > 0 && (s.mark.page === f.mark.page ? o.n > s.mark.n : o.from > (s.at ?? s.made) && o.from <= f.now); };

/** An overview that was asked for after this resume could arrive: it says what became of it. */
const tells = (f: Facts, r: Open) => later(f, { ...r, made: r.at }) && f.overview!.from > Math.max(r.until, r.older) && f.overview!.from <= f.now;

/** What the server's later answers and the time settle. The same object when nothing changed. */
export function settle(m: Memory, f: Facts): Memory {
  const o = f.overview, id = f.run?.id ?? null;
  const gone = (s: Sale) => !!o && later(f, s) && (s.at !== null || o.from - s.tried > ON_ITS_WAY_MS) && !sellsIn(o.pending) && !behind(f) && f.sending !== "flatten_and_stop";
  let same = true;
  const sales = m.sales.filter((s) => Math.abs(f.now - (s.at ?? s.tried)) < DAY_MS && !gone(s))
    .map((s) => { if (s.spent || lastTry(s) <= f.now) return s; same = false; return { ...s, spent: true }; });
  let pause = m.pause;
  if (pause && !pause.done && meets(pause.run, id)) {
    const moved = !!f.run && pause.status !== null && pause.status !== f.run.status;
    const dropped = pause.at !== null && !!o && later(f, pause) && o.status === f.run?.status && !lastPauseCommand([...o.pending]);
    if (moved || dropped || (pause.at ?? pause.made) > f.now) pause = { ...pause, done: true };
    else if (pause.status === null && f.run) pause = { ...pause, status: f.run.status };
  }
  let resume = m.resume;
  if (resume) {
    const soon = f.now + ON_ITS_WAY_MS;
    if (tells(f, resume) && o!.status === f.run?.status && !lastPauseCommand([...o!.pending])) resume = null;
    // the clock was set back: its times must not lie ahead, or no overview would count for hours; those until now count no more
    else if (resume.at > f.now || resume.until > soon || resume.older > soon) resume = { ...resume, at: Math.min(resume.at, f.now), until: Math.min(resume.until, soon), older: Math.min(resume.older, soon), mark: f.mark };
  }
  return same && sales.length === m.sales.length && pause === m.pause && resume === m.resume ? m : { ...m, sales, pause, resume };
}

export interface View {
  main: { kind: PauseKind; label: string; on: boolean };
  /** takes back a pause or resume that waits, from its own place */
  back: { kind: PauseKind; label: string; on: boolean } | null;
  /** the pauses and resumes the engine has not applied, the one just sent among them (for the line under the button) */
  pending: Command[]; sentAt: number | null;
  /** the run was paused when it was last read, and a resume may have changed that since (rule g) */ unsure: boolean;
  sale: {
    /** it can be asked for */ on: boolean;
    /** the next one is another sale, not a retry */ again: boolean;
    /** null: none is known of */ state: "sent" | "waiting" | "engine_off" | "unknown" | null;
    /** what is said about one that was sent */ text: string | null;
    /** what the question says of those that were sent before */ note: string | null;
  };
}
const iso = (ms: number) => new Date(ms).toISOString();
const times = (list: Sale[]) => [...new Set(list.map((s) => clock(iso(s.first))))].join(" and ");

export function look(m: Memory, f: Facts): View {
  const id = f.run?.id ?? null, list = listOf(f), paused = f.run?.status === "paused", free = f.sending === null;
  // --- pause and resume
  const w = m.pause && meets(m.pause.run, id) ? m.pause : null;
  const waits = !!w && w.at !== null && !w.done && within(f.now, since(w)!, HOLD_MS) && (w.kind === "pause") !== paused && (!!f.run || w.kind === "pause");
  const mine: Command[] = waits && !lastPauseCommand([...list]) ? [{ kind: w.kind, ts: iso(w.at! + f.skew), payload: {} }] : [];
  const pending = [...list, ...mine], pc = pauseControl({ paused, pending });
  const waiting = pc.kind === "resume" ? "pause" as const : "resume" as const;
  const main = pc.takesBack ? { kind: waiting, label: SENT_LABEL[waiting], on: false } : { kind: pc.kind, label: pc.label, on: free };
  // rule g: a resume of this device, or one that the last overview listed before it grew old
  const r = m.resume, told = f.overview?.pending ?? [];
  const open = paused && !pc.takesBack && (r ? !(tells(f, r) && good(f) && f.overview!.status === f.run!.status) : !good(f) && told.some((p) => p.kind === "resume"));
  const last = !open ? null : lastPauseCommand([...told, ...(w?.kind === "pause" ? [{ kind: w.kind, ts: iso((w.at ?? w.made) + f.skew), payload: {} }] : r ? [{ kind: "resume", ts: iso(r.at + f.skew), payload: {} }] : [])]);
  // --- the sale: what this device sent, and one that only the server's list has
  const listed = f.overview ? sellsIn(f.overview.pending) : undefined, fresh = !!sellsIn(list);
  const known = m.sales.filter((s) => meets(s.run, id));
  if (listed && !known.length) { const at = Date.parse(listed.ts) - f.skew, t = at > f.now && at - f.now < 5_000 ? f.now : at; known.push({ run: id, first: t, answered: true, key: "", made: t, tried: t, at: t, mark: f.mark }); }
  const flying = f.sending === "flatten_and_stop", held = known.some((s) => !s.spent && s.at !== null && within(f.now, since(s)!, HOLD_MS));
  const newest = known.reduce<Sale | null>((a, s) => (!a || lastTry(s) >= lastTry(a) ? s : a), null);
  const again = !!newest && (newest.spent || !within(f.now, lastTry(newest), HOLD_MS));
  // the try that is on its way now is not "before"
  const before = [...known, ...m.sales.filter((s) => !known.includes(s))].filter((s) => !(flying && s.first === s.made && s.at === null));
  const said = before.filter((s) => meets(s.run, id)), took = said.filter((s) => s.answered);
  const state = fresh && f.engine && f.engine !== "none" ? f.engine : !said.length ? null
    : took.some((s) => !s.spent && !twice(s) && s.at !== null && (within(f.now, s.at, JUST_SENT_MS) || (behind(f) && within(f.now, s.at, HOLD_MS)))) ? "sent" as const : "unknown" as const;
  return {
    main, back: pc.takesBack && f.run ? { kind: pc.kind, label: pc.label, on: free } : open ? { kind: "pause", label: STAY_PAUSED, on: free } : null,
    pending: last ? [{ ...last, payload: { unsure: true } }] : pending, unsure: open || (paused && pc.takesBack),
    sentAt: w && w.at !== null && within(f.now, w.at, DAY_MS) && (waits || (w.kind === "pause" && paused)) ? w.at : null,
    sale: {
      on: free && !held, again, state,
      text: state === "sent" ? (good(f) ? SALE_TEXT.sent : SALE_TEXT.sent_unread) : state === "waiting" ? SALE_TEXT.waiting : state === "engine_off" ? SALE_TEXT.engine_off : state === null ? null
        : took.length ? `Sell everything was sent at ${times(took)}. What became of it could not be read yet.`
        : `Sell everything was sent at ${times(said)}, but no answer came. It may have arrived.`,
      note: !before.length ? null
        : `Sell everything was already sent at ${times(before)}${fresh ? " and is still waiting" : before.some((s) => s.answered) ? ", and what became of it is not known" : ", but no answer came: it may have arrived"}.${f.run ? " This one is only for the run shown here: a run started since is not touched." : " If a new run was started since, this ends that one."}`,
    },
  };
}
/** "Flatten and stop" between the click and the run's end (M9 1.2, #525): the engine keeps the command unapplied
 *  until every position is sold, so "waiting for the engine" would be wrong while the engine is online. */
// #1323: "Sell everything and end the run" in the owner's words (docs/design/content_guide.md); the command is the same
export const SALE_TEXT = {
  sent: `Sell everything is sent. ${NAME} picks it up within about 10 seconds.`,
  /** no overview read: nothing has shown that it runs (audit 8, W8-3) */ sent_unread: `Sell everything is sent. ${NAME} picks it up within about 10 seconds while it runs.`,
  waiting: "Sell everything is waiting: the sale is not complete yet, buys are blocked.",
  engine_off: `Sell everything waits for ${NAME}: it has not checked in for more than 90 seconds.`,
} as const;

// --- the finger
/** What is drawn now: when words change, the quiet moment begins. The same object when nothing changed. */
export function drawn(h: Hand, v: View, f: Facts): Hand {
  const mark = (was: Hand["main"], label: string) => (was.label === label ? was : { label, since: was.label === "" && was.since === -Infinity ? -Infinity : f.now });
  const main = mark(h.main, v.main.label), back = v.back ? mark(h.back, v.back.label) : h.back;
  const run = f.run?.id ?? h.run, status = f.run?.status ?? h.status;
  const changed = run !== h.run ? null : status !== h.status && (status === "paused" || h.status === "paused") ? f.now : h.changed;
  return main === h.main && back === h.back && run === h.run && status === h.status && changed === h.changed ? h : { ...h, main, back, run, status, changed };
}
const at = (v: View, b: "main" | "back") => (b === "main" ? v.main : v.back);
const quiet = (h: Hand, b: "main" | "back", label: string, now: number) => h[b].label !== label || within(now, h[b].since, QUIET_MS);
export function touch(h: Hand, v: View, button: "main" | "back", now: number): Hand {
  const b = at(v, button);
  return { ...h, down: { button, label: b?.label ?? "", ok: !!b?.on && !quiet(h, button, b.label, now), at: now, lifted: null } };
}
/** Lifted, slid off or taken away: a tap that belongs to it follows at once, or never. */
export const lift = (h: Hand, now: number): Hand => (h.down && h.down.lifted === null ? { ...h, down: { ...h.down, lifted: now } } : h);
/** A key or a screen reader has no finger. */
export const noFinger = (h: Hand): Hand => (h.down ? { ...h, down: null } : h);
/** Rule a. What the tap sends, or null. */
export function tap(h: Hand, v: View, button: "main" | "back", now: number): PauseKind | null {
  const b = at(v, button), d = h.down;
  if (!b?.on || quiet(h, button, b.label, now)) return null;
  if (d && (d.lifted === null ? within(now, d.at, FINGER_MS) : within(now, d.lifted, LIFTED_MS))) return d.ok && d.button === button && d.label === b.label ? b.kind : null;
  return b.kind;
}

// --- sending
const opened = (m: Memory, f: Facts, key: string): Open => { const r = m.resume;
  return { key, at: f.now, until: f.now + ON_ITS_WAY_MS, older: !r ? 0 : r.key === key ? r.older : Math.max(r.until, r.older), mark: f.mark }; };
/** Known on a screen that has no run now, or the very same run: the retry then carries the name its key went out with. A key
 *  that went out without a name is not taken up by a screen that has one: the server would refuse it. */
const named = (was: number | null, run: number | null) => run === null || was === run;
/** Before a command goes out: what to remember, its key (rule f) and the run it names (null: none). `fresh`: a key nobody has used. */
export function ask(m: Memory, f: Facts, kind: Kind, fresh: string): { memory: Memory; key: string; run: number | null } {
  const run = f.run?.id ?? null;
  if (kind !== "flatten_and_stop") {
    const w = m.pause, status = f.run?.status ?? null;
    if (w && w.kind === kind && w.at === null && !w.done && named(w.run, run) && within(f.now, w.made, RETRY_MS) && (status === null || w.status === null || status === w.status)) return { memory: { ...m, pause: { ...w, tries: (w.tries ?? 1) + 1 }, resume: kind === "resume" ? opened(m, f, w.key) : m.resume }, key: w.key, run: w.run };
    return { memory: { ...m, pause: { run, kind, key: fresh, made: f.now, at: null, status, done: false, mark: f.mark }, resume: kind === "resume" ? opened(m, f, fresh) : m.resume }, key: fresh, run };
  }
  const retry = m.sales.filter((s) => named(s.run, run) && s.at === null && !s.spent && within(f.now, s.made, HOLD_MS)).at(-1);
  if (retry) return { memory: { ...m, sales: m.sales.map((s) => (s === retry ? { ...s, tried: f.now, tries: (s.tries ?? 1) + 1, mark: f.mark } : s)) }, key: retry.key, run: retry.run };
  // another try of the same sale keeps the time of the first, until it is known what became of it
  const same = m.sales.find((s) => s.run === run);
  const next: Sale = { run, first: same && same.first <= f.now ? same.first : f.now, answered: same?.answered ?? false, key: fresh, made: f.now, tried: f.now, at: null, mark: f.mark };
  return { memory: { ...m, sales: [...m.sales.filter((s) => s !== same), next] }, key: fresh, run };
}
export const answered = (m: Memory, key: string, now: number, mark: Mark): Memory => ({
  sales: m.sales.map((s) => (s.key === key ? { ...s, at: now, answered: true, mark } : s)),
  pause: m.pause?.key === key ? { ...m.pause, at: now, mark } : m.pause,
  resume: m.resume?.key === key ? { ...m.resume, at: now, until: 0, mark } : m.resume,
});
/** This try surely did not arrive (offline, or the server said no). With another try of the same key, from this page or another
 *  tab, what is known of that one stays (#2097, 6); else it is as before it was asked. */
export function refused(m: Memory, was: Memory, key: string): Memory {
  // nobody else touched it since: exactly as it was
  const less = <T extends { key: string; at: number | null; tries?: number }>(x: T, old: T | null | undefined): T =>
    (old?.key === key && x.at === null && x.tries === (old.tries ?? 1) + 1 ? old : { ...x, tries: (x.tries ?? 1) - 1 });
  // the same sale's earlier try has another key; it was replaced by this one
  const before = was.sales.filter((s) => s.key !== key && !m.sales.some((x) => x.key === s.key));
  const p = m.pause, again = p?.key === key && twice(p);
  return {
    // another tab's try with this key may have arrived; else the one before it is as open as it was
    resume: m.resume?.key !== key || (again && less(p, was.pause) !== was.pause) ? m.resume : again ? was.resume : was.resume?.key !== key ? was.resume : m.resume.older ? { ...m.resume, until: 0 } : null,
    sales: [...m.sales.flatMap((s) => (s.key !== key ? [s] : twice(s) ? [less(s, was.sales.find((x) => x.key === key))] : s.first !== s.made && !before.length ? [s] : [])), ...(m.sales.some((s) => s.key === key && twice(s)) ? [] : before)],
    // the wish in between ends the one before it: an unanswered one is not taken up again with its old key
    pause: p?.key !== key ? p : again ? less(p, was.pause) : was.pause && was.pause.key !== key && was.pause.at !== null ? was.pause : null,
  };
}
/** The server or the engine refused this command because of its run: nothing of it was done, and its key is never used again.
 *  What is known of an earlier try stays: one with another key, or (`unsure`) one that may have gone out with this one. */
export function over(m: Memory, key: string, unsure = false): Memory {
  return {
    sales: m.sales.flatMap((s) => (s.key !== key ? [s] : unsure || s.first !== s.made ? [{ ...s, at: null, spent: true }] : [])),
    pause: m.pause?.key === key ? null : m.pause,
    resume: m.resume?.key !== key || unsure ? m.resume : m.resume.older ? { ...m.resume, until: 0 } : null,
  };
}
