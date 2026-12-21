-- 0100: Results reads the run's orders in one call instead of paging the whole tape (audit 7 P7-8, #1639).
--
-- Status (applied or pending): docs/ops/migrations_pending.md.
-- Product applies it. Any time, also while the engine runs (the engine never calls it; a read only).
--
-- Why. The Results page builds its week-by-week orders from every fill of the run: lib/results.ts `tapeSince` pages
-- kb_tape back 500 rows at a time, one request after another (up to 20 pages), and `ordersFrom` groups the fills into
-- orders in the browser. The page gets slower as the run gets older and stops at 10,000 rows.
--
-- The change: one owner-only read, public.kb_results_orders(p_run_id), the interface frontend posted on #1639.
--   Returns a jsonb array, one element per order, oldest first (session, then sales before buys, then symbol):
--     {key, session 'YYYY-MM-DD', side 'buy'|'sell', symbol, qty, avg_px, pnl_usd, reason}
--   The fills are the ones kb_tape (0056) lists for the run, read the same way (the same three sources: kaibot.fill,
--   the multi-day rule's `multi_day_fill` events not already in kaibot.fill, the watchdog's `watchdog_close_booked`
--   sales), and grouped exactly as apps/web lib/results.ts `ordersFrom` groups them:
--     - fills with qty <= 0 or no venue price are left out;
--     - the group is the client order id when the fill has one, else (New York session, symbol, side); the session is
--       the New York date of the broker's own fill time (`filled_at`) when it is a time, else of the booking time;
--     - a group's session, side and symbol are its newest fill's (kb_tape is newest first; ordersFrom reads fills[0]);
--     - qty = the sum; avg_px = the qty-weighted venue price (rounded to 6 places);
--     - pnl_usd (sales only) = the sum of the fills' own P&L when every fill has one, else null: the page then reads
--       kb_book_closed for that sale, as it does today;
--     - reason = the newest fill's non-null exit reason (null when none has one).
--   One difference from the page: a `filled_at` that is not a time falls back to the booking time here; in the
--   browser `new Date(bad)` made the date format throw. `key` is the page's own group key (for React's list keys).
--   A run of a year is about 3,000 orders, so there is no paging.
-- kb_tape is not changed. One helper, kaibot.results_ts(text): the text as a timestamptz, null when it is not one
-- (never an error); not callable by any API role.
--
-- Rights: security definer, search_path '', owner only (kaibot.is_owner(), as kb_tape and kb_results); revoked from
-- public and anon, granted to authenticated.
-- Additive: two new functions. No drop, delete, truncate or table change. Changes no trading behaviour.
--
-- Check after applying (read-only):
--   select has_function_privilege('anon', 'public.kb_results_orders(bigint)', 'execute');          -- false
--   select has_function_privilege('authenticated', 'public.kb_results_orders(bigint)', 'execute'); -- true
--   select has_function_privilege('authenticated', 'kaibot.results_ts(text)', 'execute');           -- false

begin;

-- #1519 (audit 6 B6-3): refuses to run over a database that already has a later migration, so re-running this
-- file can never put back older function bodies (docs/ops/migrations_pending.md, "Never").
do $kb_level$
declare lvl integer;
begin
  if to_regprocedure('public.kb_schema_level()') is not null then
    execute 'select public.kb_schema_level()' into lvl;
    if lvl > 100 then
      raise exception '0100 is older than this database (schema level %): an applied migration is never run again (#1519)', lvl;
    end if;
  end if;
end
$kb_level$;

-- the engine's text time (ISO 8601 from the broker) as a timestamptz; null when it is not one, never an error
create or replace function kaibot.results_ts(p text) returns timestamptz
language plpgsql stable set search_path = '' as $$
begin
  if p is null or p !~ '^\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}' then return null; end if;
  return p::timestamptz;
exception when others then
  return null;
end $$;

create or replace function public.kb_results_orders(p_run_id bigint)
returns jsonb
language plpgsql stable security definer set search_path = '' as $$
begin
  if not kaibot.is_owner() then raise exception 'not authorised' using errcode = '42501'; end if;
  return coalesce((
    with fills as (
      -- kb_tape's (0056) fill rows of the run, the fields ordersFrom reads
      select f.ts, f.id as n, 1 as src, null::text as filled_at, f.side, s.symbol, f.qty, f.venue_px, null::text as coid,
          case when f.side = 'sell' then t.exit_reason end as exit_reason,
          case when f.side = 'sell' then t.pnl_usd end as pnl_usd
      from kaibot.fill f join kaibot."order" o on o.id = f.order_id
        join kaibot.signal s on s.id = o.signal_id
        left join kaibot.trade t on t.signal_id = s.id
      where s.run_id = p_run_id
      union all
      -- the multi-day rule's fills (0050, 0056)
      select m.ts, m.n, 2, m.filled_at, m.side, m.symbol, m.qty, m.px, m.coid,
          case when m.side = 'sell' then coalesce(m.reason,
              case when m.coid like 'kbdm-%' or m.coid like 'kbwd-%' then 'failsafe_stop' end,
              case when m.purpose in ('stop', 'flatten') then m.purpose end,
              (select d.payload->'sell'->>m.symbol from kaibot.event d where d.run_id = p_run_id
                 and d.type = 'multi_day_decision' and d.payload->>'strategy' = m.strategy
                 and d.payload->>'fill_session' = (m.ts at time zone 'America/New_York')::date::text
               order by d.id desc limit 1)) end,
          null::numeric
      from (
        select e.ts, e.id as n, e.payload->>'side' as side, e.payload->>'symbol' as symbol,
          e.payload->>'strategy' as strategy, e.payload->>'coid' as coid,
          case when jsonb_typeof(e.payload->'qty') = 'number' then (e.payload->>'qty')::numeric end as qty,
          case when jsonb_typeof(e.payload->'px') = 'number' then (e.payload->>'px')::numeric end as px,
          nullif(coalesce(e.payload->>'exit_reason', e.payload->>'reason'), '') as reason,
          coalesce(nullif(e.payload->>'purpose', ''),
            (string_to_array(e.payload->>'coid', '-'))[cardinality(string_to_array(e.payload->>'coid', '-')) - 1]) as purpose,
          case when jsonb_typeof(e.payload->'ts') = 'string' then left(e.payload->>'ts', 40) end as filled_at
        from kaibot.event e
        where e.run_id = p_run_id and e.type = 'multi_day_fill'
      ) m
      where m.side in ('buy', 'sell') and m.qty > 0 and m.px > 0 and coalesce(m.symbol, '') <> ''
        and not exists (select 1 from kaibot.fill f2 join kaibot."order" o2 on o2.id = f2.order_id
                          join kaibot.signal s2 on s2.id = o2.signal_id
                        where s2.run_id = p_run_id and o2.client_order_id = m.coid)
      union all
      -- the watchdog's sales booked by the engine (0056)
      select e.ts, e.id, 3, case when jsonb_typeof(e.payload->'ts') = 'string' then left(e.payload->>'ts', 40) end,
          'sell', e.payload->>'symbol', (e.payload->>'qty')::numeric, (e.payload->>'px')::numeric, null::text,
          'watchdog_close', null::numeric
      from kaibot.event e
      where e.run_id = p_run_id and e.type = 'watchdog_close_booked'
        and jsonb_typeof(e.payload->'qty') = 'number' and jsonb_typeof(e.payload->'px') = 'number'
        and (e.payload->>'qty')::numeric > 0 and (e.payload->>'px')::numeric > 0
        and coalesce(e.payload->>'symbol', '') <> ''
    ),
    keyed as (
      select k.*, case when coalesce(k.coid, '') <> '' then 'c:' || k.coid
                       else k.session || '|' || k.symbol || '|' || k.side end as key
      from (
        select f.*, to_char(coalesce(kaibot.results_ts(f.filled_at), f.ts) at time zone 'America/New_York',
                            'YYYY-MM-DD') as session
        from fills f
        where f.qty > 0 and f.venue_px is not null
      ) k
    ),
    orders as (
      select g.key,
        (array_agg(g.session order by g.ts desc, g.src, g.n desc))[1] as session,
        (array_agg(g.side order by g.ts desc, g.src, g.n desc))[1] as side,
        (array_agg(g.symbol order by g.ts desc, g.src, g.n desc))[1] as symbol,
        sum(g.qty) as qty,
        round(sum(g.qty * g.venue_px) / sum(g.qty), 6) as avg_px,
        count(g.pnl_usd) = count(*) as all_pnl, sum(g.pnl_usd) as pnl_sum,
        (array_agg(g.exit_reason order by g.ts desc, g.src, g.n desc) filter (where g.exit_reason is not null))[1]
          as reason
      from keyed g
      group by g.key
    )
    select jsonb_agg(jsonb_build_object('key', o.key, 'session', o.session, 'side', o.side, 'symbol', o.symbol,
             'qty', o.qty, 'avg_px', o.avg_px,
             'pnl_usd', case when o.side = 'sell' and o.all_pnl then o.pnl_sum end,
             'reason', o.reason)
           order by o.session, (o.side = 'buy'), o.symbol, o.key)
    from orders o), '[]'::jsonb);
end $$;

revoke all on function kaibot.results_ts(text) from public, anon, authenticated;
revoke all on function public.kb_results_orders(bigint) from public, anon;
grant execute on function public.kb_results_orders(bigint) to authenticated;

commit;
