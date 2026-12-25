// The rules of lib/commandstate.ts over random days: answers lost and late, reloads, the clock set back, another device, runs
// that end and start, storage that keeps nothing, fingers down, lifted and slid off, presses without a finger.
import { describe, expect, it } from "vitest";
import { type Command, type Facts, HOLD_MS, type Hand, type Kind, type Memory, NOTHING, NO_HAND, RETRY_MS, answered, ask, drawn, lift, look, noFinger, refused, settle, tap, touch } from "./commandstate";
import { pauseLine } from "./controlwords";
import { clock as slow } from "./fmt";
const said = new Map<string, string>(), clock = (iso: string) => { const k = iso.slice(0, 16), v = said.get(k) ?? slow(iso); said.set(k, v); return v; };

/** more days, or others: DAYS=20000 FROM=5000 */
const env = (globalThis as { process?: { env: Record<string, string | undefined> } }).process?.env ?? {}, DAYS = Number(env.DAYS ?? 500), FROM = Number(env.FROM ?? 1);
const rng = (seed: number) => () => { seed = (seed + 0x6d2b79f5) | 0; let t = Math.imul(seed ^ (seed >>> 15), 1 | seed); t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t; return ((t ^ (t >>> 14)) >>> 0) / 4294967296; };
const T0 = Date.parse("2026-12-23T10:00:00Z");
interface Try { kind: Kind; key: string; at: number; answered: number | null; refused: boolean; wish: string; real: number; /** the run it named */ run: number | null }

let doubts = 0;
/** One day: a server with its queue and engine, one device with its memory and its finger. */
function play(seed: number, steps: number) {
  const r = rng(seed), pick = <T,>(xs: readonly T[]) => xs[Math.floor(r() * xs.length)], chance = (p: number) => r() < p;
  let real = T0, off = 0, n = 0;
  const local = () => real + off;
  // the server
  let run = { id: 1, status: "running" };
  const seen = new Set<string>(); let queue: (Command & { key: string })[] = [];
  const arrive = (kind: string, key: string) => { if (!seen.has(key)) { seen.add(key); queue.push({ kind, key, ts: new Date(real).toISOString(), payload: {} }); } };
  const engine = () => { for (const c of queue) {
    if (chance(0.1)) continue; // it could not be applied
    if (c.kind === "pause" && run.status === "running") run = { ...run, status: "paused" };
    if (c.kind === "resume" && run.status === "paused") run = { ...run, status: "running" };
    if (c.kind === "flatten_and_stop") run = { ...run, status: "stopped" };
  } queue = []; };
  // the device
  let m: Memory = NOTHING, h: Hand = NO_HAND, list: { id: number; status: string } | null = { ...run };
  type Snap = { status: string; pending: Command[] };
  let page = "p0", order = 0, turned = false;
  const mark = () => ({ page, n: ++order });
  let sending: Kind | null = null;
  const at = { o: null as Facts["overview"], reading: null as { from: number; n: number; began: number; snap: Snap } | null };
  const tries: Try[] = [], log: string[] = [];
  let offSince: number | null = null;
  /** the reference for rules d and e: sales whose outcome this device has not been told */
  let open: { run: number | null; first: number; last: number; at: number | null; keys: string[]; /** by a clock that is always right */ real: number }[] = [];
  /** the reference for rule g: resumes that may still apply, and that no later read of the server has told of */
  let loose: { key: string; real: number; answered: boolean }[] = [];
  const facts = (): Facts => ({ now: local(), mark: { page, n: order }, skew: real - local(), run: list, overview: at.o, engine: at.o?.pending.some((p) => p.kind === "flatten_and_stop") ? "waiting" : "none", sending });
  const fail = (rule: string, more: unknown) => { throw new Error(`rule ${rule} broken, seed ${seed}: ${JSON.stringify(more)}\n${log.slice(-14).join("\n")}\nmemory ${JSON.stringify(m)}\nfacts ${JSON.stringify(facts())}`); };
  let told: ({ began: number } & Snap) | null = null;
  const LIVE = ["running", "paused"];
  /** what the last read of the server says about the sales nobody has heard of */
  const tells = (s: { real: number; answered: boolean }) => { const x = told as ({ began: number } & Snap) | null; return !!x && (s.answered ? x.began >= s.real : x.began - s.real > 60_000); };
  const hear = () => {
    const x = told as ({ began: number } & Snap) | null;
    if (x && list && x.status === list.status && !x.pending.some((p) => p.kind !== "flatten_and_stop")) loose = loose.filter((s) => !tells(s));
    if (!x || (list && LIVE.includes(list.status) && !LIVE.includes(x.status)) || x.pending.some((p) => p.kind === "flatten_and_stop")) return;
    open = open.filter((s) => !(s.at !== null ? x.began >= s.real : x.began - s.real > 60_000));
  };
  /** with a clock that was set back an older sale may still be remembered, and its time stands for both */
  const names = (note: string | null, first: number) => !!note && (turned || note.includes(clock(new Date(first).toISOString())));
  let version = 0, shown = "";
  const draw = (): ReturnType<typeof look> => { hear(); if (list && shown !== `${list.id}/${list.status}`) { shown = `${list.id}/${list.status}`; version++; } m = settle(m, facts()); const v = look(m, facts()); h = drawn(h, v, facts()); return v; };
  const send = (kind: Kind) => {
    mark(); const f = facts(), was: Memory = m, before = look(m, f), fresh = `k${++n}`, a = ask(m, f, kind, fresh);
    const old = tries.filter((t) => t.key === a.key), last = old.at(-1);
    // f: a key names one run for good; on a screen that shows a run it is that one, whatever was sent before (0110)
    if (last && last.run !== a.run) fail("f (one key, two runs)", { was: last.run, now: a.run });
    if (list && a.run !== list.id) fail("f (another run than the one shown)", { shown: list.id, named: a.run });
    // f: a used key only for the retry, without an answer, of the same wish; and such a retry within a minute keeps it
    if (last && (last.kind !== kind || old.some((t) => t.answered !== null) || tries.slice(tries.indexOf(old[0])).some((t) => t.kind !== kind && kind !== "flatten_and_stop" && t.kind !== "flatten_and_stop" && t.key !== a.key))) fail("f (an old key for a new wish)", { kind, key: a.key });
    if (last && (local() - old[0].at >= (kind === "flatten_and_stop" ? HOLD_MS : RETRY_MS) || local() < old[0].at)) fail("f (a key that is too old)", { kind, key: a.key });
    const prev = tries.filter((t) => (kind === "flatten_and_stop") === (t.kind === "flatten_and_stop")).at(-1);
    if (prev && prev.kind === kind && prev.answered === null && !prev.refused && prev.wish === `${version}/${!!list}/${off}` && local() - prev.at < RETRY_MS && list && a.key !== prev.key) fail("f (a retry with a new key)", { kind });
    if (kind === "flatten_and_stop") {
      // d: what the question said
      for (const s of open) if (!names(before.sale.note, s.first)) fail("d", { open, note: before.sale.note });
      if (open.length && !(list ? /This one is only for the run shown here: a run started since is not touched/ : /If a new run was started since, this ends that one/).test(before.sale.note!)) fail("d (new run)", before.sale.note);
      const same = open.find((s) => s.keys.includes(a.key)) ?? open.find((s) => s.run === (list?.id ?? null));
      if (same) { same.last = local(); same.at = null; same.real = real; same.keys.push(a.key); } else open.push({ run: list?.id ?? null, first: local(), last: local(), at: null, keys: [a.key], real });
    }
    const wasLoose = loose.map((s) => ({ ...s }));
    if (kind === "resume") { const s = loose.find((x) => x.key === a.key); if (s) s.real = real; else loose.push({ key: a.key, real, answered: false }); }
    m = a.memory; sending = kind; log.push(`  sends ${kind} ${a.key}`); draw();
    const t: Try = { kind, key: a.key, at: tries.find((x) => x.key === a.key)?.at ?? f.now, answered: null, refused: false, real, run: a.run, wish: `${version}/${!!list}/${off}` };
    tries.push(t);
    const how = pick(["answered", "answered", "lost", "arrived, no answer", "refused"] as const);
    if (how !== "lost" && how !== "refused") arrive(kind, a.key);
    if (how === "answered") { real += Math.floor(r() * 2_000); t.answered = local(); t.real = real; m = answered(m, a.key, local(), mark()); for (const s of loose) if (s.key === a.key) { s.answered = true; s.real = real; } for (const s of open) if (s.keys.includes(a.key)) { s.at = local(); s.last = local(); s.real = real; } }
    else if (how === "refused") { t.refused = true; m = refused(m, was, a.key); loose = wasLoose; open = open.filter((s) => { if (!s.keys.includes(a.key)) return true; const p = tries.filter((x) => s.keys.includes(x.key) && !x.refused).at(-1); if (!p) return false; s.at = p.answered; s.last = p.answered ?? p.at; s.real = p.real; return true; }); }
    else real += 20_000;
    sending = null; log.push(`  ${how}`); draw();
  };
  const read = (from: number, n: number, began: number, snap: Snap) => {
    at.o = { ...snap, landed: local(), from, n };
    told = { began, ...snap };
  };
  const snap = () => ({ status: run.status, pending: queue.map(({ key: _k, ...c }) => c) });
  for (let i = 0; i < steps; i++) {
    const e = pick(["wait", "wait", "wait", "long", "overview", "overview", "late", "land", "list", "nolist", "engine", "other", "reload", "back", "newrun", "tap", "tap", "tap", "tap", "hold", "slide", "press", "sell", "sell", "sell", "standin"] as const);
    real += 1;
    log.push(`${new Date(local()).toISOString().slice(11, 19)} ${e}`);
    if (e === "wait") real += Math.floor(r() * 30_000);
    else if (e === "long") real += Math.floor(r() * 6 * 3_600_000);
    else if (e === "overview") { const from = local(), k = mark().n, began = real; real += 200; read(from, k, began, snap()); }
    else if (e === "late") at.reading = { from: local(), n: mark().n, began: real, snap: snap() };
    else if (e === "land" && at.reading) { const x = at.reading; if (x.n >= (at.o?.n ?? 0)) read(x.from, x.n, x.began, x.snap); at.reading = null; }
    else if (e === "list") list = { ...run };
    else if (e === "nolist") list = null;
    else if (e === "engine") engine();
    else if (e === "other") arrive(pick(["pause", "resume", "flatten_and_stop"]), `other${++n}`);
    else if (e === "reload") { h = NO_HAND; at.o = null; told = null; at.reading = null; page = `p${i}`; order = 0; m = JSON.parse(JSON.stringify(m)) as Memory; }
    else if (e === "back") { off -= Math.floor(r() * 3_600_000); turned = true; }
    else if (e === "newrun" && run.status === "stopped") run = { id: run.id + 1, status: "running" };
    else if (["tap", "hold", "slide", "press"].includes(e)) {
      const b = pick(["main", "main", "back"] as const), shown = draw(), words = (b === "main" ? shown.main : shown.back)?.label ?? "";
      if (e === "press") h = noFinger(h); else h = touch(h, shown, b, local());
      if (e === "hold") { real += Math.floor(r() * 12_000); engine(); list = { ...run }; const from = local(); read(from, mark().n, real, snap()); }
      if (e === "slide") h = lift(h, local());
      else {
        draw(); if (e === "hold") real += Math.floor(r() * 3_000); // the finger stays a moment longer on the new words
        const now = draw(), says = (b === "main" ? now.main : now.back)?.label ?? ""; if (e !== "press") h = lift(h, local());
        const what = tap(h, now, b, local());
        h = noFinger(h);
        // a: only what the words said when the finger went down, and still say
        if (what && (words !== says || !new RegExp(what === "pause" ? "^(Pause buying|Stay paused)" : "^(Resume buying|Keep buying)").test(says))) fail("a", { what, words, says });
        if (what) send(what);
      }
    } else if (e === "sell") { const v = draw(); if (v.sale.on) send("flatten_and_stop"); }
    else if (e === "standin") { const was = list as { id: number; status: string } | null; list = null; const v = draw(); if (chance(0.5)) { if (v.main.on) { if (v.main.kind !== "pause") fail("a (the stand-in offers a resume)", v.main); send("pause"); } } else if (v.sale.on) send("flatten_and_stop"); list = was; }
    open = open.filter((s) => Math.abs(local() - (s.at ?? s.last)) < 24 * 3_600_000);
    const v = draw(), f = facts(), o = at.o;
    // b: held back for two minutes, or by the server's own list, read within two minutes, and then it can be taken back
    const listed = !!o && f.now - o.landed >= 0 && f.now - o.landed < HOLD_MS && o.pending.some((p) => p.kind === "pause" || p.kind === "resume");
    if (e === "back" || v.main.on || listed) offSince = null; else offSince ??= f.now;
    if (offSince !== null && f.now - offSince >= HOLD_MS) fail("b", { offSince });
    if (!v.main.on && list && !v.back?.on) fail("b (no way at all)", v);
    // c: only a sale of the last two minutes, this device's or one the server lists, holds the next one back
    const mine = tries.filter((t) => t.kind === "flatten_and_stop" && t.answered !== null);
    if (!v.sale.on && !mine.some((t) => f.now - t.answered! >= 0 && f.now - t.answered! < HOLD_MS) && !o?.pending.some((p) => p.kind === "flatten_and_stop" && real - Date.parse(p.ts) < HOLD_MS)) fail("c", v.sale);
    // d, e: exactly the sales nobody has heard of are remembered, and each is named
    for (const s of open) if (!m.sales.some((x) => s.keys.includes(x.key))) fail("e (forgotten too early)", { open });
    if (!turned && m.sales.length > open.length) fail("e (kept for nothing)", { open });
    for (const s of open) if (!names(v.sale.note, s.first)) fail("d", { open, note: v.sale.note });
    // g: never "paused" for certain while a resume may still apply, and "Stay paused" is there; and no doubt without a reason
    const fresh = !!o && f.now - o.landed >= 0 && f.now - o.landed < HOLD_MS, listedResume = !!o?.pending.some((p) => p.kind === "resume");
    if (list?.status === "paused") {
      const doubt = loose.some((s) => !(fresh && tells(s) && o!.status === list!.status)) || (!fresh && listedResume);
      if (doubt && !(v.unsure && v.back?.on && v.back.kind === "pause")) fail("g", { loose, v });
      if (!doubt && !turned && !listedResume && !loose.length && v.unsure) fail("g (doubt for nothing)", { v });
    } else if (v.unsure) fail("g (not paused)", v);
    doubts += v.unsure ? 1 : 0;
  }
  return tries;
}

describe("the rules hold over random days", () => {
  it(`${DAYS} days of 60 events`, () => {
    let sent = 0, sales = 0, resumes = 0;
    for (let seed = FROM; seed < FROM + DAYS; seed++) { const t = play(seed, 60); sent += t.length; sales += t.filter((x) => x.kind === "flatten_and_stop").length; resumes += t.filter((x) => x.kind === "resume").length; }
    expect(sent).toBeGreaterThan(DAYS * 3); expect(sales).toBeGreaterThan(DAYS); expect(resumes).toBeGreaterThan(DAYS / 10); expect(doubts).toBeGreaterThan(DAYS / 10);
  }, 600_000);
});

describe("the clock is set back", () => {
  const f = (now: number, sending: Kind | null = null): Facts => ({ now, mark: { page: "p", n: 1 }, skew: 0, run: { id: 1, status: "running" }, overview: null, sending });
  const at = (m: Memory, now: number) => { const s = settle(m, f(now)); return { m: s, v: look(s, f(now)) }; };
  it("a sale and a pause sent before it hold nothing back, then or when the clock comes past that time again; the sale is still named", () => {
    let m: Memory = NOTHING;
    for (const kind of ["pause", "flatten_and_stop"] as const) { const a = ask(m, f(T0), kind, kind); m = answered(a.memory, a.key, T0 + 500, { page: "p", n: 2 }); }
    expect(at(m, T0 + 60_000).v).toMatchObject({ main: { label: "Pause sent", on: false }, sale: { on: false } });
    const back = at(m, T0 - 3_600_000);
    expect(back.v).toMatchObject({ main: { label: "Pause buying", on: true }, sale: { on: true, again: true } });
    expect(back.v.sale.note).toContain("already sent at");
    expect(at(back.m, T0 + 60_000).v).toMatchObject({ main: { on: true }, sale: { on: true, again: true } });
    expect(ask(back.m, f(T0 + 60_000), "flatten_and_stop", "new").key).toBe("new");
  });
});

describe("the words of a sale just sent", () => {
  it("without an overview nothing has shown that kaibo runs, so the time has its condition; with one the page says it plainly", () => {
    const run = { id: 1, status: "running" }, mark = { page: "p", n: 1 };
    const f: Facts = { now: T0, mark, skew: 0, run, overview: null, sending: null };
    const a = ask(NOTHING, f, "flatten_and_stop", "k"), m = answered(a.memory, "k", T0 + 500, { page: "p", n: 2 });
    const now = T0 + 5_000, read = { status: "running", pending: [], landed: T0 + 400, from: T0 + 300, n: 1 };
    expect(look(m, { ...f, now }).sale.text).toMatch(/within about 10 seconds while it runs\.$/);
    expect(look(m, { ...f, now, overview: read }).sale.text).toMatch(/within about 10 seconds\.$/);
  });
});

describe("one key sent twice (#2097)", () => {
  const f = (now: number, over: Partial<Facts> = {}): Facts => ({ now, mark: { page: "p", n: 1 }, skew: 0, run: { id: 1, status: "running" }, overview: null, sending: null, ...over });
  const M = { page: "p", n: 2 };
  it("5: an answer to a retry says only that it was sent; the button is back two minutes after the first try, with a new key", () => {
    let m = ask(NOTHING, f(T0), "flatten_and_stop", "k").memory;
    const again = ask(m, f(T0 + 100_000), "flatten_and_stop", "k2"); expect(again.key).toBe("k");
    m = answered(again.memory, "k", T0 + 101_000, M);
    const v = look(m, f(T0 + 102_000)).sale;
    expect(v).toMatchObject({ on: false, state: "unknown" }); expect(v.text).toMatch(/^Sell everything was sent at .* What became of it could not be read yet\.$/);
    expect(look(m, f(T0 + HOLD_MS)).sale).toMatchObject({ on: true, again: true });
    expect(ask(m, f(T0 + HOLD_MS), "flatten_and_stop", "k3").key).toBe("k3");
    // the same for a pause
    let w = ask(NOTHING, f(T0), "pause", "p").memory; w = answered(ask(w, f(T0 + 50_000), "pause", "p2").memory, "p", T0 + 51_000, M);
    expect(look(w, f(T0 + 60_000)).main).toMatchObject({ label: "Pause sent", on: false }); expect(look(w, f(T0 + HOLD_MS)).main).toMatchObject({ label: "Pause buying", on: true });
  });
  it("6: two tabs send the same sale; one is refused, in either order: what the other sent is still known", () => {
    for (const kind of ["flatten_and_stop", "pause"] as const) {
      const a = ask(NOTHING, f(T0), kind, "k"), b = ask(a.memory, f(T0 + 50), kind, "k2"), knows = (m: Memory) => (kind === "pause" ? m.pause?.key : m.sales[0]?.key);
      expect(b.key).toBe("k");
      // the first tab is refused, then the second is answered
      const one = refused(b.memory, NOTHING, "k"); expect(knows(one)).toBe("k"); expect(knows(answered(one, "k", T0 + 900, M))).toBe("k");
      // the first is answered, then the second is refused
      const two = refused(answered(b.memory, "k", T0 + 900, M), a.memory, "k"); expect(knows(two)).toBe("k"); expect(kind === "pause" ? two.pause!.at : two.sales[0].at).toBe(T0 + 900);
      // both refused: nothing was sent, nothing is known
      expect(refused(refused(b.memory, NOTHING, "k"), a.memory, "k")).toEqual(NOTHING);
    }
  });
});

describe("a resume that may still apply (#2119)", () => {
  const P = (n: number) => ({ page: "p", n });
  const read = (at: number, n: number, over: Partial<NonNullable<Facts["overview"]>> = {}) => ({ status: "paused", pending: [] as Command[], landed: at + 200, from: at, n, ...over });
  const f = (now: number, n: number, over: Partial<Facts> = {}): Facts => ({ now, mark: P(n), skew: 0, run: { id: 1, status: "paused" }, overview: read(T0 - 1_000, 1), sending: null, ...over });
  const see = (m: Memory, x: Facts) => look(settle(m, x), x);
  const line = (m: Memory, x: Facts) => pauseLine({ paused: true, pending: see(m, x).pending, sentAt: null, appliedAt: null, zone: "Europe/Berlin" })!.text;
  const STAY = { kind: "pause", label: "Stay paused (take back the resume)", on: true };
  const sent = (n = 2) => ask(NOTHING, f(T0, n), "resume", "r").memory, taken = () => answered(sent(), "r", T0 + 500, P(3));

  it("answered, then silence: from two minutes to three days later it is not called paused, and Stay paused is there", () => {
    for (const ms of [130_000, 3_600_000, 3 * 86_400_000]) {
      const x = f(T0 + ms, 3);
      expect(see(taken(), x)).toMatchObject({ unsure: true, main: { label: "Resume buying", on: true }, back: STAY });
      expect(line(taken(), x)).toBe("Resume asked for 11:00 (05:00 ET) · not known yet if buying is paused or on");
    }
  });
  it("only listed by the server (another device sent it), then silence: the same", () => {
    const x = f(T0 + 130_000, 1, { overview: read(T0, 1, { pending: [{ kind: "resume", ts: new Date(T0).toISOString(), payload: {} }] }) });
    expect(see(NOTHING, x)).toMatchObject({ unsure: true, back: STAY }); expect(line(NOTHING, x)).toContain("not known yet");
  });
  it("its answer was lost: at once, and until an overview asked for after it could still arrive", () => {
    const m = sent();
    expect(see(m, f(T0 + 20_000, 2))).toMatchObject({ unsure: true, main: { label: "Resume buying", on: true }, back: STAY });
    expect(see(m, f(T0 + 31_000, 4, { overview: read(T0 + 30_000, 4) })).unsure).toBe(true);
    expect(see(m, f(T0 + 62_000, 4, { overview: read(T0 + 61_000, 4) }))).toMatchObject({ unsure: false, back: null });
  });
  it("a later read settles it for good; one asked for before it does not, whenever it lands", () => {
    const x = f(T0 + 11_000, 4, { overview: read(T0 + 10_000, 4) }), m = settle(taken(), x);
    expect(line(m, x)).toMatch(/^Paused/); expect(see(m, f(T0 + 3_600_000, 4)).unsure).toBe(false);
    expect(see(taken(), f(T0 + 130_000, 4, { overview: read(T0 - 100, 1, { landed: T0 + 129_000 }) })).unsure).toBe(true);
  });
  it("refused: certain, as before it was asked; an earlier one without an answer stays open", () => {
    const m = refused(sent(), NOTHING, "r"); expect(see(m, f(T0 + 1_000, 2))).toMatchObject({ unsure: false, back: null }); expect(line(m, f(T0 + 1_000, 2))).toMatch(/^Paused/);
    const b = ask(sent(), f(T0 + 70_000, 3), "resume", "r2"); expect(b.key).toBe("r2");
    expect(see(refused(b.memory, sent(), "r2"), f(T0 + 71_000, 3))).toMatchObject({ unsure: true, back: STAY });
  });
  it("Stay paused, and its answer is lost or it is refused: still not called paused, still within reach", () => {
    const x = f(T0 + 10_000, 4), b = ask(taken(), x, "pause", "p"), later = f(T0 + 200_000, 4);
    expect(see(b.memory, later)).toMatchObject({ unsure: true, back: STAY }); expect(line(b.memory, later)).toMatch(/^Pause asked for .* not known yet if buying is paused or on$/);
    const no = refused(b.memory, taken(), "p"); expect(see(no, later)).toMatchObject({ unsure: true, back: STAY }); expect(line(no, later)).toMatch(/^Resume asked for/);
  });
  it("the clock is set back an hour: a read asked for after a minute still settles it", () => {
    const back = T0 - 3_600_000, m = settle(sent(), f(back, 2)); expect(see(m, f(back, 2)).unsure).toBe(true);
    expect(see(m, f(back + 62_000, 4, { overview: read(back + 61_000, 4) })).unsure).toBe(false);
  });
});
