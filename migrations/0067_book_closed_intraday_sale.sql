-- 0067: the Closed list keeps a sale made during the session (fourth audit, W4-03; #1186). After 0020 (re-creates its
-- kb_book_closed); independent of 0021-0066. Status (applied or pending): docs/ops/migrations_pending.md.
--
-- Why. kb_book_closed (0020) took the newest ledger_position row of a holding as its closing state and closed it on the
-- next ledger day, looking for sell fills on that day only. A sale during the session (a fail-safe stop, a watchdog
-- sale, a flatten) leaves a row with qty 0 on the sale day itself, so the function read 0 shares, moved the close to
-- the next ledger day and found no sale there: TSLA, 4 shares stopped out on Mon 7 Dec 2026 09:31-09:32 ET (2 at
-- 362.19, 2 at 359.80, multi_day_fill purpose 'stop', -$204.62), showed "sold · Dec 8 · — · 0 sh".
--
-- What changes, in kb_book_closed only:
--   - a newest row with qty 0 closes the holding on its own session, with the shares, cost and dividends of the last
--     row that held shares (or, for a holding bought and sold within one session, the shares sold);
--   - a newest row with shares closes, as before, on the next ledger day;
--   - the sale is every sell fill of the holding from the day after its last held close up to the close day: the
--     `multi_day_fill` sells of the rule and symbol, the `watchdog_close_booked` sales booked to the rule (its
--     `sleeves` share; one whose client order id is also a multi_day_fill is not counted twice), and 0020's
--     `multi_day_sold` flatten rows; the price is their share-weighted average;
--   - the reason: the sell fill's own (payload exit_reason / reason), a fail-safe stop's client id (kbdm- / kbwd-) ->
--     'failsafe_stop', the order's purpose 'stop' / 'flatten', a watchdog sale -> 'watchdog_close', else 0020's
--     (the decision's sell code for the close session, then a flatten's reason).
-- Same keys in the answer as 0020. Owner-only, security definer, empty search_path, STABLE.
--
-- Additive: one `create or replace function` with the same signature, then 0020's revoke and grant again. No table
-- changes; no insert, update, delete, drop or truncate. Any time, also while the engine runs. Until it is applied the
-- Closed list shows such a sale as before (the page prints "—" for the missing figures and no "0 sh").
--
-- Check after applying (read-only):
--   select prosrc like '%watchdog_close_booked%' from pg_proc where proname = 'kb_book_closed';                 -- true
--   select has_function_privilege('anon', 'public.kb_book_closed(bigint, int)', 'execute');                    -- false
--   select has_function_privilege('authenticated', 'public.kb_book_closed(bigint, int)', 'execute');           -- true
--   as the owner: TSLA's row of the run reads closed_session 2026-12-07, qty 4, exit_px 360.995, pnl_usd near -204.6

-- #1519 (audit 6 B6-3): refuses to run over a database that already has a later migration, so re-running this
-- file can never put back older function bodies (docs/ops/migrations_pending.md, "Never").
do $kb_level$
declare lvl integer;
begin
  if to_regprocedure('public.kb_schema_level()') is not null then
    execute 'select public.kb_schema_level()' into lvl;
    if lvl > 67 then
      raise exception '0067 is older than this database (schema level %): an applied migration is never run again (#1519)', lvl;
    end if;
  end if;
end
$kb_level$;

create or replace function public.kb_book_closed(p_run bigint, p_limit int default 50) returns jsonb
language plpgsql stable security definer set search_path = '' as $$
begin
  if not kaibot.is_owner() then raise exception 'not authorised' using errcode = '42501'; end if;
  return coalesce((select jsonb_agg(c.obj order by c.closed_session desc, c.rule, c.symbol) from (
    select h.rule, h.symbol, h.closed_session, jsonb_build_object(
        'rule', h.rule, 'symbol', h.symbol, 'opened_session', h.opened_session, 'closed_session', h.closed_session,
        'qty', coalesce(h.qty, x.sold_qty), 'avg_cost', h.avg_cost, 'exit_px', x.px,
        'pnl_usd', case when x.px is null or h.avg_cost is null or coalesce(h.qty, x.sold_qty) is null then null
                        else round((x.px - h.avg_cost) * coalesce(h.qty, x.sold_qty), 2) end,
        'dividends', h.dividends,
        'days_held', case when h.opened_session is null then null else h.closed_session - h.opened_session end,
        'reason', coalesce(
          x.fill_reason,
          (select e.payload->'sell'->>h.symbol from kaibot.event e where e.run_id = p_run
             and e.type = 'multi_day_decision' and e.payload->>'strategy' = h.rule
             and e.payload->>'fill_session' = h.closed_session::text order by e.id desc limit 1),
          x.flatten)) as obj
    from (
      select last.strategy as rule, last.symbol, last.opened_session,
             case when last.qty > 0 then last.qty else held.qty end as qty,
             case when last.qty > 0 then last.avg_cost else coalesce(held.avg_cost, nullif(last.avg_cost, 0)) end as avg_cost,
             greatest(last.dividends, coalesce(held.dividends, 0)) as dividends,
             -- the last close at which the holding still had shares (null: bought and sold within one session)
             case when last.qty > 0 then last.session else held.session end as held_session,
             case when last.qty > 0
               then (select min(d.session) from kaibot.ledger_day d where d.run_id = p_run and d.session > last.session)
               else last.session end as closed_session
      from (select distinct on (p.strategy, p.symbol, p.opened_session) p.*
            from kaibot.ledger_position p where p.run_id = p_run
            order by p.strategy, p.symbol, p.opened_session, p.session desc) last
      left join lateral (
        select p.qty, p.avg_cost, p.dividends, p.session from kaibot.ledger_position p
        where p.run_id = p_run and p.strategy = last.strategy and p.symbol = last.symbol
          and p.opened_session is not distinct from last.opened_session and p.session < last.session and p.qty > 0
        order by p.session desc limit 1) held on not (last.qty > 0)
      where not exists (select 1 from kaibot.ledger_position n where n.run_id = p_run
                          and n.strategy = last.strategy and n.symbol = last.symbol
                          and n.opened_session is not distinct from last.opened_session
                          and n.session > last.session)
    ) h
    left join lateral (
      select sum(f.qty * f.px) / nullif(sum(f.qty), 0) as px, sum(f.qty) filter (where f.counted) as sold_qty,
             max(f.flatten) as flatten,
             (array_agg(f.reason order by f.ts) filter (where f.reason is not null))[1] as fill_reason
      from (
        select e.ts, (e.payload->>'qty')::numeric as qty, (e.payload->>'px')::numeric as px, null::text as flatten, true as counted,
          coalesce(nullif(coalesce(e.payload->>'exit_reason', e.payload->>'reason'), ''),
            case when e.payload->>'coid' like 'kbdm-%' or e.payload->>'coid' like 'kbwd-%' then 'failsafe_stop' end,
            case when coalesce(nullif(e.payload->>'purpose', ''),
                   (string_to_array(e.payload->>'coid', '-'))[cardinality(string_to_array(e.payload->>'coid', '-')) - 1])
                 in ('stop', 'flatten')
              then coalesce(nullif(e.payload->>'purpose', ''),
                   (string_to_array(e.payload->>'coid', '-'))[cardinality(string_to_array(e.payload->>'coid', '-')) - 1]) end) as reason
        from kaibot.event e where e.run_id = p_run and e.type = 'multi_day_fill' and e.payload->>'side' = 'sell'
          and e.payload->>'strategy' = h.rule and e.payload->>'symbol' = h.symbol
          and jsonb_typeof(e.payload->'qty') = 'number' and jsonb_typeof(e.payload->'px') = 'number'
          and (e.ts at time zone 'America/New_York')::date <= h.closed_session
          and (e.ts at time zone 'America/New_York')::date > coalesce(h.held_session, h.opened_session - 1, h.closed_session - 1)
        union all
        -- 0067: a sale the watchdog (or a fail-safe) made, booked to this rule's sleeve (payload sleeves {rule: shares})
        select e.ts, (e.payload->'sleeves'->>h.rule)::numeric, (e.payload->>'px')::numeric, null::text, true, 'watchdog_close'
        from kaibot.event e where e.run_id = p_run and e.type = 'watchdog_close_booked' and e.payload->>'symbol' = h.symbol
          and jsonb_typeof(e.payload->'sleeves') = 'object' and jsonb_typeof(e.payload->'sleeves'->h.rule) = 'number'
          and jsonb_typeof(e.payload->'px') = 'number'
          and (e.ts at time zone 'America/New_York')::date <= h.closed_session
          and (e.ts at time zone 'America/New_York')::date > coalesce(h.held_session, h.opened_session - 1, h.closed_session - 1)
          and not exists (select 1 from kaibot.event m where m.run_id = p_run and m.type = 'multi_day_fill'
                            and m.payload->>'coid' = e.payload->>'client_order_id')
        union all
        select e.ts, h.qty, (e.payload->>'px')::numeric, e.payload->>'reason', false, null::text
        from kaibot.event e where e.run_id = p_run and e.type = 'multi_day_sold'
          and e.payload->'keys' ? (h.rule || '|' || h.symbol)
          and (e.ts at time zone 'America/New_York')::date = h.closed_session) f
      where f.qty > 0 and f.px > 0
    ) x on true
    where h.closed_session is not null
    order by h.closed_session desc, h.rule, h.symbol
    limit greatest(coalesce(p_limit, 50), 0)
  ) c), '[]'::jsonb);
end $$;

revoke all on function public.kb_book_closed(bigint, int) from public, anon;
grant execute on function public.kb_book_closed(bigint, int) to authenticated;
