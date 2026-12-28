// Home's status rows as data, in order: a halt or breach, the engine off, a broken safety check of the multi-day book, a
// skipped decision, then the experiment (or the test phase when no experiment runs). Each is a fact in a few words and
// its explanation. No markup: the web (components/StatusRows.tsx) and the phone app draw the same facts.
import type { Overview, Run } from "./api";
import { type Book, bookChecks } from "./book";
import { TEST_PHASE, ruleName } from "./explain";
import { runEnd } from "./endline";
import { bookOneStock, booksCleared } from "./accountread";
import { type Experiment, engineDetail, experimentTag, experimentsFrom, multiDayFrom, parseRetired, retiredText } from "./experiment";
import { noDecisionText, reviewLine } from "./experimentwords";
import { money, timeBoth } from "./fmt";
import { LEVELS } from "./model";
import { serverNow } from "./serverclock";
import { CA_REASON, caNotes, onDay } from "./corpactions";
import { exitKinds } from "./engineevents";
import { type Late, dataLate, dayText, decisionAhead } from "./nextaction";
import { lateText } from "./nextdecision";
import { backOn, retiredRun } from "./retired";
import { type StopFacts, UNKNOWN_STOPS, holdingsLine, salesLine, stopFacts } from "./stopfacts";
import { NAME, REPO_DIR } from "../brand/brand";

export type StatusTone = "breach" | "warn" | "info" | "neutral" | "exp";
/** One part of an explanation: a paragraph (`a command` in back quotes), a list, a page of the app, an outside page, the
 *  damaged-journal steps, or the experiment's own sheet. */
export type Say = { p: string; muted?: boolean; small?: boolean; hint?: string } | { list: string[] } | { to: string; label: string } | { href: string; label: string }
  | { journal: StopFacts } | { experiment: Experiment; md?: ReturnType<typeof multiDayFrom> };
export type StatusIcon = "warn" | "cal" | "flask" | "moon" | "info";
export interface StatusFact { key: string; tone: StatusTone; icon?: StatusIcon; /** the sheet's */ title: string; /** the row's name; the sheet's title when it is the same */ head?: string; /** the row's second line */ text: string; /** muted, after the text */ more?: string; /** a second, smaller line */ review?: string;
  /** the phone's halt bar already says it on every page, so a phone does not show the row a second time */ dup?: boolean; body: Say[] }

/** True when the phone halt bar shows every item of the risk row (all of them are red kinds). */
export const allRed = (risk: { items: string[]; red?: string[] }) => risk.items.length > 0 && risk.items.every((t) => risk.red?.includes(t));

type LateEvents = Parameters<typeof dataLate>[1];
export interface HomeFactsInput { run: Run; overview: Overview; risk: { severity: "ok" | "warn" | "breach"; items: string[]; red?: string[] } | undefined;
  engineLive: boolean; book: Book | undefined;
  /** kb_health's events when a page already fetched them (a `multi_day_data_late` while the engine is not live) */
  events?: LateEvents;
  /** The header chip's state (lib/shellstate engineChip): off outside market hours is a calm row, not the warning. */
  engine?: { asleep: boolean; note: string; journal?: boolean; late?: boolean; text?: string; /** only stored figures are on screen and no answer has come yet */ checking?: boolean; /** this screen's own connection is lost: whether the engine runs is not known here */ lost?: boolean } }

/** "Experiment: failed the ten-year test" under the row's name "Experiment": "Failed the ten-year test · paper only". */
const expLine = (e: Experiment) => { const t = experimentTag(e).replace(/^Experiment\s*[:·]\s*/i, ""); return `${t.charAt(0).toUpperCase()}${t.slice(1)}${/paper only/i.test(t) ? "" : " · paper only"}`; };

export function homeFacts({ run, overview, risk, engineLive, engine, book, events }: HomeFactsInput): StatusFact[] {
  const active = run.kind === "paper" && ["scheduled", "running", "paused"].includes(run.status);
  const exps = experimentsFrom(engineDetail(overview.heartbeat)).filter((e) => e.experiment);
  const md = multiDayFrom(engineDetail(overview.heartbeat));
  const retired = md?.rules.find((r) => r.retired) ?? null;
  const checks = book && book.session ? bookChecks(book, exitKinds(md)) : null;
  // W-2 (third audit): what the holdings have at the broker, from the book's own stop state; never a fixed sentence
  const stops = stopFacts(run.kind === "paper" ? book : null, exitKinds(md), (md?.rules ?? []).filter((r) => !r.retired).map((r) => r.rule),
    runEnd(overview, run)?.pct ?? null, md?.raw);
  const unprotected = checks ? checks.missing : [];
  const offBooks = checks?.reconciled && !checks.reconciled.ok && !bookOneStock(checks.reconciled, engineDetail(overview.heartbeat)) // R16-APP-5
    && !booksCleared(checks.reconciled, overview.heartbeat.find((h) => h.process === "engine"), events, serverNow(), run.id); // R17-APP-1
  const safety: Say = { to: "/safety", label: "Safety" };
  const rows: StatusFact[] = [];
  if (risk && risk.severity !== "ok") {
    const red = risk.severity === "breach" || !!risk.red?.length;
    rows.push({ key: "risk", tone: red ? "breach" : "warn", dup: allRed(risk), title: red ? "Limit or safety halt in force" : "Heads up",
      text: risk.items[0] ?? (risk.severity === "breach" ? "A limit or safety halt is in force" : "Heads up"), more: risk.items.length > 1 ? `${risk.items.length - 1} more` : undefined,
      body: [{ list: risk.items }, { p: `${NAME} applies its limits by itself. ${holdingsLine(stops)}`, muted: true }, safety] });
  }
  if (active && engine?.journal)
    rows.push({ key: "off", tone: "breach", dup: true, title: "Stopped: its journal is damaged", text: engine.note, body: [{ journal: stops }, safety] });
  else if (active && !engineLive && engine?.lost) {  // R13-APP-1: not known here is not "off", and nobody is sent to the Mac
    const title = engine.text ?? "Connection lost", why = engine.note.replace(`${title}: `, "");
    rows.push({ key: "off", tone: "neutral", icon: "info", title, text: why.startsWith(NAME) ? why : `${why.charAt(0).toUpperCase()}${why.slice(1)}`, body: [
      { p: `${NAME} works on the Mac and does not need this device. The figures here are the last ones that arrived; they refresh by themselves as soon as an answer comes.` }] });
  } else if (active && !engineLive && engine?.checking) { /* the first answer says whether it runs */ }
  else if (active && !engineLive && engine?.asleep)
    rows.push({ key: "off", tone: "neutral", icon: "moon", title: `${NAME} is not running`, text: engine.note, body: [
      { p: "The market is closed, so nothing would trade now anyway. But the engine is meant to run day and night, so something stopped it: the Mac may be off or without a connection. It must run before the next open: look at the Mac before the US market opens (15:30 CET; 14:30 in the weeks when the US and Europe change their clocks on different dates)." },
      { p: `The stocks held overnight stay as they are. The multi-day rule sells only at a close${stops.prices ? "" : ", by its own list"}.`, muted: true }] });
  else if (active && !engineLive)
    rows.push({ key: "off", tone: "warn", title: engine?.late ? `${NAME} hasn't started` : `${NAME} is not running`, text: engine?.note || `${NAME} is not running · no new trades until it is back`, body: [
      { p: `${engine?.late ? "The Mac should have started the engine by now, and it has not checked in. The market is not open yet: start it before the open."
        : "The market is open, but nothing new trades until the engine runs again."} Start it on your Mac: open Terminal in the \`${REPO_DIR}\` folder and run \`./scripts/run_engine.sh\`.` },
      { p: `Stocks already held stay held. ${holdingsLine(stops, NAME)}`, muted: true }] });
  if (unprotected.length || offBooks)
    rows.push({ key: "book", tone: "breach", dup: true, title: "The multi-day book needs attention",
      text: unprotected.length ? `${unprotected.length} stock${unprotected.length === 1 ? " has" : "s have"} no safety stop` : `${NAME}'s books and the broker disagree`,
      body: [...(unprotected.length ? [{ p: `No safety stop at the broker for ${unprotected.join(", ")}. ${NAME} places it again.` }] : []),
        ...(offBooks ? [{ p: (engineDetail(overview.heartbeat) as { reconcile?: { ok?: unknown } } | null)?.reconcile?.ok === true
          ? `${NAME}'s books and the broker differed at the last close. ${NAME} compares them again at the next session start and stops new buys if they still differ.` : `${NAME}'s books and the broker disagree. Buying stops until the two match again.` }] : []), { to: "/positions", label: "Positions" }] });
  rows.push(...noDecisionFacts(md, engineLive ? null : events, stops));
  if (run.kind === "replay")
    rows.push({ key: "replay", tone: "neutral", icon: "info", title: "Replay, not live trading", text: "Played on past market data",
      body: [{ p: "This run was played on past market data with the Balanced rules and the shadow cost model." }] });
  else if (retired) {
    const r = parseRetired(retired.note ?? ""), none = retiredRun(md);
    rows.push({ key: "ended", tone: "warn", icon: "flask", title: ruleName(retired.rule), head: "Experiment ended", text: `${ruleName(retired.rule)} retired`,
      ...(none ? { more: `no run buys until you switch it back on${none.over ? ", then start a new one" : ""}` } : {}), body: [{ p: retiredText(ruleName(retired.rule), r.fellPct, r.session) }, ...(none ? backOn(none).map((p) => ({ p })) : []), ...(exps[0] ? [{ experiment: exps[0] }] : [])] });
  } else if (exps.length)
    // #1289: from 7 Berlin days before the experiment's end date, one line under its label (heartbeat ends_on)
    rows.push({ key: "exp", tone: "exp", icon: "flask", title: ruleName(exps[0].strategy), head: "Experiment", text: expLine(exps[0]), review: reviewLine(exps[0].endsOn, new Date()) ?? undefined, body: [{ experiment: exps[0], md }] });
  else if (run.kind === "paper")
    rows.push({ key: "phase", tone: "info", icon: "info", title: "Paper only", text: `${NAME} is testing its systems`, body: [{ p: TEST_PHASE.text }, { href: TEST_PHASE.url, label: TEST_PHASE.link }] });
  return rows;
}

/** R17-APP-2: Safety's row while no rule of the run in progress trades any more: why, and the line that brings the rule back. */
export function retiredFacts(md: ReturnType<typeof multiDayFrom>): StatusFact[] {
  const r = retiredRun(md);
  return r ? [{ key: "retired", tone: "warn", icon: "flask", title: "This run buys nothing", text: `${r.rule} is retired`, more: "needs you", body: [r.why, ...backOn(r)].map((p) => ({ p })) }] : [];
}

/** #645 (M12 3.11): the daily prices of a session missed their deadline (03:30 ET the night after it): the heartbeat's
 *  `multi_day.data_late`, or a `multi_day_data_late` event while the engine is not live. One amber row per session; it
 *  replaces the rule's own "no decision today: daily store not refreshed" row, which says the same (one row per
 *  cause). Home and Safety.
 *  Product, 16 Nov 2026: a skipped decision (the daily prices were not refreshed, or their check failed) is a fact the
 *  stakeholder sees without a tap: the rule's decision for that session did not happen.
 *  `stops`: what the holdings have at the broker (lib/stopfacts.ts); unknown says nothing about stop orders. */
export function noDecisionFacts(md: ReturnType<typeof multiDayFrom>, events?: LateEvents, stops: StopFacts = UNKNOWN_STOPS, now = serverNow()): StatusFact[] {
  const late = md ? dataLate(md.raw, events) : [];
  return [...caFacts(md, stops), ...late.slice(0, 1).map((l): StatusFact => l.held ? heldFact(l, stops, decisionAhead(md!.raw, now), ordersDue(md)) : ({ key: `late-${l.session}`, tone: "warn", icon: "cal", title: "Waiting for the daily prices", text: lateText(l), body: [
    { p: `${NAME} decides after a close from that day's prices. The prices for ${dayText(l.session)} were due by 03:30 ET and are not in yet, so the multi-day rule makes no new decision until they arrive. ${salesLine(stops)}` },
    { p: "At the Mac: run `./scripts/fetch_daily.sh` and see `logs/fetch_daily.log`.", muted: true }] })),
  ...(md?.rules ?? []).filter((r) => !r.retired && r.note && /^no decision today/i.test(r.note) && !(late.length > 0 && /daily store not refreshed|daily prices are held/i.test(r.note)))
    .map((r): StatusFact => ({ key: `nd-${r.rule}`, tone: "warn", icon: "cal", title: "No decision today", text: `${ruleName(r.rule)} skipped its decision`, body: [
      { p: noDecisionText(r.note!) },
      { p: `${ruleName(r.rule)} decides after a close and trades at the next close. This session's decision was skipped, so it bought and sold nothing new. ${holdingsLine(stops)}`, muted: true },
      { p: r.note!, muted: true, small: true, hint: "engine note" }] }))];
}

/** Audit 8, D8-2: the daily prices are in and wait for a person (more than 20 past values changed at once). The cure is
 *  the confirmation; fetching again ends the same way. */
/** W9-1: orders already decided on are still to go out. */
const ordersDue = (md: ReturnType<typeof multiDayFrom>) => Object.values((md?.raw as { rules?: Record<string, { standing?: { state?: unknown } | null } | null> } | undefined)?.rules ?? {}).some((r) => r?.standing?.state === "due");
const heldFact = (l: Late, stops: StopFacts, day: string | null, due: boolean): StatusFact => ({ key: `late-${l.session}`, tone: "warn", icon: "cal", title: "The daily prices are held for your check", text: lateText(l, day), body: [
  { p: `${NAME} decides after a close from that day's prices. The prices for ${dayText(l.session)} are in, but the price source changed many values it had given before. Until you have checked them, the multi-day rule makes no new decision.${due ? " What it has already decided still goes out." : ""} ${salesLine(stops)}` },
  { p: "At the Mac: every changed value is in `data/daily/revisions.csv`. If they are right, run `./scripts/fetch_daily.sh --confirm-revisions`. A running engine then fetches and decides by itself; otherwise run `./scripts/fetch_daily.sh` next." },
  ...(l.why ? [{ p: l.why, muted: true, small: true, hint: "engine note" }] : [])] });

/** #266: a held stock with a split, spin-off, merger or ticker change announced, and a session the list couldn't be
 *  read (no new buys then). Amber: something to know, not a halt. */
function caFacts(md: ReturnType<typeof multiDayFrom>, stops: StopFacts): StatusFact[] {
  const { held, unread } = caNotes(md?.raw);
  return [
    ...held.map((a): StatusFact => ({ key: `ca-${a.symbol}`, tone: "warn", title: `${a.symbol}: ${a.action} coming`, text: `${a.symbol}: ${a.action} on ${onDay(a.on)}`, body: [
      { p: `${a.symbol}, which ${NAME} holds, has a ${a.action} announced for ${onDay(a.on)}. The engine does not handle this yet, so check the holding before then.` },
      { p: `${CA_REASON} It keeps the stocks it already holds. ${holdingsLine(stops)}`, muted: true }, { p: a.line, muted: true, small: true, hint: "engine note" }] })),
    ...unread.slice(0, 1).map((u): StatusFact => ({ key: "ca-unread", tone: "warn", icon: "cal", title: "No new buys this session", text: "Corporate actions couldn't be read", body: [
      { p: `The list of announced corporate actions couldn't be read, so the multi-day rule buys nothing new this session. ${salesLine(stops)}` }, { p: u, muted: true, small: true, hint: "engine note" }] })),
  ];
}

export function newRunFact(next: Run, overview: Overview): StatusFact {
  const d = engineDetail(overview.heartbeat) as { next_open?: unknown } | null;
  const open = typeof d?.next_open === "string" && Number.isFinite(Date.parse(d.next_open)) ? d.next_open : null;
  const lv = next.level ? LEVELS[next.level].name : null;
  const when = next.status === "scheduled" ? (open ? `starts at the open, ${timeBoth(open)}` : "starts at the next open") : "running now";
  return { key: "new", tone: "info", icon: "info", title: "New run", text: `${money(next.amount_usd).replace(".00", "")}${lv ? ` · ${lv}` : ""} · ${when}`,
    body: [{ p: `A new paper run of ${money(next.amount_usd)}${lv ? ` at ${lv}` : ""} ${next.status === "scheduled" ? `is scheduled: it ${when}` : "is running"}. The figures below belong to the last run, which has ended.` }] };
}
