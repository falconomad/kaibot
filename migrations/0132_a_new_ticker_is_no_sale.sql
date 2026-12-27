-- 0132 (frontend, 27 Dec 2026; audit loop, R28-APP-1, R29-APP-1, R29-APP-2): a held stock whose ticker changes is not a sale; one taken over for cash is.
--
-- Status (applied or pending): docs/ops/migrations_pending.md.
-- After 0131 (refused without it). Before or after the website, the apps and the engine: one key is new, kb_book's `spin_offs`, and only a
-- run that had a spin-off gets it (an older page does not read it).
--
-- What changes. When a held stock gets another ticker, or its company is taken over for shares, the engine books it (same cost, one
-- `symbol_change_adopted`) and writes its rows under the new name from then on. The functions behind Results and the closed holdings
-- looked for a holding by its name, so the old name read as sold at a loss of 100% and the new one as a gain out of nothing.
-- They read a holding, its orders, dividends and splits under the name it has now:
--   kb_book_closed, kb_results   0125's bodies
--   kb_results_orders            0121's body   (the page adds up its stocks from these three: the orders, the book at the close
--   kb_book                      0129's body    before the period and the latest one, and the closed holdings)
-- A held stock taken over for cash is a sale at that price. The engine books it to its ledger and says it in one event, `cash_merger_booked`,
-- without a `multi_day_fill`, so the stock was gone from these four without a sale (Results showed no stock figures at all), and from
--   kb_statement, kb_tape        0121's bodies (the monthly statement with its CSV files, and Activity)
-- They read that event as the sale it is, in old runs too, and count it once if the engine writes a fill for the same shares as well.
-- A spin-off moves a part of what its parent cost to the new stock: kb_results counts it so, and kb_book lists it (`spin_offs`) for the page,
-- which adds up its stocks itself. Before, the parent showed a loss and the new stock a gain out of nothing.
-- After a merger the shares held before it are given in the shares that came for them, their price to match, as after a split; an order
-- of before in Results keeps its own shares and price. Activity and the statement name a stock as it was called that day, as before.
-- Five helpers are new, for these six only: kaibot.symbol_changes, kaibot.symbol_now, kaibot.positions_now, kaibot.takeover_sales and
-- kaibot.events_now. A run without such a change, takeover or spin-off reads the same rows as before and gets the same answer, to the byte.
-- A ticker that another company gets later is another stock: a change counts for what was booked before it, a holding sold before another
-- one got its name stays a holding of its own, and a dividend or a split counts for the stock that had the name that day.
-- The six keep their signatures and rights. No table, index, view, column or row changes. Any time, also while the engine runs (it
-- calls none of it). Changes no order, size, price or stop. Creates no trial.
--
-- Check after applying (read-only):
--   select count(*) from pg_proc where proname in ('kb_book_closed', 'kb_results', 'kb_results_orders', 'kb_book', 'kb_statement', 'kb_tape') and prosrc like '%symbol_changes%';  -- 6
--   select has_function_privilege('authenticated', 'kaibot.positions_now(bigint, jsonb, date)', 'execute');  -- false
--   select has_function_privilege('anon', 'public.kb_results(bigint, date, date)', 'execute');              -- false

begin;

do $kb_level$
declare lvl integer;
begin
  if to_regprocedure('public.kb_schema_level()') is not null then
    execute 'select public.kb_schema_level()' into lvl;
    if lvl > 132 then
      raise exception '0132 is older than this database (schema level %): an applied migration is never run again (#1519)', lvl;
    end if;
  end if;
end
$kb_level$;

do $kb_need$
begin
  if not exists (select 1 from pg_proc p where p.oid = to_regprocedure('kaibot.notify_handle(bigint, timestamptz)') and p.prosrc like '%no buys as it stands%') then
    raise exception '0132 needs 0131: apply it first';
  end if;
end
$kb_need$;

set local lock_timeout = '5s';  -- as every file: behind a long reader it fails instead, nothing changed

-- ---------- 1) the names a run's stocks have had ----------
-- the changes the engine booked, oldest first; null: none. `day`: New York's; `ratio`: the new shares for each old one.
-- R29-APP-1: a stock taken over for cash stands here too, as `cash` (it changes no name): its sale is in no fill
create or replace function kaibot.symbol_changes(p_run bigint) returns jsonb
language sql stable set search_path = '' as $$
  select jsonb_agg(case when e.type = 'cash_merger_booked' then jsonb_build_object('id', e.id, 'day', (e.ts at time zone 'America/New_York')::date, 'cash', e.payload->>'symbol')
      else jsonb_build_object('id', e.id, 'day', (e.ts at time zone 'America/New_York')::date, 'old', e.payload->>'symbol', 'new', e.payload->>'new_symbol',
      'ratio', case when e.payload->>'kind' = 'stock_merger' and jsonb_typeof(e.payload->'ratio') = 'number' and (e.payload->>'ratio')::numeric > 0
                    then (e.payload->>'ratio')::numeric else 1 end) end order by e.id)
    from kaibot.event e
   where e.run_id = p_run and e.payload->>'symbol' <> ''
     and (e.type = 'cash_merger_booked' or e.type = 'symbol_change_adopted' and e.payload->>'new_symbol' <> '' and e.payload->>'symbol' <> e.payload->>'new_symbol')
     and e.type in ('cash_merger_booked', 'symbol_change_adopted')
$$;

-- the name that `p_symbol` of just after event `p_from` had after event `p_to` (null: has now), and the shares that one share became
create or replace function kaibot.symbol_now(p_changes jsonb, p_symbol text, p_from bigint, p_to bigint default null, out symbol text, out ratio numeric)
language plpgsql immutable set search_path = '' as $$
declare c record;
begin
  symbol := p_symbol; ratio := 1;
  for c in select x.id, x.old, x.new, x.ratio from jsonb_to_recordset(p_changes) x(id bigint, old text, new text, ratio numeric)
            where x.id > p_from and (p_to is null or x.id <= p_to) order by x.id loop
    if c.old = symbol then symbol := c.new; ratio := ratio * c.ratio; end if;
  end loop;
end $$;

-- the rows of the daily closes of the stocks that had or got another name, under the names of now. `was`: the name in the row; `at`: the last change the
-- row knows; `ratio`: shares now for one share of the row. Two stocks that became one while both were held are one row, with what a
-- share of each cost in `costs`, until the change `joined`. `line`: of a holding that was sold before another stock the rule held got its
-- name, that change; null for all others
create or replace function kaibot.positions_now(p_run bigint, p_changes jsonb, p_session date default null)
returns table (run_id bigint, session date, strategy text, symbol text, qty numeric, avg_cost numeric, mark numeric, priced boolean, opened_session date,
  dividends numeric, stop_px numeric, stop_state text, was text, at bigint, ratio numeric, costs jsonb, joined bigint, line bigint)
language sql stable set search_path = '' as $$
  with c as materialized (
    select x.* from jsonb_to_recordset(p_changes) x(id bigint, day date, old text, new text, ratio numeric, cash text)
  ), rows as materialized (
    -- a row of the day of the change under the old name is of before it, unless its shares were bought that day
    select p.*, coalesce((select max(c.id) from c where c.day < p.session
                            or c.day = p.session and p.qty > 0 and p.opened_session >= p.session), 0) as at
      from kaibot.ledger_position p
     where p.run_id = p_run and (p_session is null or p.session = p_session) and p.symbol in (select x.n from c, unnest(array[c.old, c.new, c.cash]) x(n) where x.n is not null)
  ), named as (
    select r.*, coalesce(n.symbol, r.symbol) as now, coalesce(n.ratio, 1) as ratio, coalesce(n.that_day, r.symbol) as that_day
      from rows r left join lateral (
        select x.symbol, x.ratio, (kaibot.symbol_now(p_changes, r.symbol, r.at, coalesce((select max(c.id) from c where c.day <= r.session), 0))).symbol as that_day
          from kaibot.symbol_now(p_changes, r.symbol, r.at) x where exists (select 1 from c where c.old = r.symbol)) n on true
  ), joins as materialized (
    -- the rule held the old name at the last close before; `both`: the other one too: the ledger goes on with that one's first day
    select c.id, c.day, c.old, c.new, a.strategy, a.opened_session as from_day, b.opened_session as to_day, b.run_id is not null as both
      from c join lateral (
        select distinct on (p.strategy) p.strategy, p.session, p.opened_session from kaibot.ledger_position p
         where p.run_id = p_run and p.symbol = c.old and p.qty > 0 and p.session <= c.day
            and p.session >= coalesce((select max(l.session) from kaibot.ledger_day l where l.run_id = p_run and l.session < c.day), c.day) order by p.strategy, p.session desc) a on true
      left join kaibot.ledger_position b on b.run_id = p_run and b.strategy = a.strategy and b.symbol = c.new and b.session = a.session and b.qty > 0
  ), held as (
    select n.*, j.id as joined, gone.id as line, case when j.id is null then n.opened_session else j.to_day end as opened
      from named n
      left join lateral (select j.id, j.to_day from joins j
                          where j.both and j.strategy = n.strategy and j.id > n.at and j.from_day is not distinct from n.opened_session
                            and (kaibot.symbol_now(p_changes, n.symbol, n.at, j.id - 1)).symbol = j.old order by j.id desc limit 1) j on true
      left join lateral (select min(j.id) as id from joins j
                          where not j.both and j.strategy = n.strategy and j.id > n.at and n.session < j.day
                            and (kaibot.symbol_now(p_changes, n.symbol, n.at, j.id - 1)).symbol = j.new) gone on true
     -- the day's rows were written again under the new name: the old one says nothing any more
     where n.that_day = n.symbol or not exists (select 1 from rows o where o.session = n.session and o.strategy = n.strategy and o.symbol = n.that_day)
  )
  select p_run, h.session, h.strategy, h.now, sum(h.qty * h.ratio),
         case when count(*) = 1 then min(case when h.ratio = 1 then h.avg_cost else round(h.avg_cost / h.ratio, 6) end)
              else round(coalesce(sum(h.qty * h.avg_cost) / nullif(sum(h.qty * h.ratio), 0), max(h.avg_cost / h.ratio)), 6) end,
         case when count(*) = 1 then min(case when h.ratio = 1 then h.mark else round(h.mark / h.ratio, 6) end)
              else round(coalesce(sum(h.qty * h.mark) / nullif(sum(h.qty * h.ratio), 0), max(h.mark / h.ratio)), 6) end,
         bool_and(h.priced), h.opened, sum(h.dividends), (array_agg(h.stop_px order by h.symbol = h.now desc))[1], (array_agg(h.stop_state order by h.symbol = h.now desc))[1],
         (array_agg(h.symbol order by h.symbol = h.now desc))[1], min(h.at), max(h.ratio),
         case when count(*) > 1 then jsonb_object_agg(h.symbol, case when h.ratio = 1 then h.avg_cost else round(h.avg_cost / h.ratio, 6) end) end, max(h.joined), h.line
    from held h group by h.session, h.strategy, h.now, h.opened, h.line
$$;

-- R29-APP-1: the sale of a held stock that was taken over for cash, as the fill that the engine wrote none of, one for each rule: the event has
-- the shares of all rules, so they are split as the rules held them just before (the last close and what was bought and sold since).
-- Shares that a fill sells too count there alone: one booked for the takeover, or one after it with nothing bought in between
create or replace function kaibot.takeover_sales(p_run bigint, p_changes jsonb)
returns table (id bigint, ts timestamptz, strategy text, symbol text, qty numeric, px numeric)
language sql stable set search_path = '' as $$
  with t as materialized (
    select e.id, e.ts, e.payload->>'symbol' as symbol, (e.payload->>'qty')::numeric as qty, (e.payload->>'price')::numeric as px, d.session, d.ts as closed,
           (select max(x.id) from kaibot.event x where x.run_id = p_run and x.type = e.type and x.payload->>'symbol' = e.payload->>'symbol' and x.id < e.id
               and (d.ts is null or x.ts > d.ts)) as before  -- a part that was booked late has an event of its own
      from kaibot.event e
      left join lateral (select l.session, l.ts from kaibot.ledger_day l where l.run_id = p_run and l.ts < e.ts order by l.session desc limit 1) d on true
     where e.run_id = p_run and e.type = 'cash_merger_booked' and e.payload->>'symbol' <> '' and jsonb_typeof(e.payload->'qty') = 'number' and jsonb_typeof(e.payload->'price') = 'number'
       and (e.payload->>'qty')::numeric > 0 and (e.payload->>'price')::numeric > 0
  ), f as materialized (
    select e.id, e.ts, e.payload->>'strategy' as strategy, e.payload->>'symbol' as symbol, e.payload->>'side' as side, (e.payload->>'qty')::numeric as qty,
           coalesce(e.payload->>'exit_reason', e.payload->>'reason', '') = 'cash_merger' as takeover
      from kaibot.event e
     where e.run_id = p_run and e.type = 'multi_day_fill' and e.payload->>'symbol' in (select t.symbol from t) and e.payload->>'side' in ('buy', 'sell')
       and e.payload->>'strategy' <> '' and jsonb_typeof(e.payload->'qty') = 'number'
    union all
    select e.id, e.ts, s.key, e.payload->>'symbol', 'sell', s.value::text::numeric, false
      from kaibot.event e, jsonb_each(case when jsonb_typeof(e.payload->'sleeves') = 'object' then e.payload->'sleeves' else '{}'::jsonb end) s
     where e.run_id = p_run and e.type = 'watchdog_close_booked' and e.payload->>'symbol' in (select t.symbol from t) and jsonb_typeof(s.value) = 'number'
       and not exists (select 1 from kaibot.event m where m.run_id = p_run and m.type = 'multi_day_fill' and m.payload->>'coid' = e.payload->>'client_order_id')
  ), had as (
    select t.id, p.strategy, p.qty from t cross join lateral kaibot.positions_now(p_run, p_changes, t.session) p
     where t.session is not null and t.before is null and p.qty > 0 and (kaibot.symbol_now(p_changes, p.was, p.at, t.id)).symbol = t.symbol
    union all
    select t.id, f.strategy, case when f.side = 'buy' then f.qty else -f.qty end
      from t join f on f.symbol = t.symbol and f.id < t.id and not f.takeover and (t.closed is null or f.ts > t.closed) and (t.before is null or f.id > t.before)
  ), shares as (
    select h.id, h.strategy, sum(h.qty) as qty, sum(sum(h.qty)) over (partition by h.id) as total, sum(sum(h.qty)) over (partition by h.id order by h.strategy) as upto
      from had h group by h.id, h.strategy having sum(h.qty) > 0
  ), sale as (
    -- the event has another number than the rules held (a merger for shares that same morning): whole shares when it has whole ones
    select t.id, t.ts, s.strategy, t.symbol, t.px, case when s.total = t.qty then s.qty
             else round(t.qty * s.upto / s.total, w.digits) - round(t.qty * (s.upto - s.qty) / s.total, w.digits) end as qty, coalesce((
             select sum(f.qty) from f where f.symbol = t.symbol and f.strategy = s.strategy and f.side = 'sell' and (f.id > t.id or f.takeover)
                and not exists (select 1 from f b where b.symbol = f.symbol and b.strategy = f.strategy and b.side = 'buy' and b.id between least(f.id, t.id) and greatest(f.id, t.id))), 0) as filled
      from t join shares s on s.id = t.id cross join lateral (select case when t.qty = trunc(t.qty) then 0 else 6 end as digits) w
  )
  select x.id, x.ts, x.strategy, x.symbol, trim_scale(x.qty - x.filled), x.px from (select s.*, sum(s.qty - s.filled) over (partition by s.id) as rest from sale s) x
   where x.qty - x.filled > 0.000001 and x.rest > 0.000001
$$;

-- the orders, dividends and splits of those stocks, and every decision, under the names of now. `was`, `ratio`: as above
create or replace function kaibot.events_now(p_run bigint, p_changes jsonb)
returns table (id bigint, run_id bigint, type text, ts timestamptz, payload jsonb, was text, ratio numeric)
language sql stable set search_path = '' as $$
  select e.id, e.run_id, e.type, e.ts,
         case when e.type = 'multi_day_decision' and jsonb_typeof(e.payload->'sell') = 'object'
              then e.payload || jsonb_build_object('sell', (select coalesce(jsonb_object_agg((kaibot.symbol_now(p_changes, s.key, e.id)).symbol, s.value), '{}'::jsonb)
                                                              from jsonb_each(e.payload->'sell') s))
              when e.type = 'multi_day_sold' and jsonb_typeof(e.payload->'keys') = 'array'
              then e.payload || jsonb_build_object('keys', (select coalesce(jsonb_agg(split_part(k, '|', 1) || '|' || (kaibot.symbol_now(p_changes, split_part(k, '|', 2), e.id)).symbol), '[]'::jsonb)
                                                              from jsonb_array_elements_text(e.payload->'keys') k))
              when n.symbol is not null then e.payload || jsonb_build_object('symbol', n.symbol) else e.payload end,
         x.was, n.ratio
    from kaibot.event e
    cross join lateral (select case when e.type = 'multi_day_sold' then split_part(e.payload->'keys'->>0, '|', 2) else e.payload->>'symbol' end as was) x
    cross join lateral kaibot.symbol_now(p_changes, x.was, e.id) n
   where e.run_id = p_run and e.type in ('multi_day_fill', 'watchdog_close_booked', 'multi_day_sold', 'multi_day_decision', 'dividend_booked', 'split_booked')
     and (e.type in ('multi_day_sold', 'multi_day_decision') or e.payload->>'symbol' in (select x.n from jsonb_to_recordset(p_changes) c(old text, new text, cash text), unnest(array[c.old, c.new, c.cash]) x(n) where x.n is not null))
  union all
  select s.id, p_run, 'multi_day_fill', s.ts, jsonb_build_object('strategy', s.strategy, 'symbol', n.symbol, 'side', 'sell', 'qty', s.qty, 'px', s.px, 'reason', 'cash_merger'), s.symbol, n.ratio
    from kaibot.takeover_sales(p_run, p_changes) s cross join lateral kaibot.symbol_now(p_changes, s.symbol, s.id) n
$$;

revoke all on function kaibot.symbol_changes(bigint), kaibot.symbol_now(jsonb, text, bigint, bigint), kaibot.positions_now(bigint, jsonb, date),
  kaibot.takeover_sales(bigint, jsonb), kaibot.events_now(bigint, jsonb) from public, anon, authenticated;

-- ---------- 2) the closed holdings: 0125's body ----------
create or replace function public.kb_book_closed(p_run bigint, p_limit int default 50) returns jsonb
language plpgsql stable security definer set search_path = '' as $$
declare v_open date := (select max(d.session) + 1 from kaibot.ledger_day d where d.run_id = p_run);  -- 0121: not closed yet
  v_changes jsonb := kaibot.symbol_changes(p_run);  -- 0132: null for almost every run
  v_names text[] := array(select n.value from jsonb_array_elements(v_changes) c, jsonb_each_text(c) n where n.key in ('old', 'new', 'cash'));  -- the stocks of those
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
                   (string_to_array(e.payload->>'coid', '-'))[cardinality(string_to_array(e.payload->>'coid', '-')) - 1]) end) as reason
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
          select p.avg_cost, p.session, p.symbol, p.was, p.at, p.costs, p.joined from pos p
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
             case when r.ratio is null and h.ratio <> 1 then coalesce(x.sold_qty, h.qty)  -- 0132: a merger's fraction is paid in cash
                  when r.ratio is null then coalesce(h.qty, x.sold_qty) else coalesce(x.sold_qty, h.qty * r.ratio) end as qty
      from (select round(exp(sum(ln(s.ratio))), 12) as ratio from splits s
             where s.symbol = h.symbol and s.booked > h.held_session and s.id < x.last_id
               and (v_changes is null or (kaibot.symbol_now(v_changes, h.held_was, h.held_at, s.id)).symbol = s.was)) r
    ) y
    where h.closed_session is not null
    order by h.closed_session desc, h.rule, h.symbol
    limit greatest(coalesce(p_limit, 50), 0)
  ) c), '[]'::jsonb);
end $$;

-- ---------- 3) the stocks of a run: 0125's body ----------
create or replace function public.kb_results(p_run bigint, p_from date default null, p_to date default null)
returns jsonb
language plpgsql stable security definer set search_path = '' as $$
declare
  v_amount numeric; v_level text; v_first date; v_last date; v_prev date; v_run_last date;
  v_start numeric; v_end numeric; v_stocks jsonb; v_weeks jsonb; v_total jsonb; v_sum numeric;
  v_changes jsonb := kaibot.symbol_changes(p_run);  -- 0132: null for almost every run
  v_names text[] := array(select n.value from jsonb_array_elements(v_changes) c, jsonb_each_text(c) n where n.key in ('old', 'new', 'cash'));  -- the stocks of those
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
    select w.rule, w.symbol, w.opened_session, w.booked, round(sum(greatest(w.usd - w.told, 0)), 2) as usd
      from (
        select p.strategy as rule, p.symbol, p.opened_session, b.booked, round(sum((e.payload->>'cash')::numeric * p.qty / t.qty), 4) as usd,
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
     group by 1, 2, 3, 4
  ), moved as materialized (
    -- 0132: a spin-off takes a part of what its parent cost along to the new stock (R29-APP-2)
    select case when v_changes is null then m.symbol else (kaibot.symbol_now(v_changes, m.symbol, e.id)).symbol end as symbol, sum(m.usd) as usd
      from kaibot.event e, lateral (values (e.payload->>'parent', (e.payload->>'cost_basis')::numeric), (e.payload->>'symbol', -(e.payload->>'cost_basis')::numeric)) m(symbol, usd)
     where e.run_id = p_run and e.type = 'spin_off_adopted' and jsonb_typeof(e.payload->'cost_basis') = 'number'
       and e.payload->>'parent' <> '' and e.payload->>'symbol' <> ''
       and (select min(l.session) from kaibot.ledger_day l where l.run_id = p_run and l.ts >= e.ts) between v_first and v_last
     group by 1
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
             order by e.ts))[1] as fill_reason, min(e.was) as was, min(e.ratio) as ratio
      from ev e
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
           'watchdog_close', e.was, e.ratio
      from ev e, jsonb_each(case when jsonb_typeof(e.payload->'sleeves') = 'object'
                                           then e.payload->'sleeves' else '{}'::jsonb end) s
     where e.run_id = p_run and e.type = 'watchdog_close_booked' and jsonb_typeof(s.value) = 'number'
       and s.value::text::numeric > 0 and jsonb_typeof(e.payload->'px') = 'number' and (e.payload->>'px')::numeric > 0
       and coalesce(e.payload->>'symbol', '') <> ''
       and (select min(l.session) from kaibot.ledger_day l where l.run_id = p_run and l.ts >= e.ts) between v_first and v_last
       and not exists (select 1 from ev m where m.run_id = p_run and m.type = 'multi_day_fill'
                         and m.payload->>'coid' = e.payload->>'client_order_id')
  ), ordx as (
    select o.*,
      held.avg_cost,
      case when o.side = 'sell' and held.avg_cost is not null then round((o.px - held.avg_cost) * o.qty, 2) end as pnl_usd,
      case when o.side = 'sell' then not exists (
        select 1 from pos p where p.run_id = p_run and p.strategy = o.rule and p.symbol = o.symbol
           and p.session = o.booked and p.qty > 0
           and (p.was = o.was and o.was <> all (v_names) or (kaibot.symbol_now(v_changes, o.was, o.eid, p.at)).symbol = p.was)) end as closed,  -- 0132
      case when o.side = 'sell' then coalesce(o.fill_reason,
        (select d.payload->'sell'->>o.symbol from ev d where d.run_id = p_run
            and d.type = 'multi_day_decision' and d.payload->>'strategy' = o.rule
            and d.payload->>'fill_session' = o.session::text order by d.id desc limit 1)) end as reason
    from ord o
    left join lateral (
      -- 0122: what a share cost at the last close before the sale, through the splits booked since
      -- 0132: for a sale of before a merger in the shares of then
      select coalesce(round(p.cost / (select round(exp(sum(ln(s.ratio))), 12) from splits s
                              where s.symbol = o.symbol and s.booked > p.session and s.id < o.eid
                                and (v_changes is null or (kaibot.symbol_now(v_changes, p.was, p.at, s.id)).symbol = s.was or coalesce(p.costs ? s.was, false))), 6), p.cost) as avg_cost
        from (select p.*, case when v_changes is null then p.avg_cost
                               else round(case when o.eid < p.joined then coalesce((p.costs->>o.was)::numeric, p.avg_cost) else p.avg_cost end * o.ratio, 4) end as cost from pos p) p
       where p.run_id = p_run and p.strategy = o.rule and p.symbol = o.symbol and p.session < o.booked and p.qty > 0
         and (p.was = o.was and o.was <> all (v_names) or coalesce(p.costs ? o.was, false) or (kaibot.symbol_now(v_changes, p.was, p.at, o.eid)).symbol = o.was)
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
    -- per stock over the range: value at the range's end (0 if sold) + sales - value at the start - buys + dividends; 0132: + the cost a spin-off moved
    (select coalesce(jsonb_agg(jsonb_build_object(
        'symbol', s.symbol, 'state', case when s.end_qty > 0 then 'open' else 'sold' end,
        'contribution_usd', round(s.contrib, 2),
        'contribution_pct', case when s.start_val + s.buys - s.moved > 0 then round(s.contrib / (s.start_val + s.buys - s.moved) * 100, 2) end,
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
         coalesce(dv.div, 0) as div, coalesce(mv.usd, 0) as moved,
         coalesce(en.val, 0)
           + coalesce((select sum(o.qty * o.px) from ordx o where o.symbol = k.symbol and o.side = 'sell'), 0)
           - coalesce(st.val, 0)
           - coalesce((select sum(o.qty * o.px) from ordx o where o.symbol = k.symbol and o.side = 'buy'), 0)
           + coalesce(dv.div, 0) + coalesce(mv.usd, 0) as contrib
       from (select distinct o.symbol from ordx o
             union select p.symbol from pos p
              where p.run_id = p_run and p.qty > 0 and (p.session = v_prev or p.session = v_last)) k
       left join moved mv on mv.symbol = k.symbol
       left join lateral (select sum(p.qty * p.mark) as val from pos p
                           where p.run_id = p_run and p.symbol = k.symbol and p.session = v_prev) st on true
       left join lateral (select sum(p.qty * p.mark) as val, sum(p.qty) as qty,
                                 sum(p.qty * (p.mark - p.avg_cost) + p.dividends) as gain
                            from pos p
                           where p.run_id = p_run and p.symbol = k.symbol and p.session = v_last) en on true
       -- dividends: each holding's running total at its last row in the range, less its total at the range's start
       left join lateral (
         select coalesce(sum(h.last_div - coalesce(h.start_div, 0)), 0) + coalesce((select sum(l.usd) from late l
                  where l.symbol = k.symbol and l.booked between v_first and v_last), 0) as div from (
           select p.strategy, p.opened_session,
             (array_agg(p.dividends order by p.session desc))[1] as last_div,
             (select q.dividends from pos q where q.run_id = p_run and q.symbol = k.symbol
                 and q.strategy = p.strategy and q.opened_session is not distinct from p.opened_session and q.line is not distinct from p.line
                 and q.session = v_prev) as start_div
           from pos p
          where p.run_id = p_run and p.symbol = k.symbol and p.session <= v_last
            and (v_prev is null or p.session > v_prev)
          group by p.strategy, p.opened_session, p.line) h) dv on true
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

-- ---------- 4) its orders: 0121's body ----------
create or replace function public.kb_results_orders(p_run_id bigint)
returns jsonb
language plpgsql stable security definer set search_path = '' as $$
declare v_changes jsonb := kaibot.symbol_changes(p_run_id);  -- 0132: null for almost every run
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
      select m.ts, m.n, 2, m.filled_at, m.side, case when v_changes is null then m.symbol else (kaibot.symbol_now(v_changes, m.symbol, m.n)).symbol end, m.qty, m.px, m.coid,
          case when m.side = 'sell' then coalesce(m.reason,
              case when m.coid like 'kbdm-%' or m.coid like 'kbwd-%' then 'failsafe_stop' end,
              case when m.purpose in ('stop', 'flatten') then m.purpose end,
              (select case when v_changes is null then d.payload->'sell'->>m.symbol
                           else (select s.value from jsonb_each_text(case when jsonb_typeof(d.payload->'sell') = 'object' then d.payload->'sell' else '{}'::jsonb end) s
                                  where (kaibot.symbol_now(v_changes, s.key, d.id, m.n)).symbol = m.symbol limit 1) end from kaibot.event d where d.run_id = p_run_id
                 and d.type = 'multi_day_decision' and d.payload->>'strategy' = m.strategy
                 and d.payload->>'fill_session' = (coalesce(kaibot.results_ts(m.filled_at), m.ts) at time zone 'America/New_York')::date::text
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
          'sell', case when v_changes is null then e.payload->>'symbol' else (kaibot.symbol_now(v_changes, e.payload->>'symbol', e.id)).symbol end, (e.payload->>'qty')::numeric, (e.payload->>'px')::numeric, null::text,
          'watchdog_close', null::numeric
      from kaibot.event e
      where e.run_id = p_run_id and e.type = 'watchdog_close_booked'
        and jsonb_typeof(e.payload->'qty') = 'number' and jsonb_typeof(e.payload->'px') = 'number'
        and (e.payload->>'qty')::numeric > 0 and (e.payload->>'px')::numeric > 0
        and coalesce(e.payload->>'symbol', '') <> ''
      union all
      -- a stock taken over for cash (R29-APP-1)
      select t.ts, t.id, 4, null::text, 'sell', (kaibot.symbol_now(v_changes, t.symbol, t.id)).symbol, t.qty, t.px, null::text, 'cash_merger', null::numeric
      from kaibot.takeover_sales(p_run_id, v_changes) t where v_changes is not null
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

-- ---------- 5) the book at a close: 0129's body ----------
create or replace function public.kb_book(p_run bigint, p_session date default null) returns jsonb
language plpgsql stable security definer set search_path = '' as $$
declare d date; l kaibot.ledger_day; div numeric; spins jsonb;
  v_changes jsonb := kaibot.symbol_changes(p_run);  -- 0132: null for almost every run
  v_names text[] := array(select n.value from jsonb_array_elements(v_changes) c, jsonb_each_text(c) n where n.key in ('old', 'new', 'cash'));  -- the stocks of those
begin
  if not kaibot.is_owner() then raise exception 'not authorised' using errcode = '42501'; end if;
  d := coalesce(p_session, (select max(x.session) from kaibot.ledger_day x where x.run_id = p_run));
  select * into l from kaibot.ledger_day x where x.run_id = p_run and x.session = d;
  if l.run_id is null then
    return jsonb_build_object('run_id', p_run, 'session', null, 'mtm', null, 'positions', '[]'::jsonb,
      'exposure', null, 'reconciled', null);
  end if;
  select coalesce(sum(x.dividends), 0) into div from kaibot.ledger_day x where x.run_id = p_run and x.session <= d;
  -- 0132: what each spin-off up to this close took of its parent's cost, for the page's result of each stock (R29-APP-2); almost every run has none
  select jsonb_agg(jsonb_build_object('parent', case when v_changes is null then e.payload->>'parent' else (kaibot.symbol_now(v_changes, e.payload->>'parent', e.id)).symbol end,
                                      'symbol', case when v_changes is null then e.payload->>'symbol' else (kaibot.symbol_now(v_changes, e.payload->>'symbol', e.id)).symbol end,
                                      'usd', (e.payload->>'cost_basis')::numeric) order by e.id) into spins
    from kaibot.event e
   where e.run_id = p_run and e.type = 'spin_off_adopted' and jsonb_typeof(e.payload->'cost_basis') = 'number'
     and e.payload->>'parent' <> '' and e.payload->>'symbol' <> ''
     and (select min(x.session) from kaibot.ledger_day x where x.run_id = p_run and x.ts >= e.ts) <= d;
  return case when spins is null then '{}'::jsonb else jsonb_build_object('spin_offs', spins) end || jsonb_build_object(
    'run_id', p_run,
    'session', d,
    'mtm', jsonb_build_object(
      'ts', l.ts, 'at_close', true, 'cash', l.cash, 'invested', l.invested, 'equity', l.close_equity_venue,
      'equity_reported', l.close_equity,
      'start_equity', (select r.amount_usd from kaibot.run r where r.id = p_run),
      'prev_close_equity', l.start_equity, 'open_equity', null, 'dividends_to_date', div),
    'positions', coalesce((select jsonb_agg(jsonb_build_object(
        'rule', p.strategy, 'symbol', p.symbol, 'qty', p.qty, 'avg_cost', p.avg_cost,
        'last', case when p.priced then p.mark end, 'last_ts', case when p.priced then l.ts end,
        'mark', p.mark, 'opened_session', p.opened_session, 'dividends', p.dividends,
        'stop', case when p.stop_px is null then null
                     else jsonb_build_object('price', p.stop_px, 'state', p.stop_state) end,
        'stop_state', p.stop_state,
        'exit', case when p.stop_state = 'none_by_design' then 'target_list' else 'broker_stop' end,
        'sell_when', dec.payload->'sell_when'->p.was,
        'sector', dec.payload->'sectors'->>p.was)
      order by p.strategy, p.symbol)
      from (
        select p.strategy, p.symbol, p.qty, p.avg_cost, p.mark, p.priced, p.opened_session, p.dividends, p.stop_px, p.stop_state, p.symbol as was
          from kaibot.ledger_position p where p.run_id = p_run and p.session = d and p.symbol <> all (v_names)
        union all
        select p.strategy, p.symbol, p.qty, p.avg_cost, p.mark, p.priced, p.opened_session, p.dividends, p.stop_px, p.stop_state, p.was
          from kaibot.positions_now(p_run, v_changes, d) p where v_changes is not null) p
      left join lateral (select kaibot.md_decision_at(p_run, p.strategy, d) as payload) dec on true), '[]'::jsonb),
    'exposure', jsonb_build_object(
      'gross', l.gross, 'overnight', l.overnight, 'cap', null,
      'by_rule', coalesce((select jsonb_agg(jsonb_build_object('rule', b.strategy, 'value', b.value,
          'share', case when l.close_equity_venue > 0 then b.value / l.close_equity_venue else 0 end)
          order by b.value desc)
        from (select p.strategy, sum(p.qty * p.mark) as value from kaibot.ledger_position p
              where p.run_id = p_run and p.session = d group by p.strategy) b), '[]'::jsonb),
      'market_filter', '[]'::jsonb),
    'reconciled', case when l.reconciled ? 'ok' and l.reconciled->>'ok' is not null
      then jsonb_build_object('ok', (l.reconciled->>'ok')::boolean, 'ts', l.reconciled->>'ts',
                              'positions', l.reconciled->'positions', 'cash_diff', l.reconciled->'cash_diff',
                              'difference', kaibot.book_difference(p_run, p_session)) end
  );
end $$;

-- ---------- 6) the statement: 0121's body ----------
create or replace function public.kb_statement(p_run bigint, p_month date default null) returns jsonb
language plpgsql stable security definer set search_path = '' as $$
declare
  v_amount numeric; v_today date := (now() at time zone 'America/New_York')::date;
  v_from date; v_to date; v_first date; v_last date; v_prev date;
  v_start numeric; v_end numeric; v_cash0 numeric; v_cash1 numeric; v_out jsonb;
  v_changes jsonb := kaibot.symbol_changes(p_run);  -- 0132: null for almost every run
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
    select e.ts, (coalesce(kaibot.results_ts(e.payload->>'ts'), e.ts) at time zone 'America/New_York')::date as session, e.payload->>'strategy' as rule,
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
       and (select min(l.session) from kaibot.ledger_day l where l.run_id = p_run and l.ts >= e.ts) between v_first and v_last
    union all
    -- a watchdog sale booked to the rule's sleeves that no fill event carries (0056 / 0067)
    select e.ts, (coalesce(kaibot.results_ts(e.payload->>'ts'), e.ts) at time zone 'America/New_York')::date, s.key, e.payload->>'symbol', 'sell', s.value::text::numeric,
           (e.payload->>'px')::numeric,
           case when jsonb_typeof(e.payload->'fees') = 'number' then (e.payload->>'fees')::numeric else 0 end,
           left(e.payload->>'client_order_id', 80),
           case when jsonb_typeof(e.payload->'ts') = 'string' then left(e.payload->>'ts', 40) end, 'watchdog_close'
      from kaibot.event e, jsonb_each(case when jsonb_typeof(e.payload->'sleeves') = 'object'
                                           then e.payload->'sleeves' else '{}'::jsonb end) s
     where e.run_id = p_run and e.type = 'watchdog_close_booked' and jsonb_typeof(s.value) = 'number'
       and s.value::text::numeric > 0 and jsonb_typeof(e.payload->'px') = 'number' and (e.payload->>'px')::numeric > 0
       and coalesce(e.payload->>'symbol', '') <> ''
       and (select min(l.session) from kaibot.ledger_day l where l.run_id = p_run and l.ts >= e.ts) between v_first and v_last
       and not exists (select 1 from kaibot.event m where m.run_id = p_run and m.type = 'multi_day_fill'
                         and m.payload->>'coid' = e.payload->>'client_order_id')
    union all
    -- 0132: a stock taken over for cash (R29-APP-1)
    select t.ts, (t.ts at time zone 'America/New_York')::date, t.strategy, t.symbol, 'sell', t.qty, t.px, 0, null, null, 'cash_merger'
      from kaibot.takeover_sales(p_run, v_changes) t
     where v_changes is not null and (select min(l.session) from kaibot.ledger_day l where l.run_id = p_run and l.ts >= t.ts) between v_first and v_last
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
                                                 e.payload->>'amount',
                                                 case when e.type = 'cash_merger_booked' then e.payload->>'price' end, ''), 300)) order by e.ts)
                       from kaibot.event e
                      where e.run_id = p_run
                        and e.type in ('dividend_booked', 'split_booked', 'spin_off_adopted', 'symbol_change_adopted',
                                       'corporate_action_not_adopted', 'multi_day_ca_skip', 'multi_day_ca_unread', 'cash_merger_booked')
                        and (e.ts at time zone 'America/New_York')::date between v_from and v_last), '[]'::jsonb))
  into v_out from tot t, ft;
  return v_out;
end $$;

-- ---------- 7) Activity: 0121's body ----------
create or replace function public.kb_tape(p_run bigint, p_limit int default 100, p_before timestamptz default null)
returns jsonb
language plpgsql stable security definer set search_path = '' as $$
declare lim int := least(greatest(coalesce(p_limit, 100), 1), 500);
  v_changes jsonb := kaibot.symbol_changes(p_run);  -- 0132: null for almost every run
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
                 and d.payload->>'fill_session' = (coalesce(kaibot.results_ts(m.filled_at), m.ts) at time zone 'America/New_York')::date::text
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
      -- 0132: a stock taken over for cash (R29-APP-1)
      select t.ts, jsonb_build_object('kind', 'fill', 'source', 'multi_day', 'ts', t.ts, 'side', 'sell', 'qty', t.qty,
          'venue_px', t.px, 'shadow_px', null, 'fees', null, 'tag', null, 'symbol', t.symbol, 'strategy', t.strategy, 'coid', null, 'trade_id', null,
          'filled_at', null, 'exit_reason', 'cash_merger', 'pnl_usd', null) as item
      from kaibot.takeover_sales(p_run, v_changes) t where v_changes is not null and (p_before is null or t.ts < p_before)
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

commit;
