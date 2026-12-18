-- 0056: Activity's "Buys & sells" lists every sale, at the broker's own fill time (third audit, W-7; #884). After 0050
-- (re-creates its kb_tape); independent of 0051-0055 (numbered after them only). Status (applied or pending):
-- docs/ops/migrations_pending.md.
--
-- Why. Three gaps (third audit, W-7):
--   1. A sale the watchdog made while the engine was down is booked by the engine as a `watchdog_close_booked` event,
--      not as a `multi_day_fill` (engine/live_daily.py _book_failsafe_closes): kb_tape did not list it, so Positions
--      showed one stock fewer, the broker showed a sale, and "Buys & sells" showed nothing.
--   2. The time on a fill was the event's: when the engine booked it, seconds to a minute after the broker filled it
--      (18 Nov: Alpaca 15:59:55-15:59:58 ET, shown as 16:00, after the close).
--   3. Orders not filled at the close and corporate-action rows came from kb_health's newest 80 events only, so the
--      page lost them within days.
--
-- What changes, in kb_tape only:
--   - the multi-day fill items carry `filled_at`: the payload's `ts` (the broker's transaction_time; the engine sends
--     it from this release on), as text, null before. The order's purpose is the payload's `purpose` when sent, else
--     the client order id's spelling as before; a fill of a fail-safe stop (client id kbdm-... or kbwd-...) has the
--     exit reason 'failsafe_stop';
--   - one sell item per `watchdog_close_booked` event of the run: source 'multi_day', exit_reason 'watchdog_close',
--     the broker's activity id (`activity`), `filled_at` and fees when the engine sent them, the first sleeve's rule as
--     `strategy`; skipped when malformed (no symbol, qty or px not a positive number);
--   - one `kind: 'event'` item per event of the run (or of no run) of the six types the page lists beside the fills:
--     multi_day_unfilled, multi_day_ca_skip, multi_day_ca_unread, spin_off_adopted, symbol_change_adopted,
--     corporate_action_not_adopted ({type, ts, run_id, payload}).
-- Everything else is 0050's kb_tape byte for byte (tests/test_tape_broker_time_sql.py diffs the bodies). Owner-only,
-- security definer, empty search_path, STABLE; paging by ts (p_before) and the limit as before. An older page ignores
-- the new keys and the 'event' items' kind (it lists only 'signal' and 'fill').
--
-- Additive: one `create or replace function` with the same signature, then 0009's revoke and grant again. No table
-- changes; no insert, update, delete, drop or truncate. Any time, also while the engine runs. Until it is applied the
-- dashboard reads the watchdog's sales from kb_health (lib/tapesales.ts) and shows the booking time.
--
-- Check after applying (read-only):
--   select prosrc like '%watchdog_close_booked%' and prosrc like '%filled_at%' from pg_proc where proname = 'kb_tape'; -- true
--   select has_function_privilege('anon', 'public.kb_tape(bigint, int, timestamptz)', 'execute');        -- false
--   select has_function_privilege('authenticated', 'public.kb_tape(bigint, int, timestamptz)', 'execute'); -- true

-- #1519 (audit 6 B6-3): refuses to run over a database that already has a later migration, so re-running this
-- file can never put back older function bodies (docs/ops/migrations_pending.md, "Never").
do $kb_level$
declare lvl integer;
begin
  if to_regprocedure('public.kb_schema_level()') is not null then
    execute 'select public.kb_schema_level()' into lvl;
    if lvl > 56 then
      raise exception '0056 is older than this database (schema level %): an applied migration is never run again (#1519)', lvl;
    end if;
  end if;
end
$kb_level$;

create or replace function public.kb_tape(p_run bigint, p_limit int default 100, p_before timestamptz default null)
returns jsonb
language plpgsql stable security definer set search_path = '' as $$
declare lim int := least(greatest(coalesce(p_limit, 100), 1), 500);
begin
  if not kaibot.is_owner() then raise exception 'not authorised' using errcode = '42501'; end if;
  return coalesce((select jsonb_agg(x.item order by x.ts desc) from (
    select * from (
      select s.ts, jsonb_build_object('kind', 'signal', 'ts', s.ts, 'signal_id', s.id, 'mode', s.mode, 'strategy', s.strategy,
          'symbol', s.symbol, 'entry', s.entry, 'stop', s.stop, 'target', s.target, 'reasons', to_jsonb(s.reasons),
          'veto', s.rules_veto, 'approved', g.approved, 'qty', g.qty, 'binding', g.binding,
          'trade_id', (select t.id from kaibot.trade t where t.signal_id = s.id limit 1),
          'counterfactual', s.features->'counterfactual',
          'room', (select jsonb_build_object('status', rs.status, 'verdict', rs.verdict, 'cause', rs.judge->>'cause',
              'confidence', rs.judge->>'confidence', 'counterfactual', rs.counterfactual)
            from kaibot.room_session rs where rs.signal_id = s.id)) as item
      from kaibot.signal s left join kaibot.gate_run g on g.signal_id = s.id
      where s.run_id = p_run and (p_before is null or s.ts < p_before)
      union all
      select f.ts, jsonb_build_object('kind', 'fill', 'ts', f.ts, 'side', f.side, 'qty', f.qty,
          'venue_px', f.venue_px, 'shadow_px', f.shadow_px, 'fees', f.fees, 'tag', f.tag,
          'symbol', s.symbol, 'strategy', s.strategy, 'trade_id', t.id,
          'exit_reason', case when f.side = 'sell' then t.exit_reason end,
          'pnl_usd', case when f.side = 'sell' then t.pnl_usd end) as item
      from kaibot.fill f join kaibot."order" o on o.id = f.order_id
        join kaibot.signal s on s.id = o.signal_id
        left join kaibot.trade t on t.signal_id = s.id
      where s.run_id = p_run and (p_before is null or f.ts < p_before)
      union all
      -- 0050: the multi-day rule's fills (engine events; payload {strategy, symbol, side, qty, px, coid})
      select m.ts, jsonb_build_object('kind', 'fill', 'source', 'multi_day', 'ts', m.ts, 'side', m.side, 'qty', m.qty,
          'venue_px', m.px, 'shadow_px', m.shadow_px, 'fees', m.fees, 'tag', null,
          'symbol', m.symbol, 'strategy', m.strategy, 'coid', m.coid, 'trade_id', null,
          'filled_at', m.filled_at,
          'exit_reason', case when m.side = 'sell' then coalesce(m.reason,
              -- 0056: a fail-safe stop (the watchdog's or the dead-man's, kbdm- / kbwd-) that filled, adopted by the engine
              case when m.coid like 'kbdm-%' or m.coid like 'kbwd-%' then 'failsafe_stop' end,
              case when m.purpose in ('stop', 'flatten') then m.purpose end,
              (select d.payload->'sell'->>m.symbol from kaibot.event d where d.run_id = p_run
                 and d.type = 'multi_day_decision' and d.payload->>'strategy' = m.strategy
                 and d.payload->>'fill_session' = (m.ts at time zone 'America/New_York')::date::text
               order by d.id desc limit 1)) end,
          'pnl_usd', null) as item
      from (
        select e.ts, e.payload->>'side' as side, e.payload->>'symbol' as symbol, e.payload->>'strategy' as strategy,
          e.payload->>'coid' as coid,
          case when jsonb_typeof(e.payload->'qty') = 'number' then (e.payload->>'qty')::numeric end as qty,
          case when jsonb_typeof(e.payload->'px') = 'number' then (e.payload->>'px')::numeric end as px,
          case when jsonb_typeof(e.payload->'shadow_px') = 'number' then (e.payload->>'shadow_px')::numeric end as shadow_px,
          case when jsonb_typeof(e.payload->'fees') = 'number' then (e.payload->>'fees')::numeric end as fees,
          nullif(coalesce(e.payload->>'exit_reason', e.payload->>'reason'), '') as reason,
          -- 0056: the engine's own word for the order's purpose first; the client order id's spelling for older events
          coalesce(nullif(e.payload->>'purpose', ''),
            (string_to_array(e.payload->>'coid', '-'))[cardinality(string_to_array(e.payload->>'coid', '-')) - 1]) as purpose,
          -- 0056: the broker's own fill time (the activity's transaction_time), as the engine sent it; text, read by the
          -- page (a value that is no time is ignored there, never cast here: a bad one cannot break the tape)
          case when jsonb_typeof(e.payload->'ts') = 'string' then left(e.payload->>'ts', 40) end as filled_at
        from kaibot.event e
        where e.run_id = p_run and e.type = 'multi_day_fill' and (p_before is null or e.ts < p_before)
      ) m
      where m.side in ('buy', 'sell') and m.qty > 0 and m.px > 0 and coalesce(m.symbol, '') <> ''
        and not exists (select 1 from kaibot.fill f2 join kaibot."order" o2 on o2.id = f2.order_id
                          join kaibot.signal s2 on s2.id = o2.signal_id
                        where s2.run_id = p_run and o2.client_order_id = m.coid)
      union all
      -- 0056: a sale the watchdog made while the engine was down, booked by the engine to the sleeves it sold
      -- (engine/live_daily.py _book_failsafe_closes; payload {symbol, qty, px, order_id, activity, sleeves, fees, ts})
      select w.ts, jsonb_build_object('kind', 'fill', 'source', 'multi_day', 'ts', w.ts, 'side', 'sell', 'qty', w.qty,
          'venue_px', w.px, 'shadow_px', null, 'fees', w.fees, 'tag', null,
          'symbol', w.symbol, 'strategy', w.strategy, 'coid', null, 'trade_id', null,
          'filled_at', w.filled_at, 'activity', w.activity, 'exit_reason', 'watchdog_close', 'pnl_usd', null) as item
      from (
        select e.ts, e.payload->>'symbol' as symbol, left(e.payload->>'activity', 80) as activity,
          case when jsonb_typeof(e.payload->'qty') = 'number' then (e.payload->>'qty')::numeric end as qty,
          case when jsonb_typeof(e.payload->'px') = 'number' then (e.payload->>'px')::numeric end as px,
          case when jsonb_typeof(e.payload->'fees') = 'number' then (e.payload->>'fees')::numeric end as fees,
          case when jsonb_typeof(e.payload->'ts') = 'string' then left(e.payload->>'ts', 40) end as filled_at,
          case when jsonb_typeof(e.payload->'sleeves') = 'object'
            then (select k from jsonb_object_keys(e.payload->'sleeves') k order by k limit 1) end as strategy
        from kaibot.event e
        where e.run_id = p_run and e.type = 'watchdog_close_booked' and (p_before is null or e.ts < p_before)
      ) w
      where w.qty > 0 and w.px > 0 and coalesce(w.symbol, '') <> ''
      union all
      -- 0056: the engine events Activity lists beside the fills (orders the venue let expire at the close, corporate
      -- actions), paged with them instead of read from kb_health's newest 80 events. The page reads each payload
      -- defensively (lib/engineevents.ts, lib/corpactions.ts); an event with no run is the account's, shown on every run.
      select e.ts, jsonb_build_object('kind', 'event', 'ts', e.ts, 'type', e.type, 'run_id', e.run_id,
          'payload', coalesce(e.payload, '{}'::jsonb)) as item
      from kaibot.event e
      where (e.run_id = p_run or e.run_id is null) and (p_before is null or e.ts < p_before)
        and e.type in ('multi_day_unfilled', 'multi_day_ca_skip', 'multi_day_ca_unread', 'spin_off_adopted',
                       'symbol_change_adopted', 'corporate_action_not_adopted')
    ) u order by u.ts desc limit lim
  ) x), '[]'::jsonb);
end $$;

revoke all on function public.kb_tape(bigint, int, timestamptz) from public, anon;
grant execute on function public.kb_tape(bigint, int, timestamptz) to authenticated;
