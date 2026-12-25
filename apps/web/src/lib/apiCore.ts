// Every kb_* function the dashboard calls, on any client that can call an RPC: the web's `api` (lib/api.ts, Vite's
// client) and the phone app's (apps/mobile/src/webapi.ts, its own signed-in client) are both made here, so a command or
// an answer is asked for with the same name, arguments and fix-ups on both. No client, no env, no DOM. The answers that
// come from the web's own server (/api/marks, /api/extended, /api/summary, /api/check-ticker) stay in lib/api.ts.
import type { Attribution, CommandKind, Evidence, GateResp, Health, InviteCheck, InviteList, InviteMade, InviteRevoked, Level, CommandResult, LlmBudget, Me, NotifyStatus, NotifySubscribe, Overview,
  Report, Room, RoomAB, Run, TapeItem, Trade, TradeDetail } from "./api";
import { parseBook, parseSeries } from "./book";
import { coerce } from "./coerce";
import type { Chapter, ConfigBody, ConfigResp } from "./config";
import type { DeadmanState } from "./deadman";
import { newKey } from "./newkey";
import { isRunId, unreadableRun, type Replaces } from "./runname";
import { noteServerTime } from "./serverclock";
import type { TickerCheck, TickerLists } from "./tickers";
import { WRITES, readInTime, sendNow } from "./writes";
// lib/history.ts and lib/invites.ts are read only by pages loaded on demand (My lists, Settings): their parsers are
// fetched with the answer, not in the first load (size budget, #297).
const history = () => import("./history");

/** What a PostgREST client's `rpc` answers. */
export type RpcCall = (fn: string, args?: Record<string, unknown>) => PromiseLike<{ data: unknown; error: { message: string; code?: string; hint?: string | null } | null }>;

const numValues = (o: Record<string, unknown> | null | undefined) =>
  Object.fromEntries(Object.entries(o ?? {}).map(([k, v]) => [k, Number(v)]));

/** An RPC that may not be in production yet: a missing function is "not yet" (null), any other error stays an error. */
export async function optional<T>(call: () => Promise<T>): Promise<T | null> {
  try { return await call(); } catch (e) {
    const x = e as { code?: string; message?: string };
    if (x?.code === "PGRST202" || x?.code === "42883" || /could not find the function|function .* does not exist/i.test(String(x?.message ?? ""))) return null;
    throw e;
  }
}

// Postgres numerics arrive as strings; coerce the fields we do maths on.
const num = (v: unknown) => (v === null || v === undefined ? null : Number(v));
/** A number the RPC may not send yet (an older migration): null unless it is a finite number. */
const optNum = (v: unknown) => { const n = v === null || v === undefined || v === "" ? NaN : Number(v); return Number.isFinite(n) ? n : null; };
function fixTrade(t: Trade): Trade {
  return { ...t, qty: Number(t.qty), entry_px: Number(t.entry_px), exit_px: num(t.exit_px), stop_px: num(t.stop_px),
    target_px: num(t.target_px), risk_usd: num(t.risk_usd), pnl_usd: num(t.pnl_usd) };
}
function fixRun(r: Run): Run { return { ...r, amount_usd: Number(r.amount_usd), peak_equity: num(r.peak_equity) }; }

/** Who the signed-in account is (kb_me), after repairing a missing profile (0046's kb_profile_repair, #635): an invited
 * member whose profile was not made at confirmation would otherwise see "Not your dashboard". The repair is asked only
 * for an account that is neither owner, member nor helper; it makes the profile only for a confirmed account with an
 * invite it redeemed. Before 0046 (or if the repair fails) the first answer stands. */
export async function meRepaired(me: () => Promise<Me | null>, repair: () => Promise<boolean | null>): Promise<Me | null> {
  const first = await me();
  if (!first || first.owner || first.member || first.helper) return first;
  let made: boolean | null = null;
  try { made = await repair(); } catch { return first; }
  return made ? (await me()) ?? first : first;
}
/** The RPC itself: an error keeps Postgres' or PostgREST's code and hint. */
export const rpcOn = (call: RpcCall) => async <T,>(fn: string, args?: Record<string, unknown>): Promise<T> => {
  const { data, error } = await (WRITES.test(fn) ? sendNow(() => call(fn, args)) : readInTime(() => call(fn, args)));
  if (error) throw Object.assign(new Error(error.message), { code: error.code, hint: error.hint });
  return data as T;
};

export const makeApi = (call: RpcCall) => {
  const rpc = rpcOn(call);
  return {
    claimOwner: () => rpc<boolean>("kb_claim_owner"),
    // 0045's invites. Each is null while the migration is not applied (the pages then keep the old behaviour and say so).
    me: () => optional(() => rpc<Me>("kb_me")),
    /** kb_me, and a missing profile made first if this account is owed one (0046; see meRepaired). */
    meAtSignIn: () => meRepaired(() => optional(() => rpc<Me>("kb_me")),
      () => optional(() => rpc<boolean>("kb_profile_repair"))),
    inviteCreate: (email: string) => optional(() => rpc<InviteMade>("kb_invite_create", { p_email: email })),
    inviteCheck: (code: string, email?: string) =>
      optional(() => rpc<InviteCheck>("kb_invite_check", { p_code: code, p_email: email ?? null })),
    inviteList: async () => {
      const raw = await optional(() => rpc<InviteList>("kb_invite_list"));
      return (await import("./invites")).fixInviteList(raw);
    },
    /** 0046 (#635): null while the migration is not applied. */
    inviteRevoke: (id: number) => optional(() => rpc<InviteRevoked>("kb_invite_revoke", { p_id: id })),
    // Push notifications (migration 0074, #1233). Each is null until the migration is applied.
    notifyStatus: async (endpoint?: string | null) => {
      const s = await optional(() => rpc<Partial<NotifyStatus> | null>("kb_notify_status", { p_endpoint: endpoint ?? null }));
      if (!s || typeof s !== "object") return null;
      return { vapid_public: typeof s.vapid_public === "string" && s.vapid_public ? s.vapid_public : null, dry_run: s.dry_run === true,
        sender_seen: s.sender_seen ?? null, devices: Array.isArray(s.devices) ? s.devices : [], recent: Array.isArray(s.recent) ? s.recent : [] } as NotifyStatus;
    },
    notifySubscribe: (s: NotifySubscribe) => optional(() => rpc<{ ok: boolean }>("kb_notify_subscribe", {
      p_channel: s.channel, p_endpoint: s.endpoint, p_p256dh: s.p256dh, p_auth: s.auth, p_device: s.device, p_categories: s.categories,
      p_quiet_from: s.quietFrom, p_quiet_until: s.quietUntil, p_tz: s.tz })),
    notifyUnsubscribe: (endpoint: string) => optional(() => rpc<{ ok: boolean }>("kb_notify_unsubscribe", { p_endpoint: endpoint })),
    notifyTest: (endpoint: string | null) => optional(() => rpc<{ ok: boolean; devices: number }>("kb_notify_test", { p_endpoint: endpoint })),
    runs: async () => (await rpc<Run[]>("kb_runs")).map(fixRun),
    overview: async (run: number) => {
      const o = await rpc<Overview>("kb_overview", { p_run: run });
      const ledger = o.ledger ? { ...o.ledger, cash: Number(o.ledger.cash), equity_venue: Number(o.ledger.equity_venue),
        equity_shadow: Number(o.ledger.equity_shadow) } : null;
      return { ...o, ledger, run: fixRun(o.run), daily: o.daily.map((d) => ({ ...d, pnl: Number(d.pnl), pnl_venue: Number(d.pnl_venue),
        pnl_shadow: Number(d.pnl_shadow), spy_ret: num(d.spy_ret) })) };
    },
    trades: async (run: number, limit = 50, offset = 0) => {
      const r = await rpc<{ total: number; rows: Trade[] }>("kb_trades", { p_run: run, p_limit: limit, p_offset: offset });
      return { total: r.total, rows: r.rows.map(fixTrade) };
    },
    trade: async (id: number) => {
      const r = await rpc<TradeDetail | null>("kb_trade", { p_id: id });
      return r ? { ...r, trade: fixTrade(r.trade), run: fixRun(r.run), room: r.room ? coerce(r.room) : null } : null;
    },
    /** W4-09 (#1189): `idem` is the intent's key (lib/intentkey.ts): a retry or a second click of one intent sends the
     *  same key, so kb_command queues it once.
     *  Pause, resume, "Sell everything" and the level change name the run on the screen (`expected_run`, lib/runname
     *  forRun). Pause and the sale also go without a name, where no run could be read; the other two never do. */
    command: async (kind: CommandKind, payload: Record<string, unknown> = {}, idem: string = newKey()) => {
      if ((kind === "resume" || kind === "set_level") && !isRunId(payload.expected_run)) throw unreadableRun();
      return rpc<{ queued: boolean }>("kb_command", { p_kind: kind, p_idem: idem, p_payload: payload });
    },
    /** 0110: what became of the command with this key; null while the function is not in the database. */
    commandResult: (idem: string) => optional(() => rpc<CommandResult>("kb_command_result", { p_idem: idem })),
    evidence: async (run: number) => coerce(await rpc<Evidence>("kb_evidence", { p_run: run })),
    report: async (run: number, session?: string) =>
      coerce(await rpc<Report>("kb_report", { p_run: run, p_session: session ?? null })),
    attribution: async (run: number, weeks = 4) => coerce(await rpc<Attribution>("kb_attribution", { p_run: run, p_weeks: weeks })),
    tape: async (run: number, limit = 100, before?: string) =>
      coerce(await rpc<TapeItem[]>("kb_tape", { p_run: run, p_limit: limit, p_before: before ?? null })),
    // #886 (W-12): kb_health's `now` is the database's clock; every heartbeat age is taken against it (lib/serverclock.ts)
    /** W6-3 / B6-1 (migration 0093): the dead-man's real readiness; null until 0093 is applied. */
    deadmanState: async () => {
      const r = await optional(() => rpc<DeadmanState>("kb_deadman_state"));
      return r ? coerce(r) : null;
    },
    health: async () => {
      const sent = Date.now();
      const h = coerce(await rpc<Health>("kb_health"));
      noteServerTime(h?.now, sent, Date.now());
      return h;
    },
    room: async (signal: number) => {
      const r = await rpc<Room | null>("kb_room", { p_signal: signal });
      return r ? coerce(r) : null;
    },
    roomAb: async (run: number, weeks = 13) => {
      const r = coerce(await rpc<RoomAB>("kb_room_ab", { p_run: run, p_weeks: weeks }));
      return { ...r, spend: { ...r.spend, by_purpose: numValues(r.spend?.by_purpose) } };
    },
    llmBudget: async () => {
      const b = coerce(await rpc<LlmBudget>("kb_llm_budget"));
      return { ...b, by_purpose: numValues(b.by_purpose) };
    },
    gate: async (run: number) => rpc<GateResp>("kb_gate_report", { p_run: run }),
    // M5 config (docs/m5/contract.md). The server validates every save and apply; the UI is bounded so it never trips that.
    getConfig: async (run: number) => rpc<ConfigResp>("kb_get_config", { p_run: run }),
    saveConfig: (run: number, body: ConfigBody) =>
      rpc<{ ok: boolean; draft: { body: ConfigBody; updated_at: string } }>("kb_save_config", { p_run: run, p_body: body }),
    /** W6-2 (#1576): the caller holds one key per intent, so a retry after a lost answer is applied once. */
    applyConfig: (run: number, idem: string = newKey()) => rpc<{ version: number; applies_from: string }>("kb_apply_config", { p_run: run, p_idem: idem }),
    resetConfig: (run: number) => rpc<unknown>("kb_reset_config", { p_run: run }),
    chapters: async (run: number) => {
      const r = coerce(await rpc<Chapter[] | null>("kb_chapters", { p_run: run })) ?? [];
      return r.map((c) => ({ ...c, version: Number(c.version), n_trades: Number(c.n_trades), pnl_usd: Number(c.pnl_usd ?? 0) }));
    },
    // S68/S69 custom ticker lists (contract "Custom ticker lists"). kb_delete_ticker_list may not exist in the database
    // yet (migrations_pending step 1): callers read that with tickers.isMissingFunction and say so in plain words.
    checkTicker: (symbol: string) => rpc<TickerCheck>("kb_check_ticker", { p_symbol: symbol }),
    tickerLists: async () => {
      const r = await rpc<TickerLists | null>("kb_ticker_lists");
      return { max_tickers: Number(r?.max_tickers ?? 40), max_lists: Number(r?.max_lists ?? 20), min_only: Number(r?.min_only ?? 5),
        lists: Array.isArray(r?.lists) ? r.lists : [] };
    },
    saveTickerList: (name: string, symbols: string[]) =>
      rpc<{ ok: boolean; name: string; symbols: string[] }>("kb_save_ticker_list", { p_name: name, p_symbols: symbols }),
    deleteTickerList: (name: string) => rpc<{ ok: boolean }>("kb_delete_ticker_list", { p_name: name }),
    /** #1015 (migration 0062): each ticker's 10-year history download status; null while 0062 isn't applied. */
    historyStatus: async (symbols: string[]) => {
      const r = await optional(() => rpc<unknown>("kb_history_status", { p_symbols: symbols }));
      return r === null ? null : (await history()).parseHistory(r);
    },
    /** #1015: "Download 10 years of history for backtesting?" -> Yes. Queues the tickers for the Mac's night job. */
    requestHistory: async (symbols: string[]) =>
      (await history()).parseHistory(await rpc<unknown>("kb_request_history", { p_symbols: symbols })),
    // #130: the multi-day book (0018, contract docs/ops/ledger.md). Parsed defensively in lib/book.ts.
    book: async (run: number) => parseBook(await rpc<unknown>("kb_book", { p_run: run, p_session: null }), run),
    /** #1321: the book at one session's close (kb_book's p_session), for what each stock added in a period. */
    bookAt: async (run: number, session: string) => parseBook(await rpc<unknown>("kb_book", { p_run: run, p_session: session }), run),
    /** #229 (migration 0020): null while 0020 isn't applied (the function does not exist yet). */
    multidayPlan: async (run: number) => optional(() => rpc<unknown>("kb_multiday_plan", { p_run: run })),
    /** #1331 / #1354: one stock's daily closes and 100-day average; null while kb_price_history is not in the database. */
    priceHistory: async (symbol: string, sessions = 90) => optional(() => rpc<unknown>("kb_price_history", { p_symbol: symbol, p_sessions: sessions })),
    bookClosed: async (run: number, limit = 50) => optional(() => rpc<unknown>("kb_book_closed", { p_run: run, p_limit: limit })),
    equitySeries: async (run: number) => parseSeries(await rpc<unknown>("kb_equity_series", { p_run: run, p_from: null, p_to: null })),
    summarySpend: async () => {
      const r = await optional(() => rpc<Record<string, unknown> | null>("kb_summary_spend"));
      return r ? { day_usd: Number(r.day_usd ?? 0), month_usd: Number(r.month_usd ?? 0), day_cap: Number(r.day_cap ?? 0.3),
        month_cap: Number(r.month_cap ?? 5), cards_today: Number(r.cards_today ?? 0),
        // 0026/0027: the combined lifetime total and its cap, and the calls that settled above their reservation
        lifetime_usd: optNum(r.lifetime_usd), lifetime_cap: optNum(r.lifetime_cap), over_reservation_calls: optNum(r.over_reservation_calls) } : null;
    },
    /** W6-2 (#1576): `idem` is the wizard's key for this amount and level (lib/intentkey): a retry after a lost answer
     *  sends the same key, and kb_new_run queues one command. `replaces` (0111): the run the page shows as current. */
    newRun: (amount: number, level: Level, idem: string, replaces: Replaces) =>
      rpc<{ queued: boolean }>("kb_new_run", { p_amount: amount, p_level: level, p_idem: idem, p_profile: null, p_replaces: replaces }),
  };
};
