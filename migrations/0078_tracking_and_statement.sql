-- 0078: live against the replay (kb_tracking, #1363 / #1291) and the monthly statement with its fills
-- (kb_statement, #1290). After 0018 (ledger_day, ledger_position), 0020 (the multi-day events) and 0061
-- (kaibot.is_owner with the second factor); independent of 0062-0076. Status (applied or pending):
-- docs/ops/migrations_pending.md.
--
-- Why. The paper run exists to see whether the live book tracks the same rule replayed in SimBroker (decision 15
-- section 11). The comparison is computed by scripts/tracking_report.py (src/kaibot/evaluation/tracking.py), which
-- needs the hold-out's market data and runs outside the engine; its numbers were only in
-- docs/research/results/tracking/<rule>.json, so the dashboard could not show them. And no statement or export of
-- fills existed (audit 4 P-7).
--
-- 1) kaibot.tracking_day: one row per (run, rule, report, session) of a tracking report: the live and the replay
--    return of the session, their difference in bp, the rolling-20 mean absolute difference, the universe segment,
--    whether the journalled target list equalled the replay's on a decision session, and the cause split (null until
--    #1241 computes one). Written only by Product with the SQL that `python -m kaibot.evaluation.tracking_load`
--    prints from a report (migration 0079 holds the report of 4 Dec 2026). Point-in-time: a report's rows are never
--    revised (the trigger refuses an update); a new report is new rows with a new `computed_at`. RLS on, no privilege
--    for anon or authenticated; the engine never reads or writes it.
-- 2) public.kb_tracking(p_run bigint, p_rule text default null): the newest report of the run (of `p_rule`, or of the
--    rule with the newest report), in #1363's shape: rule, computed_at, tolerance_bp 10, verdict not_judged |
--    tracking | not_tracking (decision 15 stop rule 2, as tracking.py: the rolling-20 mean above 10 bp for 10
--    sessions in a row), a plain reason, sessions[], rolling_bp[], per segment figures, and `newer_sessions` (closed
--    ledger sessions after the report's last one, which wait for the next weekly report). verdict `no_data` when no
--    report is loaded.
-- 3) public.kb_statement(p_run bigint, p_month date default null): the month's statement from the ledger: start and
--    end value, deposits and withdrawals (a paper pot has none: 0), P&L split into sold, dividends and the change in
--    value of what is still held, every fill (date, symbol, side, shares, price, costs), the corporate-action events,
--    SPY and the same amount in SPY over the month, and two checks: start + flows + P&L = end to the cent (a
--    session whose start value is not the previous close is listed in `breaks`), and the cash against the fills.
--    Point-in-time: only closed ledger sessions; fills after the month's last closed session are not read.
--
-- Additive: one new table with its guard trigger, new functions, revoke and grant. No change to an existing table or
-- function; no row written when applied; no delete, drop or truncate. Any time, also while the engine runs (the
-- engine never calls them). Changes no trading behaviour.
--
-- Check after applying (read-only):
--   select relrowsecurity from pg_class where oid = 'kaibot.tracking_day'::regclass;                          -- true
--   select has_table_privilege('authenticated', 'kaibot.tracking_day', 'select');                            -- false
--   select has_function_privilege('anon', 'public.kb_tracking(bigint, text)', 'execute');                    -- false
--   select has_function_privilege('authenticated', 'public.kb_tracking(bigint, text)', 'execute');           -- true
--   select has_function_privilege('anon', 'public.kb_statement(bigint, date)', 'execute');                   -- false
--   select has_function_privilege('authenticated', 'public.kb_statement(bigint, date)', 'execute');          -- true
--   as the owner: select public.kb_tracking(<run>)->>'verdict';                       -- no_data until 0079 is applied
--   as the owner: select public.kb_statement(<run>, '2026-11-01')->'check';           -- reconciles true, diff_usd 0

-- #1519 (audit 6 B6-3): refuses to run over a database that already has a later migration, so re-running this
-- file can never put back older function bodies (docs/ops/migrations_pending.md, "Never").
do $kb_level$
declare lvl integer;
begin
  if to_regprocedure('public.kb_schema_level()') is not null then
    execute 'select public.kb_schema_level()' into lvl;
    if lvl > 78 then
      raise exception '0078 is older than this database (schema level %): an applied migration is never run again (#1519)', lvl;
    end if;
  end if;
end
$kb_level$;

create table if not exists kaibot.tracking_day (
  run_id        bigint not null references kaibot.run (id),
  rule          text not null check (rule ~ '^[a-z][a-z0-9_]{0,59}$'),
  computed_at   timestamptz not null,
  session       date not null,
  segment       int not null check (segment between 1 and 100),
  universe      text check (length(universe) <= 200),
  live_ret      double precision,  -- null: the session before it has no ledger row (#1250), not compared
  replay_ret    double precision,  -- null: no replay session (missing_in_replay)
  diff_bp       double precision,  -- (live - replay) * 1e4; null when either side is null
  rolling_bp    double precision,  -- rolling-20 mean |diff_bp| inside the segment; null before the 20th session
  targets_match boolean,           -- a decision session: the journalled target list equals the replay's; else null
  cause         jsonb,             -- {unfilled_bp, timing_bp, universe_bp} when #1241 computes it; else null
  primary key (run_id, rule, computed_at, session)
);
alter table kaibot.tracking_day enable row level security;
revoke all on kaibot.tracking_day from public, anon, authenticated;

-- A report's rows are history: never revised (a re-run is a new computed_at). Deleting a wrongly loaded report stays
-- possible for Product.
create or replace function kaibot.tracking_day_guard() returns trigger
language plpgsql set search_path = '' as $$
begin
  raise exception 'a tracking report is never revised: load the new report with a new computed_at' using errcode = '55000';
end $$;
revoke all on function kaibot.tracking_day_guard() from public, anon, authenticated;
create trigger tracking_day_guard before update on kaibot.tracking_day
  for each row execute function kaibot.tracking_day_guard();

create or replace function public.kb_tracking(p_run bigint, p_rule text default null) returns jsonb
language plpgsql stable security definer set search_path = '' as $$
declare
  -- decision 15 s.11 stop rule 2 as config/gate_v2.yaml gate_c settles it (tracking.py STOP_BP, ROLLING, BREACH_SESSIONS)
  c_tol constant double precision := 10; c_roll constant int := 20; c_breach constant int := 10;
  v_rule text; v_at timestamptz; v_last date; v_newer int; v_judged boolean; v_longest int; v_cur int;
  v_cur_seg int; v_cur_n int; v_compared int; v_verdict text; v_reason text;
begin
  if not kaibot.is_owner() then raise exception 'not authorised' using errcode = '42501'; end if;
  select t.rule, t.computed_at into v_rule, v_at from kaibot.tracking_day t
   where t.run_id = p_run and (p_rule is null or t.rule = p_rule)
   order by t.computed_at desc, t.rule limit 1;
  if v_at is null then
    return jsonb_build_object('run_id', p_run, 'rule', p_rule, 'computed_at', null, 'tolerance_bp', c_tol,
      'rolling_sessions', c_roll, 'breach_sessions', c_breach, 'verdict', 'no_data',
      'reason', 'No comparison with the replay is loaded for this run yet.', 'sessions', '[]'::jsonb,
      'rolling_bp', '[]'::jsonb, 'segments', '[]'::jsonb, 'mean_abs_bp', null, 'compared', 0,
      'first', null, 'last', null, 'newer_sessions', 0);
  end if;

  select max(t.session) into v_last from kaibot.tracking_day t
   where t.run_id = p_run and t.rule = v_rule and t.computed_at = v_at;
  select count(*) into v_newer from kaibot.ledger_day d where d.run_id = p_run and d.session > v_last;

  -- the longest run of compared sessions whose rolling-20 mean is above the tolerance (tracking.py `longest_breach`:
  -- per segment, over the compared sessions only; a session not compared does not break or extend a run)
  with c as (
    select t.segment, t.session, coalesce(t.rolling_bp > c_tol, false) as above
      from kaibot.tracking_day t
     where t.run_id = p_run and t.rule = v_rule and t.computed_at = v_at and t.diff_bp is not null
  ), g as (
    select c.*, row_number() over (partition by c.segment order by c.session)
              - row_number() over (partition by c.segment, c.above order by c.session) as grp from c
  )
  select coalesce(max(n), 0) into v_longest from (select count(*) as n from g where g.above group by g.segment, g.grp) x;

  select bool_or(t.rolling_bp is not null), count(*) filter (where t.diff_bp is not null)
    into v_judged, v_compared from kaibot.tracking_day t
   where t.run_id = p_run and t.rule = v_rule and t.computed_at = v_at;
  -- the newest segment's compared sessions: the stop rule cannot be judged before its 20th
  select max(t.segment) into v_cur_seg from kaibot.tracking_day t
   where t.run_id = p_run and t.rule = v_rule and t.computed_at = v_at;
  select count(*) into v_cur_n from kaibot.tracking_day t
   where t.run_id = p_run and t.rule = v_rule and t.computed_at = v_at and t.segment = v_cur_seg and t.diff_bp is not null;
  -- the run of the newest segment that is still going at its last compared session
  with c as (
    select t.session, coalesce(t.rolling_bp > c_tol, false) as above from kaibot.tracking_day t
     where t.run_id = p_run and t.rule = v_rule and t.computed_at = v_at and t.segment = v_cur_seg and t.diff_bp is not null
  )
  select count(*) into v_cur from c
   where c.session > coalesce((select max(c2.session) from c c2 where not c2.above), '-infinity'::date);

  if v_longest >= c_breach then
    v_verdict := 'not_tracking';
    v_reason := format('Outside %s bp for %s sessions in a row (the stop rule is %s).', c_tol, v_longest, c_breach);
  elsif coalesce(v_judged, false) then
    v_verdict := 'tracking';
    v_reason := case when v_cur > 0 then format('Outside %s bp for the last %s sessions; the stop rule needs %s in a row.', c_tol, v_cur, c_breach)
                     else format('Within %s bp over the last %s sessions.', c_tol, c_roll) end;
  else
    v_verdict := 'not_judged';
    v_reason := format('%s of %s sessions so far%s.', v_cur_n, c_roll,
                       case when v_cur_seg > 1 then ' since the stock list changed' else '' end);
  end if;

  return jsonb_build_object(
    'run_id', p_run, 'rule', v_rule, 'computed_at', v_at, 'tolerance_bp', c_tol, 'rolling_sessions', c_roll,
    'breach_sessions', c_breach, 'verdict', v_verdict, 'reason', v_reason, 'longest_breach', v_longest,
    'compared', v_compared, 'newer_sessions', v_newer,
    'first', (select min(t.session) from kaibot.tracking_day t where t.run_id = p_run and t.rule = v_rule and t.computed_at = v_at),
    'last', v_last,
    'mean_abs_bp', (select round(avg(abs(t.diff_bp))::numeric, 2) from kaibot.tracking_day t
                     where t.run_id = p_run and t.rule = v_rule and t.computed_at = v_at),
    'sessions', coalesce((select jsonb_agg(jsonb_build_object(
        'session', t.session, 'live_ret', t.live_ret, 'replay_ret', t.replay_ret,
        'diff_bp', case when t.diff_bp is null then null else round(t.diff_bp::numeric, 2) end,
        'mad_bp', case when t.rolling_bp is null then null else round(t.rolling_bp::numeric, 2) end,
        'segment', t.segment, 'targets_match', t.targets_match, 'cause', t.cause) order by t.session)
      from kaibot.tracking_day t where t.run_id = p_run and t.rule = v_rule and t.computed_at = v_at), '[]'::jsonb),
    'rolling_bp', coalesce((select jsonb_agg(jsonb_build_object('session', t.session, 'mad_bp', round(t.rolling_bp::numeric, 2))
        order by t.session)
      from kaibot.tracking_day t where t.run_id = p_run and t.rule = v_rule and t.computed_at = v_at
       and t.rolling_bp is not null), '[]'::jsonb),
    'segments', coalesce((select jsonb_agg(jsonb_build_object(
        'segment', s.segment, 'universe', s.universe, 'first', s.first, 'last', s.last, 'compared', s.n,
        'mean_abs_bp', round(s.mad::numeric, 2), 'cumulative_bp', round(s.cum::numeric, 2),
        'live_ret', round(s.live::numeric, 6), 'replay_ret', round(s.rep::numeric, 6)) order by s.segment)
      from (select t.segment, max(t.universe) as universe, min(t.session) as first, max(t.session) as last,
                   count(*) filter (where t.diff_bp is not null) as n, avg(abs(t.diff_bp)) as mad, sum(t.diff_bp) as cum,
                   exp(sum(ln(1 + t.live_ret)) filter (where t.diff_bp is not null)) - 1 as live,
                   exp(sum(ln(1 + t.replay_ret)) filter (where t.diff_bp is not null)) - 1 as rep
              from kaibot.tracking_day t
             where t.run_id = p_run and t.rule = v_rule and t.computed_at = v_at
             group by t.segment) s), '[]'::jsonb));
end $$;
revoke all on function public.kb_tracking(bigint, text) from public, anon;
grant execute on function public.kb_tracking(bigint, text) to authenticated;

create or replace function public.kb_statement(p_run bigint, p_month date default null) returns jsonb
language plpgsql stable security definer set search_path = '' as $$
declare
  v_amount numeric; v_today date := (now() at time zone 'America/New_York')::date;
  v_from date; v_to date; v_first date; v_last date; v_prev date;
  v_start numeric; v_end numeric; v_cash0 numeric; v_cash1 numeric; v_out jsonb;
begin
  if not kaibot.is_owner() then raise exception 'not authorised' using errcode = '42501'; end if;
  select r.amount_usd into v_amount from kaibot.run r where r.id = p_run;
  if v_amount is null then return null; end if;
  v_from := date_trunc('month', coalesce(p_month, v_today))::date;
  v_to := (v_from + interval '1 month' - interval '1 day')::date;
  select min(d.session), max(d.session) into v_first, v_last from kaibot.ledger_day d
   where d.run_id = p_run and d.session between v_from and v_to;
  v_out := jsonb_build_object('run_id', p_run, 'month', to_char(v_from, 'YYYY-MM'), 'from', v_from, 'to', v_to,
    'closed', v_to < v_today,
    'months', coalesce((select jsonb_agg(m.m order by m.m desc) from (
        select distinct to_char(d.session, 'YYYY-MM') as m from kaibot.ledger_day d where d.run_id = p_run) m), '[]'::jsonb));
  if v_first is null then
    return v_out || jsonb_build_object('sessions', 0, 'first', null, 'last', null, 'start_usd', null, 'end_usd', null,
      'fills', '[]'::jsonb, 'corporate_actions', '[]'::jsonb, 'breaks', '[]'::jsonb, 'check', null, 'cash_check', null);
  end if;
  select max(d.session) into v_prev from kaibot.ledger_day d where d.run_id = p_run and d.session < v_first;
  -- the value at the start of the month: the previous close of the run, else the first session's start (the pot)
  v_start := coalesce((select d.close_equity_venue from kaibot.ledger_day d where d.run_id = p_run and d.session = v_prev),
                      (select d.start_equity from kaibot.ledger_day d where d.run_id = p_run and d.session = v_first));
  v_cash0 := coalesce((select d.cash from kaibot.ledger_day d where d.run_id = p_run and d.session = v_prev), v_start);
  select d.close_equity_venue, d.cash into v_end, v_cash1 from kaibot.ledger_day d where d.run_id = p_run and d.session = v_last;

  with fills as (
    -- the multi-day rule's fills (engine events, one per fill; 0050 / 0056)
    select e.ts, (e.ts at time zone 'America/New_York')::date as session, e.payload->>'strategy' as rule,
           e.payload->>'symbol' as symbol, e.payload->>'side' as side, (e.payload->>'qty')::numeric as qty,
           (e.payload->>'px')::numeric as px,
           case when jsonb_typeof(e.payload->'fees') = 'number' then (e.payload->>'fees')::numeric else 0 end as fees,
           left(e.payload->>'coid', 80) as order_id,
           case when jsonb_typeof(e.payload->'ts') = 'string' then left(e.payload->>'ts', 40) end as filled_at,
           nullif(coalesce(e.payload->>'exit_reason', e.payload->>'reason', e.payload->>'purpose'), '') as reason
      from kaibot.event e
     where e.run_id = p_run and e.type = 'multi_day_fill' and e.payload->>'side' in ('buy', 'sell')
       and jsonb_typeof(e.payload->'qty') = 'number' and jsonb_typeof(e.payload->'px') = 'number'
       and (e.payload->>'qty')::numeric > 0 and (e.payload->>'px')::numeric > 0
       and coalesce(e.payload->>'symbol', '') <> ''
       and (e.ts at time zone 'America/New_York')::date between v_from and v_last
    union all
    -- a watchdog sale booked to the rule's sleeves that no fill event carries (0056 / 0067)
    select e.ts, (e.ts at time zone 'America/New_York')::date, s.key, e.payload->>'symbol', 'sell', s.value::text::numeric,
           (e.payload->>'px')::numeric,
           case when jsonb_typeof(e.payload->'fees') = 'number' then (e.payload->>'fees')::numeric else 0 end,
           left(e.payload->>'client_order_id', 80),
           case when jsonb_typeof(e.payload->'ts') = 'string' then left(e.payload->>'ts', 40) end, 'watchdog_close'
      from kaibot.event e, jsonb_each(case when jsonb_typeof(e.payload->'sleeves') = 'object'
                                           then e.payload->'sleeves' else '{}'::jsonb end) s
     where e.run_id = p_run and e.type = 'watchdog_close_booked' and jsonb_typeof(s.value) = 'number'
       and s.value::text::numeric > 0 and jsonb_typeof(e.payload->'px') = 'number' and (e.payload->>'px')::numeric > 0
       and coalesce(e.payload->>'symbol', '') <> ''
       and (e.ts at time zone 'America/New_York')::date between v_from and v_last
       and not exists (select 1 from kaibot.event m where m.run_id = p_run and m.type = 'multi_day_fill'
                         and m.payload->>'coid' = e.payload->>'client_order_id')
    union all
    -- the retired intraday path's fills (kaibot.fill), for runs that had them
    select f.ts, (f.ts at time zone 'America/New_York')::date, s.strategy, s.symbol, f.side, f.qty, f.venue_px,
           coalesce(f.fees, 0), left(o.client_order_id, 80), null, case when f.side = 'sell' then t.exit_reason end
      from kaibot.fill f join kaibot."order" o on o.id = f.order_id
      join kaibot.signal s on s.id = o.signal_id
      left join kaibot.trade t on t.signal_id = s.id
     where s.run_id = p_run and f.side in ('buy', 'sell') and f.qty > 0
       and (f.ts at time zone 'America/New_York')::date between v_from and v_last
  ), days as (
    select d.session, d.start_equity, d.close_equity_venue as close_eq, d.realized_venue, d.dividends,
           lag(d.close_equity_venue, 1, v_start) over w as prev_close,
           1 + coalesce(r.spy_ret, 0) as f_spy,
           1 + coalesce(lag(d.gross, 1, coalesce(pg.gross, 0)) over w, 0)::numeric * coalesce(r.spy_ret, 0) as f_same
      from kaibot.ledger_day d
      left join kaibot.daily_result r on r.run_id = d.run_id and r.session = d.session
      left join kaibot.ledger_day pg on pg.run_id = d.run_id and pg.session = v_prev
     where d.run_id = p_run and d.session between v_first and v_last
    window w as (order by d.session)
  ), tot as (
    select count(*) as n, sum(d.close_eq - d.start_equity) as pnl, sum(d.realized_venue) as realized,
           sum(d.dividends) as dividends, sum(d.start_equity - d.prev_close) as breaks,
           exp(sum(ln(d.f_spy)) filter (where d.f_spy > 0)) - 1 as spy, exp(sum(ln(d.f_same)) filter (where d.f_same > 0)) - 1 as same
      from days d
  ), ft as (
    select coalesce(sum(f.qty * f.px) filter (where f.side = 'buy'), 0) as buys,
           coalesce(sum(f.qty * f.px) filter (where f.side = 'sell'), 0) as sells,
           coalesce(sum(f.fees), 0) as fees, count(*) as n
      from fills f
  )
  select v_out || jsonb_build_object(
    'sessions', t.n, 'first', v_first, 'last', v_last,
    'start_usd', round(v_start, 2), 'end_usd', round(v_end, 2),
    'deposits_usd', 0, 'withdrawals_usd', 0,
    'flows_note', 'A paper pot has no deposits or withdrawals.',
    'pnl_usd', round(t.pnl, 2), 'realized_usd', round(t.realized, 2), 'dividends_usd', round(t.dividends, 2),
    'held_change_usd', round(t.pnl - t.realized - t.dividends, 2),
    'fees_usd', round(ft.fees, 2), 'bought_usd', round(ft.buys, 2), 'sold_usd', round(ft.sells, 2),
    'spy_ret', round(t.spy, 6), 'same_spy_ret', round(t.same, 6), 'same_spy_usd', round(v_start * t.same, 2),
    -- start + deposits - withdrawals + P&L = end; a difference is the sum of `breaks`
    'check', jsonb_build_object('reconciles', round(v_end - (v_start + t.pnl), 2) = 0,
                                'diff_usd', round(v_end - (v_start + t.pnl), 2)),
    'breaks', coalesce((select jsonb_agg(jsonb_build_object('session', d.session, 'start_usd', d.start_equity,
                          'previous_close_usd', round(d.prev_close, 2), 'diff_usd', round(d.start_equity - d.prev_close, 2))
                          order by d.session)
                        from days d where round(d.start_equity - d.prev_close, 2) <> 0), '[]'::jsonb),
    -- the cash moves by the fills and the dividends; the rest is the venue's own (fees it charges, rounding)
    'cash_check', jsonb_build_object('start_usd', round(v_cash0, 2), 'end_usd', round(v_cash1, 2),
                                     'expected_end_usd', round(v_cash0 + ft.sells - ft.buys - ft.fees + t.dividends, 2),
                                     'diff_usd', round(v_cash1 - (v_cash0 + ft.sells - ft.buys - ft.fees + t.dividends), 2)),
    'fills', coalesce((select jsonb_agg(jsonb_build_object('ts', f.ts, 'filled_at', f.filled_at, 'session', f.session,
                         'rule', f.rule, 'symbol', f.symbol, 'side', f.side, 'qty', f.qty, 'px', f.px,
                         'value_usd', round(f.qty * f.px, 2), 'fees_usd', round(f.fees, 2), 'order_id', f.order_id,
                         'reason', f.reason) order by f.ts, f.symbol)
                       from fills f), '[]'::jsonb),
    'corporate_actions', coalesce((select jsonb_agg(jsonb_build_object('ts', e.ts,
                         'session', (e.ts at time zone 'America/New_York')::date, 'type', e.type,
                         'symbol', left(coalesce(e.payload->>'symbol', e.payload->>'parent'), 12),
                         'detail', left(coalesce(e.payload->>'note', e.payload->>'kind', e.payload->>'ratio',
                                                 e.payload->>'amount', ''), 300)) order by e.ts)
                       from kaibot.event e
                      where e.run_id = p_run
                        and e.type in ('dividend_booked', 'split_booked', 'spin_off_adopted', 'symbol_change_adopted',
                                       'corporate_action_not_adopted', 'multi_day_ca_skip', 'multi_day_ca_unread')
                        and (e.ts at time zone 'America/New_York')::date between v_from and v_last), '[]'::jsonb))
  into v_out from tot t, ft;
  return v_out;
end $$;
revoke all on function public.kb_statement(bigint, date) from public, anon;
grant execute on function public.kb_statement(bigint, date) to authenticated;
