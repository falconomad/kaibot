-- 0140 (frontend, 28 Dec 2026; audit loop, R57-WEB-2): a part sale and the sale of the rest in one session show the exact result.
--
-- Status (applied or pending): docs/ops/migrations_pending.md.
-- After 0139 (refused without it). Any time, also while the engine runs (it calls none of this), and in any order with the website and the apps.
--
-- What changes. `public.kb_book_closed` (0136's body): when the owner sells everything, or starts a new run, minutes after the rule sold a part of
-- a stock, the engine writes that last sale twice: its fill and `multi_day_sold`. The price of the holding's last part was the average of both,
-- the second with all shares of the last close, so the later price weighed too much. Closed and Activity were off by some cents to a few
-- dollars; Results, the books and the pot were right. Now the fills count, and `multi_day_sold` only where no fill is known.
-- One function; its signature and rights stay. No table, index or column. No key is new.
-- Changes no order, size, price or stop. Creates no trial.
--
-- Check after applying (read-only; the fingerprints of scripts/migration_body_check.py say the same):
--   select prosrc like '%f.closing and f.counted), 0),%' from pg_proc where proname = 'kb_book_closed';  -- true

begin;

do $kb_level$
declare lvl integer;
begin
  if to_regprocedure('public.kb_schema_level()') is not null then
    execute 'select public.kb_schema_level()' into lvl;
    if lvl > 140 then
      raise exception '0140 is older than this database (schema level %): an applied migration is never run again (#1519)', lvl;
    end if;
  end if;
end
$kb_level$;

do $kb_need$
begin
  if not exists (select 1 from pg_proc p join pg_namespace n on n.oid = p.pronamespace
                  where n.nspname = 'kaibot' and p.proname = 'notify_order_text' and p.prosrc like '%half_profit%') then
    raise exception '0140 needs 0139: apply it first';
  end if;
end
$kb_need$;

set local lock_timeout = '5s';  -- as every file: behind a long reader it fails instead, nothing changed

create or replace function public.kb_book_closed(p_run bigint, p_limit int default 50) returns jsonb
language plpgsql stable security definer set search_path = '' as $$
declare v_open date := (select max(d.session) + 1 from kaibot.ledger_day d where d.run_id = p_run);  -- 0121: not closed yet
  v_changes jsonb := kaibot.symbol_changes(p_run);  -- 0132: null for almost every run
  v_names text[] := array(select n.value from jsonb_array_elements(v_changes) c, jsonb_each_text(c) n where n.key in ('old', 'new', 'cash'));  -- the stocks of those
  v_spun boolean := exists (select 1 from kaibot.event e where e.run_id = p_run and e.type = 'spin_off_adopted');  -- 0133: false for almost every run
begin
  if not kaibot.is_owner() then raise exception 'not authorised' using errcode = '42501'; end if;
  return coalesce((
  with pos_changed as materialized (  -- 0132: the stocks with a change, under the name of now; all others as they are
    select * from kaibot.positions_now(p_run, v_changes) where v_changes is not null
  ), ev_changed as materialized (
    select * from kaibot.events_now(p_run, v_changes) where v_changes is not null
  ), pos as not materialized (
    select p.run_id, p.session, p.strategy, p.symbol, p.qty, p.avg_cost, p.mark, p.opened_session, p.dividends,
           p.symbol as was, 0::bigint as at, 1::numeric as ratio, null::jsonb as costs, null::bigint as joined, null::bigint as line
      from kaibot.ledger_position p where p.run_id = p_run and p.symbol <> all (v_names)
    union all
    select p.run_id, p.session, p.strategy, p.symbol, p.qty, p.avg_cost, p.mark, p.opened_session, p.dividends, p.was, p.at, p.ratio, p.costs, p.joined, p.line
      from pos_changed p where v_changes is not null
  ), ev as not materialized (
    select e.id, e.run_id, e.type, e.ts, e.payload, e.payload->>'symbol' as was, 1::numeric as ratio from kaibot.event e
     where e.run_id = p_run and (v_changes is null or e.payload->>'symbol' <> all (v_names))
    union all
    select e.id, e.run_id, e.type, e.ts, e.payload, e.was, e.ratio from ev_changed e where v_changes is not null
  ), splits as (  -- 0122: each split booked for the run, and the first close that holds it
    select e.id, e.payload->>'symbol' as symbol, e.was, (e.payload->>'ratio')::numeric as ratio,
           coalesce((select min(l.session) from kaibot.ledger_day l where l.run_id = p_run and l.ts >= e.ts), 'infinity'::date) as booked
      from ev e
     where e.run_id = p_run and e.type = 'split_booked' and jsonb_typeof(e.payload->'ratio') = 'number'
       and (e.payload->>'ratio')::numeric > 0 and not e.payload ? 'credited'  -- shares credited after the sale came at no cost
  ), late as (  -- 0125: a dividend booked after the last close that held the stock, of a holding sold before the next one
    select w.rule, w.symbol, w.opened_session, w.booked, w.line, round(sum(greatest(w.usd - w.told, 0)), 2) as usd
      from (
        select p.strategy as rule, p.symbol, p.opened_session, p.line, b.booked, round(sum((e.payload->>'cash')::numeric * p.qty / t.qty), 4) as usd,
               coalesce((select greatest(n.dividends - p.dividends, 0) from pos n  -- a last row without shares may have it
                          where n.run_id = p_run and n.strategy = p.strategy and n.symbol = p.symbol and n.session = b.booked
                            and n.opened_session is not distinct from p.opened_session and n.line is not distinct from p.line), 0) as told
          from ev e
          cross join lateral (select min(l.session) as booked from kaibot.ledger_day l where l.run_id = p_run and l.ts >= e.ts) b
          cross join lateral (select max(l.session) as session from kaibot.ledger_day l where l.run_id = p_run and l.session < b.booked) v
          join pos p on p.run_id = p_run and p.session = v.session and p.symbol = e.payload->>'symbol' and p.qty > 0
           and (v_changes is null or (kaibot.symbol_now(v_changes, p.was, p.at, e.id)).symbol = e.was or coalesce(p.costs ? e.was, false))  -- 0132: the name of that day too
          cross join lateral (select sum(q.qty) as qty from pos q
                               where q.run_id = p_run and q.session = v.session and q.symbol = p.symbol and q.qty > 0
                                 and (v_changes is null or (kaibot.symbol_now(v_changes, q.was, q.at, e.id)).symbol = e.was or coalesce(q.costs ? e.was, false))) t
         where e.run_id = p_run and e.type = 'dividend_booked' and jsonb_typeof(e.payload->'cash') = 'number'
           and coalesce(e.payload->>'note', '') not like 'paid for shares no longer held%'  -- booked after the sale, to the cash alone
           and not exists (select 1 from pos n where n.run_id = p_run and n.strategy = p.strategy and n.symbol = p.symbol
                             and n.session = b.booked and n.qty > 0 and n.opened_session is not distinct from p.opened_session and n.line is not distinct from p.line)
         group by p.strategy, p.symbol, p.opened_session, p.line, b.booked, p.dividends) w
     group by 1, 2, 3, 4, 5
  )
  select jsonb_agg(c.obj order by c.closed_session desc, c.rule, c.symbol) from (
    select h.rule, h.symbol, h.closed_session, jsonb_build_object(
        'rule', h.rule, 'symbol', h.symbol, 'opened_session', h.opened_session, 'closed_session', h.closed_session,
        -- 0122: all sales of the holding, not its last one alone; `sales` has each order's own result
        'qty', trim_scale(y.qty + coalesce(x.early_qty, 0)),
        'avg_cost', case when x.early_qty is null then y.cost else round((y.cost * y.qty + x.early_cost) / (y.qty + x.early_qty), 6) end,
        'exit_px', case when x.early_qty is null then x.px else round((x.px * y.qty + x.early_usd) / (y.qty + x.early_qty), 6) end,
        'pnl_usd', case when x.px is null or y.cost is null or y.qty is null then null
                        else round((x.px - y.cost) * y.qty, 2) + coalesce(round(x.early_usd - x.early_cost, 2), 0) end,
        'dividends', h.dividends + coalesce((select sum(l.usd) from late l where l.rule = h.rule and l.symbol = h.symbol and l.booked = h.closed_session
                                               and l.opened_session is not distinct from h.opened_session and l.line is not distinct from h.line), 0), 'sales', x.sales,
        'days_held', case when h.opened_session is null then null else h.closed_session - h.opened_session end,
        'reason', coalesce(
          x.fill_reason,
          (select e.payload->'sell'->>h.symbol from ev e where e.run_id = p_run
             and e.type = 'multi_day_decision' and e.payload->>'strategy' = h.rule
             and e.payload->>'fill_session' = coalesce(x.fill_day, h.closed_session)::text order by e.id desc limit 1),
          x.flatten)) as obj
    from (
      select last.strategy as rule, last.symbol, last.opened_session, last.line,
             case when last.qty > 0 then last.was else held.was end as held_was, case when last.qty > 0 then last.at else held.at end as held_at,
             case when last.qty > 0 then last.qty else held.qty end as qty, case when last.qty > 0 then last.ratio else held.ratio end as ratio,
             case when last.qty > 0 then last.avg_cost else coalesce(held.avg_cost, nullif(last.avg_cost, 0)) end as avg_cost,
             greatest(last.dividends, coalesce(held.dividends, 0)) as dividends,
             -- the last close at which the holding still had shares (null: bought and sold within one session)
             case when last.qty > 0 then last.session else held.session end as held_session,
             case when last.qty > 0
               then (select min(d.session) from kaibot.ledger_day d where d.run_id = p_run and d.session > last.session)
               else last.session end as closed_session
      from (select distinct on (p.strategy, p.symbol, p.opened_session, p.line) p.*
            from pos p where p.run_id = p_run
            order by p.strategy, p.symbol, p.opened_session, p.line, p.session desc) last
      left join lateral (
        select p.qty, p.avg_cost, p.dividends, p.session, p.ratio, p.was, p.at from pos p
        where p.run_id = p_run and p.strategy = last.strategy and p.symbol = last.symbol
          and p.opened_session is not distinct from last.opened_session and p.line is not distinct from last.line and p.session < last.session and p.qty > 0
        order by p.session desc limit 1) held on not (last.qty > 0)
      where not exists (select 1 from pos n where n.run_id = p_run
                          and n.strategy = last.strategy and n.symbol = last.symbol
                          and n.opened_session is not distinct from last.opened_session and n.line is not distinct from last.line
                          and n.session > last.session)
    ) h
    left join lateral (
      with g as (
        select e.id, left(e.payload->>'coid', 80) as coid, b.booked, e.ts, b.day, (e.payload->>'qty')::numeric * e.ratio as qty,
          case when e.ratio = 1 then (e.payload->>'px')::numeric else (e.payload->>'px')::numeric / e.ratio end as px, null::text as flatten, true as counted, e.was,
          coalesce(nullif(coalesce(e.payload->>'exit_reason', e.payload->>'reason'), ''),
            case when e.payload->>'coid' like 'kbdm-%' or e.payload->>'coid' like 'kbwd-%' then 'failsafe_stop' end,
            case when coalesce(nullif(e.payload->>'purpose', ''),
                   (string_to_array(e.payload->>'coid', '-'))[cardinality(string_to_array(e.payload->>'coid', '-')) - 1])
                 in ('stop', 'flatten')
              then coalesce(nullif(e.payload->>'purpose', ''),
                   (string_to_array(e.payload->>'coid', '-'))[cardinality(string_to_array(e.payload->>'coid', '-')) - 1]) end,
            kaibot.sold_why(p_run, h.rule, e.was, b.day, coalesce(nullif(e.payload->>'purpose', ''),
                   (string_to_array(e.payload->>'coid', '-'))[cardinality(string_to_array(e.payload->>'coid', '-')) - 1]), e.id)) as reason  -- 0133
        from ev e
          cross join lateral (select (coalesce(kaibot.results_ts(e.payload->>'ts'), e.ts) at time zone 'America/New_York')::date as day) t
          cross join lateral (select t.day, coalesce((select min(l.session) from kaibot.ledger_day l where l.run_id = p_run and l.ts >= e.ts),
                                                     greatest(t.day, v_open)) as booked) b
        where e.run_id = p_run and e.type = 'multi_day_fill' and e.payload->>'side' = 'sell'
          and e.payload->>'strategy' = h.rule and e.payload->>'symbol' = h.symbol
          and jsonb_typeof(e.payload->'qty') = 'number' and jsonb_typeof(e.payload->'px') = 'number'
          and b.booked <= h.closed_session
          and (b.booked > coalesce(h.held_session, h.opened_session - 1, h.closed_session - 1)
               -- 0122: an earlier sale of the same holding; on its first day only one made after its purchase
               or b.booked > h.opened_session or b.booked = h.opened_session and exists (
                 select 1 from ev o where o.run_id = p_run and o.type = 'multi_day_fill' and o.id < e.id
                    and o.payload->>'side' = 'buy' and o.payload->>'strategy' = h.rule and o.payload->>'symbol' = h.symbol
                    and (o.ts at time zone 'America/New_York')::date = h.opened_session))
        union all
        -- 0067: a sale the watchdog (or a fail-safe) made, booked to this rule's sleeve (payload sleeves {rule: shares})
        select e.id, left(e.payload->>'client_order_id', 80), b.booked, e.ts, b.day, (e.payload->'sleeves'->>h.rule)::numeric * e.ratio,
          case when e.ratio = 1 then (e.payload->>'px')::numeric else (e.payload->>'px')::numeric / e.ratio end, null::text, true, e.was, 'watchdog_close'
        from ev e
          cross join lateral (select (coalesce(kaibot.results_ts(e.payload->>'ts'), e.ts) at time zone 'America/New_York')::date as day) t
          cross join lateral (select t.day, coalesce((select min(l.session) from kaibot.ledger_day l where l.run_id = p_run and l.ts >= e.ts),
                                                     greatest(t.day, v_open)) as booked) b
        where e.run_id = p_run and e.type = 'watchdog_close_booked' and e.payload->>'symbol' = h.symbol
          and jsonb_typeof(e.payload->'sleeves') = 'object' and jsonb_typeof(e.payload->'sleeves'->h.rule) = 'number'
          and jsonb_typeof(e.payload->'px') = 'number'
          and b.booked <= h.closed_session
          and (b.booked > coalesce(h.held_session, h.opened_session - 1, h.closed_session - 1)
               -- 0122: an earlier sale of the same holding; on its first day only one made after its purchase
               or b.booked > h.opened_session or b.booked = h.opened_session and exists (
                 select 1 from ev o where o.run_id = p_run and o.type = 'multi_day_fill' and o.id < e.id
                    and o.payload->>'side' = 'buy' and o.payload->>'strategy' = h.rule and o.payload->>'symbol' = h.symbol
                    and (o.ts at time zone 'America/New_York')::date = h.opened_session))
          and not exists (select 1 from ev m where m.run_id = p_run and m.type = 'multi_day_fill'
                            and m.payload->>'coid' = e.payload->>'client_order_id')
        union all
        select e.id, null::text, null::date, e.ts, null::date, h.qty,
          case when e.ratio = 1 then (e.payload->>'px')::numeric else (e.payload->>'px')::numeric / e.ratio end, e.payload->>'reason', false, null::text, null::text
        from ev e where e.run_id = p_run and e.type = 'multi_day_sold'
          and e.payload->'keys' ? (h.rule || '|' || h.symbol)
          and (e.ts at time zone 'America/New_York')::date = h.closed_session
      ), f as (
        -- `closing`: of the last part. `later`: the splits between this sale and the last one, so that all shares count alike.
        -- `cost`: what a share cost at the last close before this sale, through the splits since that close
        select g.*, g.booked is null or g.booked > coalesce(h.held_session, h.opened_session - 1, h.closed_session - 1) as closing,
          coalesce((select round(exp(sum(ln(s.ratio))), 12) from splits s where s.symbol = h.symbol and s.id > g.id and (v_changes is null or g.was is null or (kaibot.symbol_now(v_changes, g.was, g.id, s.id)).symbol = s.was)
                      and s.id < (select max(z.id) from g z where z.counted)), 1) as later,
          coalesce(case when g.id < before.joined then coalesce((before.costs->>g.was)::numeric, before.avg_cost) else before.avg_cost end / coalesce((select round(exp(sum(ln(s.ratio))), 12) from splits s where s.symbol = h.symbol
                      and s.booked > before.session and s.id < g.id
                      and (v_changes is null or (kaibot.symbol_now(v_changes, before.was, before.at, s.id)).symbol = s.was or coalesce(before.costs ? s.was, false))), 1), since.avg_cost, h.avg_cost) as cost
        from g
        left join lateral (
          select case when v_spun then kaibot.cost_after_spin_off(p_run, v_changes, p.session, p.was, p.at, p.avg_cost, g.id) else p.avg_cost end as avg_cost,  -- 0133
                 p.session, p.symbol, p.was, p.at, p.costs, p.joined from pos p
          where p.run_id = p_run and p.strategy = h.rule and p.symbol = h.symbol and p.opened_session is not distinct from h.opened_session and p.line is not distinct from h.line
            and p.session < g.booked and p.qty > 0 order by p.session desc limit 1) before on true
        left join lateral (
          select p.avg_cost from pos p
          where p.run_id = p_run and p.strategy = h.rule and p.symbol = h.symbol and p.opened_session is not distinct from h.opened_session and p.line is not distinct from h.line
            and p.session >= g.booked and p.avg_cost > 0 order by p.session limit 1) since on true
        where g.qty > 0 and g.px > 0
          -- 0132: not the sale of another stock that has this name only now
          and (g.was is null or before.session is null or before.was = g.was and g.was <> all (v_names) or coalesce(before.costs ? g.was, false)
               or (kaibot.symbol_now(v_changes, before.was, before.at, g.id)).symbol = g.was)
      )
      -- 0140 (R57-WEB-2): the sales themselves; `multi_day_sold` repeats one of them with all shares, and stands in only where no fill of the last part is known
      select coalesce(sum(f.qty * f.px) filter (where f.closing and f.counted) / nullif(sum(f.qty * f.later) filter (where f.closing and f.counted), 0),
                      sum(f.qty * f.px) filter (where f.closing) / nullif(sum(f.qty * f.later) filter (where f.closing), 0)) as px,
             sum(f.qty * f.later) filter (where f.counted and f.closing) as sold_qty,
             max(f.flatten) as flatten, max(f.day) filter (where f.closing) as fill_day,
             (array_agg(f.reason order by f.reason in ('rank', 'trend', 'gap', 'universe'), f.ts) filter (where f.reason not in ('resize', 'half_stop', 'half_profit', 'third_profit') and f.closing))[1] as fill_reason,  -- 0133: a part sold is not what closed it, and what sold the rest of a weekly sale is
             sum(f.qty * f.later) filter (where not f.closing) as early_qty, sum(f.qty * f.px) filter (where not f.closing) as early_usd,
             sum(f.qty * f.cost) filter (where not f.closing) as early_cost, max(f.id) filter (where f.counted) as last_id,
             (select coalesce(jsonb_agg(jsonb_build_object('coid', o.coid, 'session', o.day, 'qty', o.qty, 'pnl_usd', o.usd) order by o.id), '[]'::jsonb)
                from (select q.coid, max(q.day) as day, max(q.id) as id, trim_scale(sum(q.qty * q.later)) as qty,
                             round(sum(q.qty * (q.px - q.cost)), 2) as usd
                        from f q where q.counted group by q.coid, case when q.coid is null then q.id end) o) as sales
      from f
    ) x on true
    cross join lateral (
      -- the last part's cost and shares, through a split between the last close that held them and their sale
      -- 0133: and a spin-off
      select case when r.ratio is null then r.avg_cost else r.avg_cost / r.ratio end as cost,
             case when r.ratio is null and h.ratio <> 1 then coalesce(x.sold_qty, h.qty)  -- 0132: a merger's fraction is paid in cash
                  when r.ratio is null then coalesce(h.qty, x.sold_qty) else coalesce(x.sold_qty, h.qty * r.ratio) end as qty
      from (select round(exp(sum(ln(s.ratio))), 12) as ratio, case when v_spun then kaibot.cost_after_spin_off(p_run, v_changes, h.held_session, h.held_was, h.held_at, h.avg_cost, x.last_id) else h.avg_cost end as avg_cost from splits s
             where s.symbol = h.symbol and s.booked > h.held_session and s.id < x.last_id
               and (v_changes is null or (kaibot.symbol_now(v_changes, h.held_was, h.held_at, s.id)).symbol = s.was)) r
    ) y
    where h.closed_session is not null
      and coalesce(y.qty, x.early_qty) is not null  -- 0136: a buy that was planned and never made leaves a row without shares: no holding
    order by h.closed_session desc, h.rule, h.symbol
    limit greatest(coalesce(p_limit, 50), 0)
  ) c), '[]'::jsonb);
end $$;

commit;
