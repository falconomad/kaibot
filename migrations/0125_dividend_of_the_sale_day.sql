-- 0125 (frontend, 26 Dec 2026; audit loop, R11-APP-3): a stock sold on its ex-dividend day keeps that dividend.
--
-- Status (applied or pending): docs/ops/migrations_pending.md.
-- After 0122 (refused without it). Independent of 0123 and 0124: it replaces nothing that they replace. Before or after the
-- website and the apps: no key of an answer changes, only the figure.
--
-- What changes. Two read functions; every signature, right and key of their answers stays.
-- kb_book_closed and kb_results read a holding's dividends from its rows of the daily closes. The engine books a dividend
-- in the morning of its ex-date; a stock sold that same day has no row after it, so its dividend was in the pot and in the
-- cash but in no stock. Now the `dividend_booked` events between the last close that held the stock and the close after its sale
-- count too (shared by the shares each rule held, as the engine does). A dividend that the engine could only book to the
-- cash, after the sale, stays there.
-- No table, constraint or row changes. Any time, also while the engine runs (it calls neither). Changes no order, size, price
-- or stop. Creates no trial.
--
-- Check after applying (read-only):
--   select count(*) from pg_proc where proname in ('kb_book_closed', 'kb_results') and prosrc like '%dividend_booked%';  -- 2
--   select has_function_privilege('anon', 'public.kb_book_closed(bigint, integer)', 'execute');                         -- false

begin;

-- #1519 (audit 6 B6-3): refuses to run over a database that already has a later migration, so re-running this
-- file can never put back older function bodies (docs/ops/migrations_pending.md, "Never").
do $kb_level$
declare lvl integer;
begin
  if to_regprocedure('public.kb_schema_level()') is not null then
    execute 'select public.kb_schema_level()' into lvl;
    if lvl > 125 then
      raise exception '0125 is older than this database (schema level %): an applied migration is never run again (#1519)', lvl;
    end if;
  end if;
end
$kb_level$;

do $kb_need$
begin
  if (select count(*) from pg_catalog.pg_proc where pronamespace = 'public'::regnamespace
        and proname in ('kb_book_closed', 'kb_results') and prosrc like '%split_booked%') <> 2 then
    raise exception '0125 needs 0122: apply it first';
  end if;
end
$kb_need$;

-- 0122's body; the dividend of the sale's day
create or replace function public.kb_book_closed(p_run bigint, p_limit int default 50) returns jsonb
language plpgsql stable security definer set search_path = '' as $$
declare v_open date := (select max(d.session) + 1 from kaibot.ledger_day d where d.run_id = p_run);  -- 0121: not closed yet
begin
  if not kaibot.is_owner() then raise exception 'not authorised' using errcode = '42501'; end if;
  return coalesce((
  with splits as (  -- 0122: each split booked for the run, and the first close that holds it
    select e.id, e.payload->>'symbol' as symbol, (e.payload->>'ratio')::numeric as ratio,
           coalesce((select min(l.session) from kaibot.ledger_day l where l.run_id = p_run and l.ts >= e.ts), 'infinity'::date) as booked
      from kaibot.event e
     where e.run_id = p_run and e.type = 'split_booked' and jsonb_typeof(e.payload->'ratio') = 'number'
       and (e.payload->>'ratio')::numeric > 0 and not e.payload ? 'credited'  -- shares credited after the sale came at no cost
  ), late as (  -- 0125: a dividend booked after the last close that held the stock, of a holding sold before the next one
    select w.rule, w.symbol, w.opened_session, w.booked, round(sum(greatest(w.usd - w.told, 0)), 2) as usd
      from (
        select p.strategy as rule, p.symbol, p.opened_session, b.booked, round(sum((e.payload->>'cash')::numeric * p.qty / t.qty), 4) as usd,
               coalesce((select greatest(n.dividends - p.dividends, 0) from kaibot.ledger_position n  -- a last row without shares may have it
                          where n.run_id = p_run and n.strategy = p.strategy and n.symbol = p.symbol and n.session = b.booked
                            and n.opened_session is not distinct from p.opened_session), 0) as told
          from kaibot.event e
          cross join lateral (select min(l.session) as booked from kaibot.ledger_day l where l.run_id = p_run and l.ts >= e.ts) b
          cross join lateral (select max(l.session) as session from kaibot.ledger_day l where l.run_id = p_run and l.session < b.booked) v
          join kaibot.ledger_position p on p.run_id = p_run and p.session = v.session and p.symbol = e.payload->>'symbol' and p.qty > 0
          cross join lateral (select sum(q.qty) as qty from kaibot.ledger_position q
                               where q.run_id = p_run and q.session = v.session and q.symbol = p.symbol and q.qty > 0) t
         where e.run_id = p_run and e.type = 'dividend_booked' and jsonb_typeof(e.payload->'cash') = 'number'
           and coalesce(e.payload->>'note', '') not like 'paid for shares no longer held%'  -- booked after the sale, to the cash alone
           and not exists (select 1 from kaibot.ledger_position n where n.run_id = p_run and n.strategy = p.strategy and n.symbol = p.symbol
                             and n.session = b.booked and n.qty > 0 and n.opened_session is not distinct from p.opened_session)
         group by p.strategy, p.symbol, p.opened_session, b.booked, p.dividends) w
     group by 1, 2, 3, 4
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
                                               and l.opened_session is not distinct from h.opened_session), 0), 'sales', x.sales,
        'days_held', case when h.opened_session is null then null else h.closed_session - h.opened_session end,
        'reason', coalesce(
          x.fill_reason,
          (select e.payload->'sell'->>h.symbol from kaibot.event e where e.run_id = p_run
             and e.type = 'multi_day_decision' and e.payload->>'strategy' = h.rule
             and e.payload->>'fill_session' = coalesce(x.fill_day, h.closed_session)::text order by e.id desc limit 1),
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
      with g as (
        select e.id, left(e.payload->>'coid', 80) as coid, b.booked, e.ts, b.day, (e.payload->>'qty')::numeric as qty, (e.payload->>'px')::numeric as px, null::text as flatten, true as counted,
          coalesce(nullif(coalesce(e.payload->>'exit_reason', e.payload->>'reason'), ''),
            case when e.payload->>'coid' like 'kbdm-%' or e.payload->>'coid' like 'kbwd-%' then 'failsafe_stop' end,
            case when coalesce(nullif(e.payload->>'purpose', ''),
                   (string_to_array(e.payload->>'coid', '-'))[cardinality(string_to_array(e.payload->>'coid', '-')) - 1])
                 in ('stop', 'flatten')
              then coalesce(nullif(e.payload->>'purpose', ''),
                   (string_to_array(e.payload->>'coid', '-'))[cardinality(string_to_array(e.payload->>'coid', '-')) - 1]) end) as reason
        from kaibot.event e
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
                 select 1 from kaibot.event o where o.run_id = p_run and o.type = 'multi_day_fill' and o.id < e.id
                    and o.payload->>'side' = 'buy' and o.payload->>'strategy' = h.rule and o.payload->>'symbol' = h.symbol
                    and (o.ts at time zone 'America/New_York')::date = h.opened_session))
        union all
        -- 0067: a sale the watchdog (or a fail-safe) made, booked to this rule's sleeve (payload sleeves {rule: shares})
        select e.id, left(e.payload->>'client_order_id', 80), b.booked, e.ts, b.day, (e.payload->'sleeves'->>h.rule)::numeric, (e.payload->>'px')::numeric, null::text, true, 'watchdog_close'
        from kaibot.event e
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
                 select 1 from kaibot.event o where o.run_id = p_run and o.type = 'multi_day_fill' and o.id < e.id
                    and o.payload->>'side' = 'buy' and o.payload->>'strategy' = h.rule and o.payload->>'symbol' = h.symbol
                    and (o.ts at time zone 'America/New_York')::date = h.opened_session))
          and not exists (select 1 from kaibot.event m where m.run_id = p_run and m.type = 'multi_day_fill'
                            and m.payload->>'coid' = e.payload->>'client_order_id')
        union all
        select e.id, null::text, null::date, e.ts, null::date, h.qty, (e.payload->>'px')::numeric, e.payload->>'reason', false, null::text
        from kaibot.event e where e.run_id = p_run and e.type = 'multi_day_sold'
          and e.payload->'keys' ? (h.rule || '|' || h.symbol)
          and (e.ts at time zone 'America/New_York')::date = h.closed_session
      ), f as (
        -- `closing`: of the last part. `later`: the splits between this sale and the last one, so that all shares count alike.
        -- `cost`: what a share cost at the last close before this sale, through the splits since that close
        select g.*, g.booked is null or g.booked > coalesce(h.held_session, h.opened_session - 1, h.closed_session - 1) as closing,
          coalesce((select round(exp(sum(ln(s.ratio))), 12) from splits s where s.symbol = h.symbol and s.id > g.id
                      and s.id < (select max(z.id) from g z where z.counted)), 1) as later,
          coalesce(before.avg_cost / coalesce((select round(exp(sum(ln(s.ratio))), 12) from splits s where s.symbol = h.symbol
                      and s.booked > before.session and s.id < g.id), 1), since.avg_cost, h.avg_cost) as cost
        from g
        left join lateral (
          select p.avg_cost, p.session from kaibot.ledger_position p
          where p.run_id = p_run and p.strategy = h.rule and p.symbol = h.symbol and p.opened_session is not distinct from h.opened_session
            and p.session < g.booked and p.qty > 0 order by p.session desc limit 1) before on true
        left join lateral (
          select p.avg_cost from kaibot.ledger_position p
          where p.run_id = p_run and p.strategy = h.rule and p.symbol = h.symbol and p.opened_session is not distinct from h.opened_session
            and p.session >= g.booked and p.avg_cost > 0 order by p.session limit 1) since on true
        where g.qty > 0 and g.px > 0
      )
      select sum(f.qty * f.px) filter (where f.closing) / nullif(sum(f.qty * f.later) filter (where f.closing), 0) as px,
             sum(f.qty * f.later) filter (where f.counted and f.closing) as sold_qty,
             max(f.flatten) as flatten, max(f.day) filter (where f.closing) as fill_day,
             (array_agg(f.reason order by f.ts) filter (where f.reason is not null and f.closing))[1] as fill_reason,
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
      select case when r.ratio is null then h.avg_cost else h.avg_cost / r.ratio end as cost,
             case when r.ratio is null then coalesce(h.qty, x.sold_qty) else coalesce(x.sold_qty, h.qty * r.ratio) end as qty
      from (select round(exp(sum(ln(s.ratio))), 12) as ratio from splits s
             where s.symbol = h.symbol and s.booked > h.held_session and s.id < x.last_id) r
    ) y
    where h.closed_session is not null
    order by h.closed_session desc, h.rule, h.symbol
    limit greatest(coalesce(p_limit, 50), 0)
  ) c), '[]'::jsonb);
end $$;

-- 0122's body; the dividend of the sale's day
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
  with splits as (  -- 0122: each split booked for the run, and the first close that holds it
    select e.id, e.payload->>'symbol' as symbol, (e.payload->>'ratio')::numeric as ratio,
           coalesce((select min(l.session) from kaibot.ledger_day l where l.run_id = p_run and l.ts >= e.ts), 'infinity'::date) as booked
      from kaibot.event e
     where e.run_id = p_run and e.type = 'split_booked' and jsonb_typeof(e.payload->'ratio') = 'number'
       and (e.payload->>'ratio')::numeric > 0 and not e.payload ? 'credited'  -- shares credited after the sale came at no cost
  ), late as (  -- 0125: a dividend booked after the last close that held the stock, of a holding sold before the next one
    select w.rule, w.symbol, w.opened_session, w.booked, round(sum(greatest(w.usd - w.told, 0)), 2) as usd
      from (
        select p.strategy as rule, p.symbol, p.opened_session, b.booked, round(sum((e.payload->>'cash')::numeric * p.qty / t.qty), 4) as usd,
               coalesce((select greatest(n.dividends - p.dividends, 0) from kaibot.ledger_position n  -- a last row without shares may have it
                          where n.run_id = p_run and n.strategy = p.strategy and n.symbol = p.symbol and n.session = b.booked
                            and n.opened_session is not distinct from p.opened_session), 0) as told
          from kaibot.event e
          cross join lateral (select min(l.session) as booked from kaibot.ledger_day l where l.run_id = p_run and l.ts >= e.ts) b
          cross join lateral (select max(l.session) as session from kaibot.ledger_day l where l.run_id = p_run and l.session < b.booked) v
          join kaibot.ledger_position p on p.run_id = p_run and p.session = v.session and p.symbol = e.payload->>'symbol' and p.qty > 0
          cross join lateral (select sum(q.qty) as qty from kaibot.ledger_position q
                               where q.run_id = p_run and q.session = v.session and q.symbol = p.symbol and q.qty > 0) t
         where e.run_id = p_run and e.type = 'dividend_booked' and jsonb_typeof(e.payload->'cash') = 'number'
           and coalesce(e.payload->>'note', '') not like 'paid for shares no longer held%'  -- booked after the sale, to the cash alone
           and not exists (select 1 from kaibot.ledger_position n where n.run_id = p_run and n.strategy = p.strategy and n.symbol = p.symbol
                             and n.session = b.booked and n.qty > 0 and n.opened_session is not distinct from p.opened_session)
         group by p.strategy, p.symbol, p.opened_session, b.booked, p.dividends) w
     group by 1, 2, 3, 4
  ), ord as (
    select coalesce(e.payload->>'coid', 'event-' || e.id) as oid, min(e.id) as eid, e.payload->>'strategy' as rule,
           e.payload->>'symbol' as symbol, e.payload->>'side' as side,
           (coalesce(kaibot.results_ts(e.payload->>'ts'), e.ts) at time zone 'America/New_York')::date as session,
           (select min(l.session) from kaibot.ledger_day l where l.run_id = p_run and l.ts >= e.ts) as booked,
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
       and (select min(l.session) from kaibot.ledger_day l where l.run_id = p_run and l.ts >= e.ts) between v_first and v_last
     group by 1, 3, 4, 5, 6, 7
    union all
    select (e.payload->>'client_order_id') || '|' || s.key, e.id, s.key, e.payload->>'symbol', 'sell',
           (coalesce(kaibot.results_ts(e.payload->>'ts'), e.ts) at time zone 'America/New_York')::date,
           (select min(l.session) from kaibot.ledger_day l where l.run_id = p_run and l.ts >= e.ts), s.value::text::numeric, (e.payload->>'px')::numeric,
           'watchdog_close'
      from kaibot.event e, jsonb_each(case when jsonb_typeof(e.payload->'sleeves') = 'object'
                                           then e.payload->'sleeves' else '{}'::jsonb end) s
     where e.run_id = p_run and e.type = 'watchdog_close_booked' and jsonb_typeof(s.value) = 'number'
       and s.value::text::numeric > 0 and jsonb_typeof(e.payload->'px') = 'number' and (e.payload->>'px')::numeric > 0
       and coalesce(e.payload->>'symbol', '') <> ''
       and (select min(l.session) from kaibot.ledger_day l where l.run_id = p_run and l.ts >= e.ts) between v_first and v_last
       and not exists (select 1 from kaibot.event m where m.run_id = p_run and m.type = 'multi_day_fill'
                         and m.payload->>'coid' = e.payload->>'client_order_id')
  ), ordx as (
    select o.*,
      held.avg_cost,
      case when o.side = 'sell' and held.avg_cost is not null then round((o.px - held.avg_cost) * o.qty, 2) end as pnl_usd,
      case when o.side = 'sell' then not exists (
        select 1 from kaibot.ledger_position p where p.run_id = p_run and p.strategy = o.rule and p.symbol = o.symbol
           and p.session = o.booked and p.qty > 0) end as closed,
      case when o.side = 'sell' then coalesce(o.fill_reason,
        (select d.payload->'sell'->>o.symbol from kaibot.event d where d.run_id = p_run
            and d.type = 'multi_day_decision' and d.payload->>'strategy' = o.rule
            and d.payload->>'fill_session' = o.session::text order by d.id desc limit 1)) end as reason
    from ord o
    left join lateral (
      -- 0122: what a share cost at the last close before the sale, through the splits booked since
      select coalesce(round(p.avg_cost / (select round(exp(sum(ln(s.ratio))), 12) from splits s
                              where s.symbol = o.symbol and s.booked > p.session and s.id < o.eid), 6), p.avg_cost) as avg_cost
        from kaibot.ledger_position p
       where p.run_id = p_run and p.strategy = o.rule and p.symbol = o.symbol and p.session < o.booked and p.qty > 0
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
      'sold', (select count(*) from ordx o where o.side = 'sell' and o.booked between w.week_of and w.week_of + 6),
      'bought', (select count(*) from ordx o where o.side = 'buy' and o.booked between w.week_of and w.week_of + 6),
      'sales', coalesce((select jsonb_agg(jsonb_build_object('rule', o.rule, 'symbol', o.symbol, 'session', o.session,
           'qty', o.qty, 'avg_px', round(o.px, 4), 'avg_cost', o.avg_cost, 'pnl_usd', o.pnl_usd, 'closed', o.closed,
           'reason', o.reason) order by o.session, o.symbol)
         from ordx o where o.side = 'sell' and o.booked between w.week_of and w.week_of + 6), '[]'::jsonb),
      'buys', coalesce((select jsonb_agg(jsonb_build_object('rule', o.rule, 'symbol', o.symbol, 'session', o.session,
           'qty', o.qty, 'avg_px', round(o.px, 4)) order by o.session, o.symbol)
         from ordx o where o.side = 'buy' and o.booked between w.week_of and w.week_of + 6), '[]'::jsonb))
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
         select coalesce(sum(h.last_div - coalesce(h.start_div, 0)), 0) + coalesce((select sum(l.usd) from late l
                  where l.symbol = k.symbol and l.booked between v_first and v_last), 0) as div from (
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

commit;
