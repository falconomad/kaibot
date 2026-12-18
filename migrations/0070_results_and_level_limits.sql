-- 0070: the Results page's week and stock answers, and the levels' book limits as data (#1349, from #1321's design,
-- docs/design/results_page.md section 8 hand-offs H1 and H2). After 0018 (ledger_day, ledger_position) and 0020
-- (the multi-day events); independent of 0021-0069. Status (applied or pending): docs/ops/migrations_pending.md.
--
-- Why. The Results page is built around the week (the rule decides once a week). Today the phone would page through
-- every fill of the run (kb_tape) and do the fill arithmetic itself. And the levels' limits (money in stocks, the
-- largest stock, the end line) are copied by hand from config/profiles.yaml into the web (lib/multiday.ts,
-- BOOK_LEVELS of #1362). This file answers both from the database, read-only:
--
-- 1) kaibot.book_level_limits(): the multi-day book's limits of each level for the live rule, as the engine enforces
--    them (engine/live_daily.rules_for -> builder.limits: the level's `multi_day.levels` tightened by the rule's
--    max_exposure_pct and retire_drawdown_pct and by the pre-registered sizing). A constant: profiles.yaml changes
--    only with a release, and tests/test_results_level_limits_sql.py fails when this copy and the engine's own
--    limits differ. Internal (no API role may call it).
-- 2) public.kb_level_limits(p_run bigint default null): the three levels' limits, and with a run its level now and a
--    level change already sent for a later session (kaibot.segment, written by the engine's set_level).
-- 3) public.kb_results(p_run bigint, p_from date default null, p_to date default null): the pot over the range, per
--    Mon-Fri week and per stock. Point-in-time: only sessions with a closed ledger_day; fills after the range's last
--    closed session are not read. Shape: docs/ops/results_rpc.md.
--
-- Additive: three `create or replace function`, revoke and grant. No table change; no insert, update, delete, drop
-- or truncate. Any time, also while the engine runs (the engine never calls them). Changes no trading behaviour.
--
-- Check after applying (read-only):
--   select has_function_privilege('anon', 'public.kb_results(bigint, date, date)', 'execute');                 -- false
--   select has_function_privilege('authenticated', 'public.kb_results(bigint, date, date)', 'execute');        -- true
--   select has_function_privilege('authenticated', 'kaibot.book_level_limits()', 'execute');                   -- false
--   select jsonb_path_query_array(kaibot.book_level_limits(), '$[*].retire_drawdown_pct');                      -- [13, 21, 27]
--   as the owner: select public.kb_results(<run>)->'weeks'->0;  -- the newest week of the run, with its orders

-- #1519 (audit 6 B6-3): refuses to run over a database that already has a later migration, so re-running this
-- file can never put back older function bodies (docs/ops/migrations_pending.md, "Never").
do $kb_level$
declare lvl integer;
begin
  if to_regprocedure('public.kb_schema_level()') is not null then
    execute 'select public.kb_schema_level()' into lvl;
    if lvl > 70 then
      raise exception '0070 is older than this database (schema level %): an applied migration is never run again (#1519)', lvl;
    end if;
  end if;
end
$kb_level$;

create or replace function kaibot.book_level_limits() returns jsonb
language sql immutable set search_path = '' as $$
  select '[
    {"level": "conservative", "label": "Steady", "rule": "trend_momentum", "max_exposure_pct": 30, "max_name_pct": 10,
     "max_sector_pct": 40, "max_names": 30, "min_cash_pct": 1, "cash_reserve_pct": 3, "retire_drawdown_pct": 13},
    {"level": "balanced", "label": "Balanced", "rule": "trend_momentum", "max_exposure_pct": 60, "max_name_pct": 15,
     "max_sector_pct": 40, "max_names": 30, "min_cash_pct": 1, "cash_reserve_pct": 3, "retire_drawdown_pct": 21},
    {"level": "aggressive", "label": "Hunter", "rule": "trend_momentum", "max_exposure_pct": 100, "max_name_pct": 20,
     "max_sector_pct": 40, "max_names": 30, "min_cash_pct": 1, "cash_reserve_pct": 3, "retire_drawdown_pct": 27}
  ]'::jsonb
$$;
revoke all on function kaibot.book_level_limits() from public, anon, authenticated;

create or replace function public.kb_level_limits(p_run bigint default null) returns jsonb
language plpgsql stable security definer set search_path = '' as $$
declare
  v_lim jsonb := kaibot.book_level_limits();
  v_level text; v_found boolean; v_seg record; v_run jsonb;
begin
  if not kaibot.is_owner() then raise exception 'not authorised' using errcode = '42501'; end if;
  if p_run is not null then
    select true, r.level into v_found, v_level from kaibot.run r where r.id = p_run;
    if v_found then
      -- the newest level change; the engine applies it at the session start of its from_session (engine/core.py)
      select s.level, s.from_session into v_seg from kaibot.segment s
       where s.run_id = p_run order by s.from_session desc, s.id desc limit 1;
      if v_level is null and v_seg.from_session <= (now() at time zone 'America/New_York')::date then
        v_level := v_seg.level;
      end if;
      v_run := jsonb_build_object(
        'run_id', p_run, 'level', v_level,
        'limits', (select l from jsonb_array_elements(v_lim) l where l->>'level' = v_level),
        'next', case when v_seg.level is not null and v_seg.level is distinct from v_level
                       and v_seg.from_session >= (now() at time zone 'America/New_York')::date
                  then jsonb_build_object('level', v_seg.level, 'from_session', v_seg.from_session,
                    'limits', (select l from jsonb_array_elements(v_lim) l where l->>'level' = v_seg.level)) end);
    end if;
  end if;
  return jsonb_build_object('rule', 'trend_momentum', 'source', 'config/profiles.yaml multi_day, as the engine enforces it',
                            'levels', v_lim, 'run', v_run);
end $$;

create or replace function public.kb_results(p_run bigint, p_from date default null, p_to date default null)
returns jsonb
language plpgsql stable security definer set search_path = '' as $$
declare
  v_amount numeric; v_level text; v_first date; v_last date; v_prev date; v_run_last date;
  v_start numeric; v_end numeric; v_stocks jsonb; v_weeks jsonb; v_total jsonb; v_sum numeric;
begin
  if not kaibot.is_owner() then raise exception 'not authorised' using errcode = '42501'; end if;
  select r.amount_usd, r.level into v_amount, v_level from kaibot.run r where r.id = p_run;
  if v_amount is null then return null; end if;
  select max(d.session) into v_run_last from kaibot.ledger_day d where d.run_id = p_run;
  select min(d.session), max(d.session) into v_first, v_last from kaibot.ledger_day d
   where d.run_id = p_run and (p_from is null or d.session >= p_from) and (p_to is null or d.session <= p_to);
  if v_first is null then
    return jsonb_build_object('run_id', p_run, 'from', null, 'to', null, 'sessions', 0, 'level', v_level,
      'limits', (select l from jsonb_array_elements(kaibot.book_level_limits()) l where l->>'level' = v_level),
      'total', null, 'weeks', '[]'::jsonb, 'stocks', '[]'::jsonb);
  end if;
  -- the close before the range (null: the range starts with the run, whose start is the pot)
  select max(d.session) into v_prev from kaibot.ledger_day d where d.run_id = p_run and d.session < v_first;
  v_start := coalesce((select d.close_equity_venue from kaibot.ledger_day d where d.run_id = p_run and d.session = v_prev),
                      v_amount);
  v_end := (select d.close_equity_venue from kaibot.ledger_day d where d.run_id = p_run and d.session = v_last);

  -- every order of the run in the range: the multi-day fills grouped by order (client order id), and the watchdog's
  -- sales booked to a sleeve that no fill event carries (as 0067)
  with ord as (
    select coalesce(e.payload->>'coid', 'event-' || e.id) as oid, e.payload->>'strategy' as rule,
           e.payload->>'symbol' as symbol, e.payload->>'side' as side,
           (e.ts at time zone 'America/New_York')::date as session,
           sum((e.payload->>'qty')::numeric) as qty,
           sum((e.payload->>'qty')::numeric * (e.payload->>'px')::numeric) / sum((e.payload->>'qty')::numeric) as px,
           (array_agg(coalesce(nullif(coalesce(e.payload->>'exit_reason', e.payload->>'reason'), ''),
              case when e.payload->>'coid' like 'kbdm-%' or e.payload->>'coid' like 'kbwd-%' then 'failsafe_stop' end,
              case when coalesce(nullif(e.payload->>'purpose', ''),
                     (string_to_array(e.payload->>'coid', '-'))[cardinality(string_to_array(e.payload->>'coid', '-')) - 1])
                   in ('stop', 'flatten')
                then coalesce(nullif(e.payload->>'purpose', ''),
                     (string_to_array(e.payload->>'coid', '-'))[cardinality(string_to_array(e.payload->>'coid', '-')) - 1]) end)
             order by e.ts))[1] as fill_reason
      from kaibot.event e
     where e.run_id = p_run and e.type = 'multi_day_fill' and e.payload->>'side' in ('buy', 'sell')
       and jsonb_typeof(e.payload->'qty') = 'number' and jsonb_typeof(e.payload->'px') = 'number'
       and (e.payload->>'qty')::numeric > 0 and (e.payload->>'px')::numeric > 0
       and coalesce(e.payload->>'strategy', '') <> '' and coalesce(e.payload->>'symbol', '') <> ''
       and (e.ts at time zone 'America/New_York')::date <= v_last
       and (v_prev is null or (e.ts at time zone 'America/New_York')::date > v_prev)
     group by 1, 2, 3, 4, 5
    union all
    select (e.payload->>'client_order_id') || '|' || s.key, s.key, e.payload->>'symbol', 'sell',
           (e.ts at time zone 'America/New_York')::date, s.value::text::numeric, (e.payload->>'px')::numeric,
           'watchdog_close'
      from kaibot.event e, jsonb_each(case when jsonb_typeof(e.payload->'sleeves') = 'object'
                                           then e.payload->'sleeves' else '{}'::jsonb end) s
     where e.run_id = p_run and e.type = 'watchdog_close_booked' and jsonb_typeof(s.value) = 'number'
       and s.value::text::numeric > 0 and jsonb_typeof(e.payload->'px') = 'number' and (e.payload->>'px')::numeric > 0
       and coalesce(e.payload->>'symbol', '') <> ''
       and (e.ts at time zone 'America/New_York')::date <= v_last
       and (v_prev is null or (e.ts at time zone 'America/New_York')::date > v_prev)
       and not exists (select 1 from kaibot.event m where m.run_id = p_run and m.type = 'multi_day_fill'
                         and m.payload->>'coid' = e.payload->>'client_order_id')
  ), ordx as (
    select o.*,
      held.avg_cost,
      case when o.side = 'sell' and held.avg_cost is not null then round((o.px - held.avg_cost) * o.qty, 2) end as pnl_usd,
      case when o.side = 'sell' then not exists (
        select 1 from kaibot.ledger_position p where p.run_id = p_run and p.strategy = o.rule and p.symbol = o.symbol
           and p.session = o.session and p.qty > 0) end as closed,
      case when o.side = 'sell' then coalesce(o.fill_reason,
        (select d.payload->'sell'->>o.symbol from kaibot.event d where d.run_id = p_run
            and d.type = 'multi_day_decision' and d.payload->>'strategy' = o.rule
            and d.payload->>'fill_session' = o.session::text order by d.id desc limit 1)) end as reason
    from ord o
    left join lateral (
      select p.avg_cost from kaibot.ledger_position p
       where p.run_id = p_run and p.strategy = o.rule and p.symbol = o.symbol and p.session < o.session and p.qty > 0
       order by p.session desc limit 1) held on o.side = 'sell'
  ), days as (
    select x.* from (
      select d.session, d.close_equity_venue as eq, d.close_equity as eq_rep,
        lag(d.close_equity_venue, 1, v_amount) over w as prev_eq,
        1 + coalesce(r.spy_ret, 0) as f_spy,
        1 + coalesce(lag(d.gross, 1, 0) over w, 0)::numeric * coalesce(r.spy_ret, 0) as f_same,
        greatest(v_amount, max(d.close_equity_venue) over (w rows between unbounded preceding and current row)) as peak
      from kaibot.ledger_day d
      left join kaibot.daily_result r on r.run_id = d.run_id and r.session = d.session
      where d.run_id = p_run
      window w as (order by d.session)) x
    where x.session between v_first and v_last
  ), wk as (
    select date_trunc('week', d.session)::date as week_of, min(d.session) as d_from, max(d.session) as d_to,
      count(*) as sessions,
      (array_agg(d.prev_eq order by d.session))[1] as start_eq,
      (array_agg(d.eq order by d.session desc))[1] as end_eq,
      (array_agg(d.eq_rep order by d.session desc))[1] as end_eq_rep,
      exp(sum(ln(d.f_spy))) - 1 as spy_ret, exp(sum(ln(d.f_same))) - 1 as same_ret,
      max(case when d.peak > 0 then (d.peak - d.eq) / d.peak * 100 else 0 end) as below
    from days d where d.f_spy > 0 and d.f_same > 0 group by 1
  )
  select
    coalesce(jsonb_agg(jsonb_build_object(
      'week_of', w.week_of, 'from', w.d_from, 'to', w.d_to, 'sessions', w.sessions,
      'so_far', w.d_to = v_run_last and extract(isodow from w.d_to) < 5,
      'start_equity', w.start_eq, 'end_equity', w.end_eq, 'end_equity_reported', w.end_eq_rep,
      'pot_usd', round(w.end_eq - w.start_eq, 2),
      'pot_ret', case when w.start_eq > 0 then round(w.end_eq / w.start_eq - 1, 6) end,
      'spy_ret', round(w.spy_ret, 6), 'same_spy_ret', round(w.same_ret, 6),
      'same_spy_usd', round(w.start_eq * w.same_ret, 2),
      'max_below_peak_pct', round(greatest(w.below, 0), 2),
      'sold', (select count(*) from ordx o where o.side = 'sell' and o.session between w.week_of and w.week_of + 6),
      'bought', (select count(*) from ordx o where o.side = 'buy' and o.session between w.week_of and w.week_of + 6),
      'sales', coalesce((select jsonb_agg(jsonb_build_object('rule', o.rule, 'symbol', o.symbol, 'session', o.session,
           'qty', o.qty, 'avg_px', round(o.px, 4), 'avg_cost', o.avg_cost, 'pnl_usd', o.pnl_usd, 'closed', o.closed,
           'reason', o.reason) order by o.session, o.symbol)
         from ordx o where o.side = 'sell' and o.session between w.week_of and w.week_of + 6), '[]'::jsonb),
      'buys', coalesce((select jsonb_agg(jsonb_build_object('rule', o.rule, 'symbol', o.symbol, 'session', o.session,
           'qty', o.qty, 'avg_px', round(o.px, 4)) order by o.session, o.symbol)
         from ordx o where o.side = 'buy' and o.session between w.week_of and w.week_of + 6), '[]'::jsonb))
      order by w.week_of desc), '[]'::jsonb),
    (select jsonb_build_object('spy_ret', round(exp(sum(ln(d.f_spy))) - 1, 6), 'same_spy_ret', round(exp(sum(ln(d.f_same))) - 1, 6),
       'max_below_peak_pct', round(greatest(max(case when d.peak > 0 then (d.peak - d.eq) / d.peak * 100 else 0 end), 0), 2),
       'sold', (select count(*) from ordx o where o.side = 'sell'), 'bought', (select count(*) from ordx o where o.side = 'buy'))
       from days d where d.f_spy > 0 and d.f_same > 0),
    -- per stock over the range: value at the range's end (0 if sold) + sales - value at the start - buys + dividends
    (select coalesce(jsonb_agg(jsonb_build_object(
        'symbol', s.symbol, 'state', case when s.end_qty > 0 then 'open' else 'sold' end,
        'contribution_usd', round(s.contrib, 2),
        'contribution_pct', case when s.start_val + s.buys > 0 then round(s.contrib / (s.start_val + s.buys) * 100, 2) end,
        'start_value', round(s.start_val, 2), 'end_value', round(s.end_val, 2), 'bought_usd', round(s.buys, 2),
        'sold_usd', round(s.sells, 2), 'dividends', round(s.div, 2),
        'qty', s.end_qty, 'realized_usd', s.realized,
        'open_gain_usd', case when s.end_qty > 0 then round(s.open_gain, 2) end)
        order by s.contrib desc, s.symbol), '[]'::jsonb)
     from (
       select k.symbol,
         coalesce(st.val, 0) as start_val, coalesce(en.val, 0) as end_val, coalesce(en.qty, 0) as end_qty,
         coalesce(en.gain, 0) as open_gain,
         coalesce((select sum(o.qty * o.px) from ordx o where o.symbol = k.symbol and o.side = 'buy'), 0) as buys,
         coalesce((select sum(o.qty * o.px) from ordx o where o.symbol = k.symbol and o.side = 'sell'), 0) as sells,
         (select sum(o.pnl_usd) from ordx o where o.symbol = k.symbol and o.side = 'sell') as realized,
         coalesce(dv.div, 0) as div,
         coalesce(en.val, 0)
           + coalesce((select sum(o.qty * o.px) from ordx o where o.symbol = k.symbol and o.side = 'sell'), 0)
           - coalesce(st.val, 0)
           - coalesce((select sum(o.qty * o.px) from ordx o where o.symbol = k.symbol and o.side = 'buy'), 0)
           + coalesce(dv.div, 0) as contrib
       from (select distinct o.symbol from ordx o
             union select p.symbol from kaibot.ledger_position p
              where p.run_id = p_run and p.qty > 0 and (p.session = v_prev or p.session = v_last)) k
       left join lateral (select sum(p.qty * p.mark) as val from kaibot.ledger_position p
                           where p.run_id = p_run and p.symbol = k.symbol and p.session = v_prev) st on true
       left join lateral (select sum(p.qty * p.mark) as val, sum(p.qty) as qty,
                                 sum(p.qty * (p.mark - p.avg_cost) + p.dividends) as gain
                            from kaibot.ledger_position p
                           where p.run_id = p_run and p.symbol = k.symbol and p.session = v_last) en on true
       -- dividends: each holding's running total at its last row in the range, less its total at the range's start
       left join lateral (
         select sum(h.last_div - coalesce(h.start_div, 0)) as div from (
           select p.strategy, p.opened_session,
             (array_agg(p.dividends order by p.session desc))[1] as last_div,
             (select q.dividends from kaibot.ledger_position q where q.run_id = p_run and q.symbol = k.symbol
                 and q.strategy = p.strategy and q.opened_session is not distinct from p.opened_session
                 and q.session = v_prev) as start_div
           from kaibot.ledger_position p
          where p.run_id = p_run and p.symbol = k.symbol and p.session <= v_last
            and (v_prev is null or p.session > v_prev)
          group by p.strategy, p.opened_session) h) dv on true
     ) s)
  into v_weeks, v_total, v_stocks
  from wk w;

  select coalesce(sum((x->>'contribution_usd')::numeric), 0) into v_sum from jsonb_array_elements(v_stocks) x;
  return jsonb_build_object(
    'run_id', p_run, 'from', v_first, 'to', v_last,
    'sessions', (select count(*) from kaibot.ledger_day d where d.run_id = p_run and d.session between v_first and v_last),
    'so_far', v_last = v_run_last and extract(isodow from v_last) < 5,
    'level', v_level,
    'limits', (select l from jsonb_array_elements(kaibot.book_level_limits()) l where l->>'level' = v_level),
    'total', v_total || jsonb_build_object('start_equity', v_start, 'end_equity', v_end,
      'pot_usd', round(v_end - v_start, 2), 'pot_ret', case when v_start > 0 then round(v_end / v_start - 1, 6) end,
      'same_spy_usd', round(v_start * (v_total->>'same_spy_ret')::numeric, 2),
      -- what the stocks do not explain: cash interest, fees, cash paid for fractional shares
      'other_usd', round(v_end - v_start - v_sum, 2)),
    'weeks', v_weeks, 'stocks', v_stocks);
end $$;

revoke all on function public.kb_level_limits(bigint), public.kb_results(bigint, date, date) from public, anon;
grant execute on function public.kb_level_limits(bigint), public.kb_results(bigint, date, date) to authenticated;
