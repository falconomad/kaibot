-- 0133 (frontend, 27 Dec 2026; audit loop, R30-APP-1): a buy that a limit holds back is said, and not promised.
--
-- Status (applied or pending): docs/ops/migrations_pending.md.
-- After 0132 (refused without it). Before or after the website, the apps and the engine: one key is new, kb_multiday_plan's `limits`, and an
-- older page does not read it. An engine that does not write why it left a buy out (`multi_day_plan`.sizing, from Monday 28 Dec) gives less
-- of it: then only a limit that was passed at the close of the decision is named.
--
-- What changes. The engine leaves a buy out when a limit of the level or of the rule is reached (money in stocks, one sector, cash, places
-- and so on) and writes why; nobody read it. Weeks after a lower level the evening said "Buy up to 1 (COST)", nothing was bought and nothing
-- said why. Four functions; their signatures and rights stay. No table, index or column.
-- 1) `kaibot.plan_left_out` (0127's body): the summary of the send, and the "No orders went out" when nothing was sent, say it too, for the
--    buys that the plan had named: "Not bought: COST. Stocks were 53% of the pot, the limit is 30%."
-- 2) `kb_multiday_plan` (0127's body): new key `limits`, [{why, symbols, pct?, max?, add?}], for Activity. After the plan: what the engine left
--    out; before it: what is known in the evening. `add`: a stock it holds and would have bought more of.
-- 3) `kaibot.notify_handle` (0131's body) and `kaibot.notify_due` (0130's body): the plan of the evening and the reminder do not promise a buy
--    that a limit already holds back at the close of the decision, after the sales of the plan: stocks above their limit, no cash
--    apart from the reserve, a sector above its limit. In a week in which sizes are adjusted that can still make room, so the words are what is
--    so now ("COST is not bought while stocks are 53% of the pot and the limit is 30%"), and the plan's stocks are kept as before. A limit
--    that is only nearly reached depends on the price of a share and is said afterwards. "Orders are due and kaibo is not running" does not
--    count such a buy.
-- Five helpers are new, for these only. A plan that no limit holds back has the same words as before.
--
-- On a database with rows of today: a plan, a reminder or a summary that was said is not said again. A send of the last three days on which
-- nothing went out and nothing was said gets its "No orders went out" in the first minute, once for each.
-- Any time, also while the engine runs (it calls none of this). Changes no order, size, price or stop. Creates no trial.
--
-- Check after applying (read-only):
--   select count(*) from pg_proc where prosrc like '%0133%' and proname in ('notify_handle', 'notify_due', 'plan_left_out', 'kb_multiday_plan');  -- 4
--   select has_function_privilege('authenticated', 'kaibot.plan_limits(bigint, jsonb, boolean)', 'execute');  -- false
--   select has_function_privilege('anon', 'public.kb_multiday_plan(bigint)', 'execute');                     -- false

begin;

do $kb_level$
declare lvl integer;
begin
  if to_regprocedure('public.kb_schema_level()') is not null then
    execute 'select public.kb_schema_level()' into lvl;
    if lvl > 133 then
      raise exception '0133 is older than this database (schema level %): an applied migration is never run again (#1519)', lvl;
    end if;
  end if;
end
$kb_level$;

do $kb_need$
begin
  if to_regprocedure('kaibot.positions_now(bigint, jsonb, date)') is null then
    raise exception '0133 needs 0132: apply it first';
  end if;
end
$kb_need$;

set local lock_timeout = '5s';  -- as every file: behind a long reader it fails instead, nothing changed

-- ---------- 1) the limits ----------
-- the engine's reason for a buy that got no shares (risk/portfolio.py; `guard:`: cut by an outer limit of the whole book), as one word for
-- the texts. Null: a share too dear for the pot, which has its own sentence (0126)
create or replace function kaibot.limit_kind(p_why text) returns text
language sql immutable set search_path = '' as $$
  select case regexp_replace(p_why, '^guard:', '')
    when 'gross' then 'stocks' when 'overnight' then 'stocks' when 'index_exposure' then 'stocks'
    when 'cash' then 'cash' when 'index_cash' then 'cash'
    when 'sector' then 'sector' when 'max_names' then 'places' when 'trend' then 'market'
    when 'gap' then 'loss' when 'book_gap' then 'loss' when 'index_gap' then 'loss'
    when 'name_cap' then 'one' when 'index' then 'one' when 'index_cap' then 'one'
    when 'adv' then 'trade' when 'no_data' then 'data' when 'refused' then 'data'
    when 'unaffordable' then null else 'other' end
$$;

-- the places a decision may fill: 0127's count in kaibot.notify_handle (held less sold in full, against the run's own number of stocks)
create or replace function kaibot.plan_places(p_event bigint) returns int
language sql stable security definer set search_path = '' as $$
  select greatest(0, kaibot.notify_places(e.run_id, e.ts)
           - (select count(*) from jsonb_object_keys(case when jsonb_typeof(e.payload->'held') = 'object' then e.payload->'held' else '{}'::jsonb end))::int
           + (select count(*) from (
                select jsonb_object_keys(case when jsonb_typeof(e.payload->'sell') = 'object' then e.payload->'sell' else '{}'::jsonb end)
                union
                select jsonb_object_keys(x.payload->'sell') from kaibot.event x
                 where x.run_id = e.run_id and x.type = 'multi_day_price_exit' and x.payload->>'strategy' = e.payload->>'strategy'
                   and x.payload->>'fill_session' = e.payload->>'fill_session' and x.payload->>'session' is not distinct from e.payload->>'session'
                   and jsonb_typeof(x.payload->'sell') = 'object') s)::int)
    from kaibot.event e where e.id = p_event
$$;

-- What is known in the evening: which buys of a decision a limit holds back, by the book at its close less the plan's sales. `open`: the buys that
-- can go out, best first, for the free places. `waits`: [{why, symbols, pct, max}], null when no limit is passed. A limit counts as passed from a quarter
-- of a percent of the pot above it (a dividend of the morning moves less), so at the limit nothing is claimed
create or replace function kaibot.plan_known(p_event bigint, out open text[], out waits jsonb)
language plpgsql stable security definer set search_path = '' as $$
declare
  e record; l record; r record;
  cands text[]; named text[]; sold text[]; over_ text[];
  n int; d date; eff jsonb; lim jsonb;
  most numeric; sector_most numeric; kept numeric; all_ numeric; tol numeric; pct numeric;
begin
  select ev.id, ev.run_id, ev.ts, ev.payload as p into e from kaibot.event ev where ev.id = p_event and ev.type = 'multi_day_decision';
  if not found then return; end if;
  cands := coalesce((select array_agg(b order by o) from jsonb_array_elements_text(
             case when jsonb_typeof(e.p->'buy_candidates') = 'array' then e.p->'buy_candidates'
                  when jsonb_typeof(e.p->'buy') = 'array' then e.p->'buy' else '[]'::jsonb end) with ordinality b(b, o)), '{}');
  n := kaibot.plan_places(p_event);
  named := coalesce(cands[1:n], '{}');
  open := named;
  if cardinality(named) = 0 or coalesce(e.p->>'session', '') !~ '^\d{4}-\d\d-\d\d$' or coalesce(e.p->>'fill_session', '') !~ '^\d{4}-\d\d-\d\d$' then return; end if;
  d := (e.p->>'fill_session')::date;
  select x.cash, x.gross * 100 as pct, x.close_equity as eq into l from kaibot.ledger_day x where x.run_id = e.run_id and x.session = (e.p->>'session')::date;
  if not found or coalesce(l.eq, 0) <= 0 or l.cash is null then return; end if;

  -- the limits in force on the day of the orders: the level's (the newest change up to that day), or a Custom rule's own; null there: switched off
  select x.kind, x.level into r from (select p.kind, r_.level from kaibot.run r_ left join kaibot.run_profile p on p.id = r_.profile_id where r_.id = e.run_id) x;
  select y into lim from jsonb_array_elements(kaibot.book_level_limits()) y
   where y->>'level' = coalesce((select s.level from kaibot.segment s where s.run_id = e.run_id and s.from_session <= d order by s.from_session desc, s.id desc limit 1), r.level);
  if r.kind = 'custom' then
    eff := public.kb_engine_run_profile(e.run_id, (d + time '09:30') at time zone 'America/New_York')->'effective';
    if eff is null then return; end if;
    most := coalesce((eff->>'max_exposure_pct')::numeric, 100);
    sector_most := coalesce((eff->>'max_sector_pct')::numeric, 100);
  else
    most := (lim->>'max_exposure_pct')::numeric;
    sector_most := (lim->>'max_sector_pct')::numeric;
  end if;
  if most is null or sector_most is null then return; end if;

  -- a sale of a part counts as a sale of all: then nothing is claimed that its money could make untrue
  sold := array(select jsonb_object_keys(case when jsonb_typeof(e.p->'sell') = 'object' then e.p->'sell' else '{}'::jsonb end)
                union select k from kaibot.event x, lateral (
                  select jsonb_object_keys(case when jsonb_typeof(x.payload->'sell') = 'object' then x.payload->'sell' else '{}'::jsonb end)
                  union select jsonb_object_keys(case when jsonb_typeof(x.payload->'sell_part') = 'object' then x.payload->'sell_part' else '{}'::jsonb end)) y(k)
                 where x.run_id = e.run_id and x.type = 'multi_day_price_exit' and x.payload->>'strategy' = e.p->>'strategy'
                   and x.payload->>'fill_session' = e.p->>'fill_session' and x.payload->>'session' is not distinct from e.p->>'session');
  select coalesce(sum(p.qty * p.mark), 0), coalesce(sum(p.qty * p.mark) filter (where p.symbol <> all (sold)), 0) into all_, kept
    from kaibot.ledger_position p where p.run_id = e.run_id and p.session = (e.p->>'session')::date and p.qty > 0;
  tol := l.eq * 0.0025;
  if kept > most / 100 * l.eq + tol then
    pct := l.pct;
    waits := jsonb_build_array(jsonb_build_object('why', 'stocks', 'symbols', to_jsonb(named),
      'pct', case when round(pct) = round(most) then round(pct, 1) else round(pct) end, 'max', trim_scale(most)));
    open := '{}';
  elsif l.cash + all_ - kept < 0.03 * l.eq - tol then  -- 3%: the reserve of every rule (engine/daily.py CASH_RESERVE)
    waits := jsonb_build_array(jsonb_build_object('why', 'cash', 'symbols', to_jsonb(named)));
    open := '{}';
  elsif jsonb_typeof(e.p->'sectors') = 'object' then
    over_ := array(select e.p->'sectors'->>p.symbol from kaibot.ledger_position p
                    where p.run_id = e.run_id and p.session = (e.p->>'session')::date and p.qty > 0 and p.symbol <> all (sold) and e.p->'sectors'->>p.symbol <> ''
                    group by 1 having sum(p.qty * p.mark) > sector_most / 100 * l.eq + tol);
    if exists (select 1 from unnest(named) s where e.p->'sectors'->>s = any (over_)) then
      waits := jsonb_build_array(jsonb_build_object('why', 'sector', 'symbols',
        (select jsonb_agg(s order by o) from unnest(named) with ordinality u(s, o) where e.p->'sectors'->>s = any (over_)), 'max', trim_scale(sector_most)));
      -- the engine goes on with the next name of its list
      open := coalesce((array(select s from unnest(cands) with ordinality u(s, o) where (e.p->'sectors'->>s = any (over_)) is not true order by o))[1:n], '{}');
    end if;
  end if;
exception when others then  -- a row that cannot be read claims nothing
  open := named; waits := null;
end $$;

-- What the engine left out of the day's plan `p` (null: no plan yet, then what is known in the evening), of the buys the decision had named; `p_all`: for the
-- page, also the list beyond the free places when no place is free, and the stocks held that it would have bought more of (`add`)
create or replace function kaibot.plan_limits(p_event bigint, p jsonb, p_all boolean default false) returns jsonb
language sql stable security definer set search_path = '' as $$
  with e as materialized (select ev.payload as d, kaibot.plan_places(ev.id) as n, (select k.waits from kaibot.plan_known(ev.id) k) as waits from kaibot.event ev where ev.id = p_event),
  target as materialized (
    select t->>0 as s, t->>3 as purpose from jsonb_array_elements(case when jsonb_typeof(p->'targets') = 'array' then p->'targets' else '[]'::jsonb end) t where jsonb_typeof(t) = 'array'
  ), cand as (
    select b.s, b.o from e, jsonb_array_elements_text(case when jsonb_typeof(e.d->'buy_candidates') = 'array' then e.d->'buy_candidates'
                                                           when jsonb_typeof(e.d->'buy') = 'array' then e.d->'buy' else '[]'::jsonb end) with ordinality b(s, o)
  ), why as (
    select k.list, u.s, kaibot.limit_kind(w.key) as kind
      from (values ('left_out'), ('cut')) k(list)
      cross join lateral jsonb_each(case when jsonb_typeof(p->'sizing'->k.list) = 'object' then p->'sizing'->k.list else '{}'::jsonb end) w
      cross join lateral jsonb_array_elements_text(case when jsonb_typeof(w.value) = 'array' then w.value else '[]'::jsonb end) u(s)
     where not exists (select 1 from target t where t.s = u.s)
  ), out_ as (
    select w.kind, c.s, c.o, false as add from why w join cand c on c.s = w.s cross join e
     where w.kind is not null and (c.o <= e.n or p_all and e.n = 0 and w.kind = 'places' and not exists (select 1 from target t where t.purpose = 'buy'))
    union all
    select w.kind, w.s, 0, true from why w cross join e
     where p_all and w.list = 'cut' and w.kind not in ('data', 'other') and jsonb_typeof(e.d->'held') = 'object' and e.d->'held' ? w.s
  )
  select case
    when p is null then e.waits
    -- an engine that does not say why: a limit that was passed in the evening already
    when jsonb_typeof(p->'sizing') is distinct from 'object' then (
      select jsonb_agg(w || jsonb_build_object('symbols', y.l)) from jsonb_array_elements(e.waits) w
        cross join lateral (select jsonb_agg(s order by o) as l from jsonb_array_elements_text(w->'symbols') with ordinality u(s, o)
                             where not exists (select 1 from target t where t.s = u.s)) y where y.l is not null)
    else (select jsonb_agg(jsonb_build_object('why', g.kind, 'symbols', g.l) || case when g.add then '{"add": true}'::jsonb else '{}'::jsonb end
              || case when g.kind = 'stocks' and e.waits->0->>'why' = 'stocks' then jsonb_build_object('pct', e.waits->0->'pct', 'max', e.waits->0->'max') else '{}'::jsonb end
              order by g.add, g.o, g.kind)
            from (select o.kind, o.add, min(o.o) as o, jsonb_agg(o.s order by o.o, o.s) as l from out_ o group by o.kind, o.add) g)
    end
    from e
$$;

-- the sentence of one of them. `p_now`: before the orders. The website has the same words (apps/web/src/lib/planwords.ts limitText)
create or replace function kaibot.limit_words(x jsonb, p_now boolean) returns text
language sql immutable set search_path = '' as $$
  select case when p_now then s.names || case when s.n = 1 then ' is' else ' are' end || ' not bought while ' || case x->>'why'
      when 'stocks' then 'stocks are ' || (x->>'pct') || '% of the pot and the limit is ' || (x->>'max') || '%.'
      when 'cash' then 'the cash is used up, apart from the reserve the rule keeps.'
      else case when s.n = 1 then 'its sector is' else 'their sector is' end || ' over the limit of ' || (x->>'max') || '%.' end
    else 'Not bought: ' || s.names || '. ' || case x->>'why'
      when 'stocks' then case when x ? 'pct' then 'Stocks were ' || (x->>'pct') || '% of the pot, the limit is ' || (x->>'max') || '%.' else 'The limit for money in stocks was reached.' end
      when 'cash' then 'The cash was used up, apart from the reserve the rule keeps.'
      when 'sector' then 'The limit for one sector was reached.'
      when 'places' then 'All places for stocks were taken.'
      when 'market' then 'The rule buys nothing while the market is weak.'
      when 'loss' then 'The limit for a loss overnight was reached.'
      when 'one' then 'The limit for one stock was reached.'
      when 'trade' then 'Too little is traded for an order of this size.'
      when 'data' then 'The price data was not complete.'
      else 'A limit of the rule left no room.' end end
    from (select kaibot.notify_names(array(select u.s from jsonb_array_elements_text(x->'symbols') with ordinality u(s, o) order by u.o)) as names, jsonb_array_length(x->'symbols') as n) s
$$;

revoke all on function kaibot.limit_kind(text), kaibot.plan_places(bigint), kaibot.plan_known(bigint), kaibot.plan_limits(bigint, jsonb, boolean),
  kaibot.limit_words(jsonb, boolean) from public, anon, authenticated, service_role;

-- ---------- 2) after the orders: 0127's body ----------
create or replace function kaibot.plan_left_out(p_run bigint, p_key text, p_session date) returns text
language sql stable security definer set search_path = '' as $$
  select nullif(concat_ws(' ',
      case kaibot.plan_pause(e.payload) when 'week_loss' then 'Your rule had paused buying: its limit for a week''s loss was reached.'
        when 'month_loss' then 'Your rule had paused buying: its limit for a month''s loss was reached.'
        when 'losing_sales' then 'Your rule had paused buying: its limit of losing sales in a row was reached.' end,
      case when kaibot.plan_over_orders_max(e.payload) <> '{}' then 'Not bought: ' || kaibot.notify_names(kaibot.plan_over_orders_max(e.payload))
        || ': your rule''s limit of orders a day.' end,  -- 0127
      case when kaibot.plan_unaffordable(e.payload) <> '{}' then 'Not bought: ' || kaibot.notify_names(kaibot.plan_unaffordable(e.payload))
        || '. One share costs more than the rule puts in a stock with this pot.' end,
      -- 0133 (R30-APP-1): the buys of the decision that a limit left no room for
      (select string_agg(kaibot.limit_words(w.x, false), ' ' order by w.o) from jsonb_array_elements(kaibot.plan_limits((
          select d.id from kaibot.event d where d.run_id = p_run and d.type = 'multi_day_decision' and d.payload->>'strategy' = split_part(p_key, '#', 1)
             and d.payload->>'fill_session' = coalesce(e.payload->>'late_of', p_session::text) order by d.id desc limit 1), e.payload)) with ordinality w(x, o))), '')
    from kaibot.event e
   where e.run_id = p_run and e.type = 'multi_day_plan' and e.payload->>'strategy' = split_part(p_key, '#', 1) and e.payload->>'session' = p_session::text
   order by e.id desc limit 1
$$;

-- ---------- 3) the plan of the evening: 0131's body ----------
create or replace function kaibot.notify_handle(p_event bigint, p_now timestamptz default null) returns text
language plpgsql security definer set search_path = '' as $$
declare
  t timestamptz := coalesce(p_now, now());
  tz text := coalesce((select c.tz from kaibot.notify_config c), 'Europe/Berlin');
  e record;
  p jsonb;
  rule text;
  run_st text;   -- 0124: the state of the event's run
  d date;
  sells text[];
  buys text[];
  s_at timestamptz;
  c_at timestamptz;
  x jsonb;
  sym text;
  sd text;
  q numeric;
  title text;
  body text;
  more text[];  -- 0127: what the rule's own lines sell that day
  prev record;  -- 0127: the comparison before this one
  full_ int;    -- 0127: the sales that free a place
  prev_id bigint;  -- 0128: the comparison that explains the close
  st text;      -- 0131: running, paused, or over
  words_ text;  -- 0133: the limit that holds buys back
begin
  select ev.id, ev.ts, ev.type, ev.payload, ev.run_id into e from kaibot.event ev where ev.id = p_event;
  if not found then
    return 'gone';
  end if;
  p := e.payload;
  rule := kaibot.notify_run_key(coalesce(p->>'strategy', ''), e.run_id);  -- 0124: the rule and the run
  select r.status into run_st from kaibot.run r where r.id = e.run_id;

  if e.type = 'multi_day_decision' then
    if p->>'decides' = 'false' or p->>'fill_session' is null then
      return 'no decision';
    end if;
    d := kaibot.notify_day_in(p->>'fill_session');
    if d is null then  -- 0128: a day that cannot be read: a decision is for the next session
      d := (e.ts at time zone 'America/New_York')::date;
      while coalesce(kaibot.notify_close_at(d) <= e.ts, true) loop d := d + 1; end loop;
    end if;
    sells := coalesce((select array_agg(k.k order by k.o) from jsonb_object_keys(
               case when jsonb_typeof(p->'sell') = 'object' then p->'sell' else '{}'::jsonb end) with ordinality k(k, o)), '{}');
    buys := coalesce((select array_agg(b order by o) from jsonb_array_elements_text(
               case when jsonb_typeof(p->'buy_candidates') = 'array' then p->'buy_candidates'
                    when jsonb_typeof(p->'buy') = 'array' then p->'buy' else '[]'::jsonb end) with ordinality b(b, o)), '{}');
    -- 0127 (R16-ENGINE-1): what the rule's own lines (stop loss, take profit, longest hold) sell at that close is decided too:
    -- `multi_day_price_exit` of the same run and evening, written just before the decision. A sale of a part frees no place
    select coalesce(array_agg(y.s order by y.part, y.s), '{}'), (count(*) filter (where not y.part))::int into more, full_
      from (select k.s, bool_and(k.part) as part
              from kaibot.event pe
              cross join lateral (
                select jsonb_object_keys(case when jsonb_typeof(pe.payload->'sell') = 'object' then pe.payload->'sell' else '{}'::jsonb end) as s, false as part
                union all
                select jsonb_object_keys(case when jsonb_typeof(pe.payload->'sell_part') = 'object' then pe.payload->'sell_part' else '{}'::jsonb end), true) k
             where pe.run_id = e.run_id and pe.type = 'multi_day_price_exit' and pe.payload->>'strategy' = p->>'strategy'
               and pe.payload->>'fill_session' = p->>'fill_session' and pe.payload->>'session' is not distinct from p->>'session'
               and not k.s = any (sells)
             group by k.s) y;
    full_ := cardinality(sells) + coalesce(full_, 0);
    sells := sells || coalesce(more, '{}');
    -- only as many candidates as there are free places (held less sold, against max_names; 0127, R16-ENGINE-2: the run's own
    -- "at most N stocks" when that is less)
    buys := buys[1:greatest(0, kaibot.notify_places(e.run_id, e.ts)
                 - ((select count(*) from jsonb_object_keys(case when jsonb_typeof(p->'held') = 'object' then p->'held' else '{}'::jsonb end))::int
                    - full_))];
    buys := coalesce(buys, '{}');
    c_at := kaibot.notify_close_at(d);
    s_at := c_at - interval '10 minutes';
    insert into kaibot.notify_send (strategy, session, decision_event_id, send_at, close_at, sells, buys, held)
      values (rule, d, e.id, s_at, c_at, sells, buys,
              (select count(*) from jsonb_object_keys(case when jsonb_typeof(p->'held') = 'object' then p->'held' else '{}'::jsonb end)))
      on conflict (strategy, session) do update set decision_event_id = excluded.decision_event_id,
        send_at = excluded.send_at, close_at = excluded.close_at, sells = excluded.sells, buys = excluded.buys,
        held = excluded.held;
    -- 0133 (R30-APP-1): no buy is promised that a limit holds back at this close already (`notify_send` keeps them: the reminder looks again)
    select k.open, (select string_agg(kaibot.limit_words(w, true), ' ') from jsonb_array_elements(k.waits) w) into more, words_ from kaibot.plan_known(e.id) k;
    if words_ is not null then buys := more; end if;
    if cardinality(sells) + cardinality(buys) = 0 then
      -- 0127 (R16-ENGINE-1): not "No orders" and "keeps all": in a week in which sizes are adjusted orders do go out
      title := 'Nothing to sell or buy on ' || kaibot.notify_day(d);
      -- (the push sender has said it so since round 6, supabase/functions/notify-send/planwords.ts; now the row says it too)
      body := case (select n.held from kaibot.notify_send n where n.strategy = rule and n.session = d)
                when 0 then 'kaibo holds no stocks and buys none this time.'
                when 1 then 'kaibo keeps its 1 stock. It may still adjust its size at the close.'
                else 'kaibo keeps all ' || (select n.held from kaibot.notify_send n where n.strategy = rule and n.session = d)
                     || ' stocks. It may still adjust their sizes at the close.' end;
    else
      title := 'Plan for ' || coalesce(kaibot.notify_when(s_at, tz), kaibot.notify_day(d));
      body := concat_ws(', ',
                case when cardinality(sells) > 0 then 'sell ' || cardinality(sells) || ' (' || kaibot.notify_names(sells) || ')' end,
                case when cardinality(buys) > 0 then 'buy up to ' || cardinality(buys) || ' (' || kaibot.notify_names(buys) || ')' end);
      body := upper(left(body, 1)) || substr(body, 2) || '.'
              || case when run_st = 'paused' and cardinality(buys) > 0 then ' Buying is paused: no buy goes out until you resume.' else '' end;
    end if;
    if words_ is not null and cardinality(sells) + cardinality(buys) = 0 then
      title := 'Plan for ' || kaibot.notify_day(d) || ': no buys as it stands';
      body := words_;
    elsif words_ is not null then
      body := body || ' ' || words_;
    end if;
    -- 0131 (R23-APP-1): told to sell everything (a new run begins with that too), or over: no buy of this plan goes out as it stands.
    -- What was asked and what holds while it waits, not what will be: a command can still be refused, and then the reminder names
    -- the orders (`notify_send` keeps them)
    select g.state into st from kaibot.notify_run_state(e.id) g;
    if st = 'over' and run_st in ('stopped', 'ended') then
      title := 'No orders on ' || kaibot.notify_day(d) || ': the run has ended';
      body := 'What its rule decided for that day is not sent.';
    elsif st = 'over' then
      title := 'Plan for ' || kaibot.notify_day(d) || ': no buys as it stands';
      body := case (select c.kind from kaibot.command c where c.applied_at is null and c.kind in ('flatten_and_stop', 'new_run') order by c.id limit 1)
                when 'new_run' then 'You asked for a new run: kaibo is to sell everything first.' else 'You asked kaibo to sell everything.' end
              || ' While that waits, this run buys nothing.';
    end if;
    if not kaibot.notify_said('plan', rule, d, e.id) then  -- 0124
      perform kaibot.notify_emit('plan:' || rule || ':' || d, 'plan', title, body, kaibot.notify_run_url('/activity', e.run_id),
                                 'plan-' || d, e.id, coalesce(c_at, t) + interval '1 day', t);
    end if;
    return 'plan';

  elsif e.type = 'multi_day_orders' then
    d := kaibot.notify_session_in(p->>'session', null, e.ts);
    select n.sells into sells from kaibot.notify_send n where n.strategy = rule and n.session = d;
    for x in select * from jsonb_array_elements(case when jsonb_typeof(p->'sent') = 'array' then p->'sent' else '[]'::jsonb end) loop
      continue when x->>'symbol' is null or coalesce(x->>'side', '') not in ('buy', 'sell');  -- 0128: also without a side
      insert into kaibot.notify_order as o (strategy, session, symbol, side, run_id, purpose, ordered, coids, state, reason)
        values (rule, d, x->>'symbol', x->>'side', e.run_id, x->>'side', kaibot.notify_num(x->'qty'),
                array_remove(array[x->>'coid'], null), x->>'state', x->>'reason')
        on conflict (strategy, session, symbol, side) do update set
          ordered = greatest(o.ordered, excluded.ordered),
          coids = case when excluded.coids[1] is null or excluded.coids[1] = any (o.coids) then o.coids
                       else o.coids || excluded.coids end,
          state = excluded.state, reason = coalesce(excluded.reason, o.reason), held_back = null;
    end loop;
    -- R10: a later day than the plan's own (it has no row in notify_send), on which every buy that was tried again is held back
    -- for the reason its last try was held back for: that try has said it, and a pause of a week does not say it each evening.
    -- Another reason, a reason that no earlier day gave (the engine was off on the plan's day), and a buy that was sent last time
    -- and not filled are said. (`held_back` is null for a buy that was sent.)
    if not exists (select 1 from kaibot.notify_send n where n.strategy = rule and n.session = d)
       and not exists (select 1 from kaibot.notify_order o where o.strategy = rule and o.session = d and o.coids <> '{}')
       and not exists (select 1 from jsonb_array_elements(
                 (case when jsonb_typeof(p->'withheld') = 'array' then p->'withheld' else '[]'::jsonb end)
                 || (case when jsonb_typeof(p->'skipped') = 'array' then p->'skipped' else '[]'::jsonb end)) h
               where jsonb_typeof(h) = 'array' and (coalesce(h->>1, '') not like 'entries blocked: %'
                 or kaibot.notify_held_words(h->>1, run_st) is distinct from (
                   select o.held_back from kaibot.notify_order o where o.strategy = rule and o.symbol = h->>0 and o.side = 'buy'
                      and o.session < d order by o.session desc limit 1))) then
      return 'orders';
    end if;
    -- held back before sending ([[symbol, why]]): withheld buys and skipped targets; a sale is never withheld
    for x in select * from jsonb_array_elements(
               (case when jsonb_typeof(p->'withheld') = 'array' then p->'withheld' else '[]'::jsonb end)
               || (case when jsonb_typeof(p->'skipped') = 'array' then p->'skipped' else '[]'::jsonb end)) loop
      continue when jsonb_typeof(x) <> 'array' or x->>0 is null;
      sym := x->>0;
      sd := case when sym = any (coalesce(sells, '{}')) then 'sell' else 'buy' end;
      insert into kaibot.notify_order as o (strategy, session, symbol, side, run_id, purpose, held_back)
        values (rule, d, sym, sd, e.run_id, sd, kaibot.notify_held_words(coalesce(nullif(x->>1, ''), 'held back'), run_st))
        on conflict (strategy, session, symbol, side) do update set
          held_back = case when o.coids = '{}' then excluded.held_back else o.held_back end;
    end loop;
    return 'orders';

  elsif e.type = 'multi_day_fill' then
    q := kaibot.notify_num(p->'qty');
    if q <= 0 then
      return 'not a fill';
    end if;
    if q is null or kaibot.notify_num(p->'px') is null or p->>'symbol' is null or coalesce(p->>'side', '') not in ('buy', 'sell') then
      -- 0128: a trade whose report cannot be read is said, and not counted with a wrong number
      perform kaibot.notify_emit('safety:' || e.id, 'safety', 'A trade was reported that cannot be read',
        'kaibo traded' || coalesce(' ' || case when jsonb_typeof(p->'symbol') = 'string' then p->>'symbol' end, '')
        || '. How many shares or at what price is not known here. The summary of the day may leave it out.',
        kaibot.notify_run_url('/activity', e.run_id), 'safety-' || e.id, e.id, t + interval '1 day', t);
      return 'safety';
    end if;
    d := kaibot.notify_session_in(null, p->>'coid', kaibot.notify_time_in(p->>'ts', e.ts));
    insert into kaibot.notify_order as o (strategy, session, symbol, side, run_id, purpose, coids, filled, value, last_fill_ts)
      values (rule, d, p->>'symbol', p->>'side', e.run_id, coalesce(p->>'purpose', p->>'side'),
              array_remove(array[p->>'coid'], null), q, q * kaibot.notify_num(p->'px'),
              kaibot.notify_time_in(p->>'ts', e.ts))
      on conflict (strategy, session, symbol, side) do update set
        filled = o.filled + excluded.filled, value = o.value + excluded.value, run_id = coalesce(o.run_id, excluded.run_id),
        purpose = case when excluded.purpose = 'stop' then 'stop' else coalesce(o.purpose, excluded.purpose) end,
        coids = case when excluded.coids[1] is null or excluded.coids[1] = any (o.coids) then o.coids
                     else o.coids || excluded.coids end,
        last_fill_ts = greatest(o.last_fill_ts, excluded.last_fill_ts);
    return 'fill';

  elsif e.type = 'multi_day_unfilled' then
    if p->>'symbol' is null or coalesce(p->>'side', '') not in ('buy', 'sell') then  -- 0128: also without a side
      return 'not an order';
    end if;
    d := kaibot.notify_session_in(p->>'session', p->>'coid', e.ts);
    insert into kaibot.notify_order as o (strategy, session, symbol, side, run_id, purpose, ordered, coids, state, unfilled_seen)
      values (rule, d, p->>'symbol', p->>'side', e.run_id, coalesce(p->>'purpose', p->>'side'), kaibot.notify_num(p->'qty'),
              array_remove(array[p->>'coid'], null), coalesce(p->>'status', 'expired'), true)
      on conflict (strategy, session, symbol, side) do update set
        ordered = greatest(o.ordered, excluded.ordered), state = excluded.state, unfilled_seen = true;
    return 'unfilled';

  elsif e.type in ('multi_day_data_late', 'daily_fetch_failed', 'multi_day_decision_lost', 'mac_alarms_off',
                   'daily_job_failed') then  -- 0112: once per cause and day
    return kaibot.notify_owner_alarm(e.id, e.type, p, t, tz);

  elsif e.type = 'reconcile_blocked' and p->>'when' is distinct from 'accept_refused' then
    -- 0127 (R16-APP-3): the engine writes it again every 15 minutes while the cause lasts. Nothing more is said only while the
    -- same difference goes on unbroken: the comparison before this one (of this run, at most 35 minutes ago; one whose read
    -- failed is passed over, and a failed read looks back at the failed read before it) found the same stocks, kinds and
    -- amounts, the owner accepted nothing in between, and it was said in the last 24 hours (under 0124's key safety:<event>
    -- too, so nothing repeats after applying). Another amount, a difference that is back after a gap or after an "accept",
    -- and what is left after an "accept" are said
    sd := kaibot.notify_books_cause(p);
    select b.id, b.payload into prev from kaibot.event b
     where b.run_id is not distinct from e.run_id and b.type = 'reconcile_blocked'
       and b.payload->>'when' is distinct from 'accept_refused' and b.id < e.id and b.ts <= e.ts
       and b.ts > e.ts - interval '35 minutes' and kaibot.notify_unread(b.payload) = (sd = 'unread')
     order by b.ts desc, b.id desc limit 1;
    if prev.id is not null and p->>'when' is distinct from 'accepted' and kaibot.notify_books_cause(prev.payload) = sd
       and (prev.payload->>'when' = 'accepted'  -- written by the accept itself, just before its `command_accept_reconcile`
            or not exists (select 1 from kaibot.event c where c.run_id is not distinct from e.run_id
                              and c.type = 'command_accept_reconcile' and c.id > prev.id and c.id < e.id))
       and exists (select 1 from kaibot.notify_message m
                    where m.category = 'safety' and m.created_at > t - interval '24 hours' and m.created_at <= t
                      and (m.key like 'books:' || sd || ':%'
                           or exists (select 1 from kaibot.event b where b.id = m.source_event_id and m.key = 'safety:' || b.id
                                         and b.type = 'reconcile_blocked' and b.payload->>'when' is distinct from 'accept_refused'
                                         and kaibot.notify_books_cause(b.payload) = sd))) then
      return 'said';
    end if;
    select o.title, o.body into title, body from kaibot.notify_one_stock(p) o;  -- R16-APP-5: one stock's buys wait, the rest go on
    if title is null then
      select s.title, s.body into title, body from kaibot.notify_safety_text(e.type, p) s;
    end if;
    perform kaibot.notify_emit('books:' || sd || ':' || e.id, 'safety', title, body, '/safety', 'safety-' || e.id, e.id,
                               t + interval '1 day', t);
    return 'safety';

  elsif e.type = 'ledger_mismatch' and p->>'during' is null then
    -- 0128 (R17-APP-4): only what is new at the close (`during`: a sale of an emergency stop, said as before)
    select o.left_, o.by_ into x, prev_id from kaibot.notify_close_left(e.id) o;
    if x is null and prev_id is null then
      return 'accepted';
    elsif x is null then
      select b.payload into p from kaibot.event b where b.id = prev_id;
      sd := kaibot.notify_books_cause(p);
      if exists (select 1 from kaibot.notify_message m join kaibot.event b on b.id = m.source_event_id
                  where m.category = 'safety' and b.run_id is not distinct from e.run_id
                    and (m.key like 'books:' || sd || ':%'
                         or (b.type = 'reconcile_blocked' and b.payload->>'when' is distinct from 'accept_refused' and kaibot.notify_books_cause(b.payload) = sd))) then
        return 'said';
      end if;
      select o.title, o.body into title, body from kaibot.notify_one_stock(p) o;
      if title is null then
        select s.title, s.body into title, body from kaibot.notify_safety_text('reconcile_blocked', p) s;
      end if;
      perform kaibot.notify_emit('books:' || sd || ':' || e.id, 'safety', title, body, '/safety', 'safety-' || e.id, e.id, t + interval '1 day', t);
    else
      select s.title, s.body into title, body from kaibot.notify_safety_text(e.type, x) s;
      perform kaibot.notify_emit('safety:' || e.id, 'safety', title, body, '/safety', 'safety-' || e.id, e.id, t + interval '1 day', t);
    end if;
    return 'safety';

  elsif e.type = 'multi_day_no_decision' then
    -- 0128 (R17-APP-2): the engine writes it each morning for a retired rule (only then with `reenable`, engine/live_daily.py
    -- say_retired). One notification a run, the first time; none while the run's check-in names another rule that still trades
    if jsonb_typeof(p->'reenable') is distinct from 'string'
       or exists (select 1 from kaibot.heartbeat h
                   cross join lateral jsonb_each(case when jsonb_typeof(h.detail->'multi_day'->'rules') = 'object' then h.detail->'multi_day'->'rules' else '{}'::jsonb end) r
                   where h.process = 'engine' and h.detail->>'run_id' = e.run_id::text and r.value->>'retired' is distinct from 'true') then
      return 'no news';
    end if;
    perform kaibot.notify_emit('retired:' || coalesce(e.run_id::text, '-'), 'safety', 'This run buys nothing: its rule is retired',
                               'A new run does not switch it back on. Only you can, at the Mac. Safety has the line to add.', '/safety',
                               'safety-' || e.id, e.id, t + interval '1 day', t);
    return 'safety';

  elsif e.type in ('stop_not_judged', 'run_ended_unchecked') then
    -- 0128 (R17-QA-3): the engine writes each once: a stop on the second evening in a row, for as long as it lasts, and the end of a
    -- run once. A crash just after the event writes the same one again, so the key is what it says, not its row
    select s.title, s.body into title, body from kaibot.notify_safety_text(e.type, p) s;
    perform kaibot.notify_emit(e.type || ':' || case
        when e.run_id is not null and e.type = 'run_ended_unchecked' then e.run_id::text
        when e.run_id is not null and jsonb_typeof(p->'stocks') = 'object' and p->'stocks' <> '{}' and p->>'session' is not null
          then rule || ':' || md5(p->>'session' || (select string_agg(k, ',' order by k) from jsonb_object_keys(p->'stocks') k))
        else 'event-' || e.id end, 'safety', title, body, kaibot.notify_run_url('/safety', e.run_id), 'safety-' || e.id, e.id,
      t + interval '1 day', t);
    return 'safety';

  else  -- the critical events: one safety notification each
    select s.title, s.body into title, body from kaibot.notify_safety_text(e.type, p) s;
    if e.type = 'reconcile_blocked' and (select o.title from kaibot.notify_one_stock(p) o) is not null then  -- 0127: a refused "accept" there
      select o.title, o.body || ' Your "accept" was not taken: look at it again.' into title, body from kaibot.notify_one_stock(p) o;
    end if;
    perform kaibot.notify_emit('safety:' || e.id, 'safety', title, body, '/safety', 'safety-' || e.id, e.id,
                               t + interval '1 day', t);
    return 'safety';
  end if;
end $$;

-- ---------- 4) the reminder and the summary: 0130's body ----------
create or replace function kaibot.notify_due(p_now timestamptz default null) returns int
language plpgsql security definer set search_path = '' as $$
declare
  t timestamptz := coalesce(p_now, now());
  tz text := coalesce((select c.tz from kaibot.notify_config c), 'Europe/Berlin');
  n int := 0;
  s record;
  st text;      -- 0124: running, paused, or over
  stop_ text;   -- 0124: what stops buying now, besides a pause
  held_ boolean; -- 0124: buys in the plan that do not go out as things stand
  o kaibot.notify_order;
  m record;
  c_at timestamptz;
  mins int;
  title text;
  body text;
  r_id bigint;
  today date := (t at time zone 'America/New_York')::date;
  live jsonb;
  beat_ text;
  back_ timestamptz;
  open_ text[];  -- 0133: the plan's buys that no limit holds back
  words_ text;   -- 0133: the limit that does
begin
  -- the reminder: 10 minutes before the send window
  for s in select * from kaibot.notify_send ns
            where ns.send_at is not null and t >= ns.send_at - interval '10 minutes' and t < ns.send_at
              and cardinality(ns.sells) + cardinality(ns.buys) > 0 loop
    select g.run_id, g.state into r_id, st from kaibot.notify_run_state(s.decision_event_id) g;  -- 0124
    continue when st = 'over' or kaibot.notify_said('reminder', s.strategy, s.session, s.decision_event_id);
    stop_ := case when st <> 'paused' then kaibot.notify_buying_stopped(t) end;
    -- 0133 (R30-APP-1): a limit that holds buys back, by the book of the plan's evening and the limits in force today
    select k.open, (select string_agg(kaibot.limit_words(w, true), ' ') from jsonb_array_elements(k.waits) w) into open_, words_ from kaibot.plan_known(s.decision_event_id) k;
    if words_ is null then open_ := s.buys; end if;
    continue when cardinality(s.sells) + cardinality(open_) = 0 and exists (  -- the plan has said so
      select 1 from kaibot.notify_message p where p.key = 'plan:' || s.strategy || ':' || s.session and p.body like '%' || words_);
    held_ := (st = 'paused' or stop_ is not null) and cardinality(open_) > 0;
    mins := greatest(1, ceil(extract(epoch from (s.send_at - t)) / 60)::int);
    if cardinality(s.sells) + cardinality(open_) = 0 then
      title := 'No buys today as it stands';
      body := words_;
    elsif held_ and cardinality(s.sells) = 0 then  -- nothing goes out
      -- 0127 (R16-ENGINE-1): with stocks held, sizes may still be adjusted: "no buys", not "no orders go out"
      title := case when stop_ is null then 'Buying is paused: no ' || case when coalesce(s.held, 0) > 0 then 'buys' else 'orders go out' end || ' today'
                    else 'Buying is stopped: no ' || case when coalesce(s.held, 0) > 0 then 'buys' else 'orders go out' end || ' as it stands' end;
      body := 'Planned for ' || kaibot.notify_clock(s.send_at, tz) || ': buy ' || kaibot.notify_names(open_)
              || case when stop_ is null then '. Nothing is bought unless you resume before then.'
                      else '. ' || stop_ || '. Nothing is bought unless that ends before then.' end;
    else
      title := 'Orders go out in ' || mins || ' minute' || case when mins = 1 then '' else 's' end || ': '
           || concat_ws(', ', case when cardinality(s.sells) > 0 then kaibot.notify_count(cardinality(s.sells), 'sell', 'sells') end,
                              case when held_ then 'no buys while buying is ' || case when stop_ is null then 'paused' else 'stopped' end
                                   when cardinality(open_) > 0 then 'up to ' || kaibot.notify_count(cardinality(open_), 'buy', 'buys') end);
      body := concat_ws('; ', case when cardinality(s.sells) > 0 then 'sell ' || kaibot.notify_names(s.sells) end,
                              case when cardinality(open_) > 0 and not held_ then 'buy ' || kaibot.notify_names(open_) end);
      body := 'At ' || kaibot.notify_clock(s.send_at, tz) || '. ' || upper(left(body, 1)) || substr(body, 2) || '.'
              || case when not held_ then '' when stop_ is null then ' Planned but paused: buy ' || kaibot.notify_names(open_) || '.'
                      else ' Planned but held back: buy ' || kaibot.notify_names(open_) || '. ' || stop_ || '.' end
              || coalesce(' ' || words_, '');
    end if;
    if kaibot.notify_emit('reminder:' || s.strategy || ':' || s.session, 'reminder', title, body,
         kaibot.notify_run_url('/activity', r_id), 'reminder-' || s.session, s.decision_event_id, s.send_at, t) is not null then
      n := n + 1;
    end if;
  end loop;

  -- each order's final word (and an update when a fill comes after it)
  for o in select * from kaibot.notify_order x
            where x.session >= today - 7 and (x.final_at is null or x.filled > coalesce(x.final_filled, 0))
            order by x.session, x.side desc, x.symbol loop
    c_at := coalesce(kaibot.notify_close_at(o.session),
                     (o.session + time '16:00') at time zone 'America/New_York');
    if o.final_at is null and not (
         (o.purpose = 'stop' and o.last_fill_ts <= t - interval '2 minutes')
      -- 0124: a fill that is read before its order's event has no `ordered` yet: null is not "all of it is filled"
      or (o.purpose is distinct from 'stop' and coalesce(o.ordered > 0 and o.filled >= o.ordered, false))
      or (o.purpose is distinct from 'stop' and o.ordered is null and o.filled > 0 and o.last_fill_ts <= t - interval '5 minutes')
      or (o.purpose is distinct from 'stop' and (o.unfilled_seen or t >= c_at + interval '20 minutes'))) then
      continue;
    end if;
    select x.title, x.body into m from kaibot.notify_order_text(o, tz) x;
    perform kaibot.notify_emit(
      case when o.final_at is null then 'order:' else 'order-update:' end || o.strategy || ':' || o.session || ':'
        || o.symbol || ':' || o.side || case when o.final_at is null then '' else ':' || o.filled end,
      case when o.purpose = 'stop' then 'safety' else 'order' end,
      case when o.final_at is null then m.title else 'Update: ' || m.title end, m.body,
      case when o.purpose = 'stop' then '/safety' else kaibot.notify_run_url('/activity', o.run_id) end,
      'order-' || o.session || '-' || o.symbol || '-' || o.side, null, t + interval '1 day', t);
    update kaibot.notify_order x set final_at = coalesce(x.final_at, t), final_filled = x.filled
     where x.strategy = o.strategy and x.session = o.session and x.symbol = o.symbol and x.side = o.side;
    n := n + 1;
  end loop;

  -- the summary of a send: every order final, or the close + 25 minutes
  for s in select x.strategy, x.session, count(*)::int as total,
                  count(*) filter (where x.side = 'sell' and x.filled > 0)::int as sold,
                  count(*) filter (where x.side = 'buy' and x.filled > 0)::int as bought,
                  count(*) filter (where x.filled > 0 and x.filled < coalesce(x.ordered, x.filled))::int as part,
                  count(*) filter (where x.filled = 0)::int as nofill,
                  bool_and(x.final_at is not null) as all_final,
                  max(x.run_id) as run_id, max(x.final_at) as last_final
             from kaibot.notify_order x
            where x.session >= today - 3 and x.purpose is distinct from 'stop'
            group by x.strategy, x.session loop
    c_at := coalesce(kaibot.notify_close_at(s.session), (s.session + time '16:00') at time zone 'America/New_York');
    continue when not (s.all_final or t >= c_at + interval '25 minutes');
    -- 0124: said already before the update, for these same orders
    continue when exists (select 1 from kaibot.notify_message prev
                           where prev.key = 'summary:' || split_part(s.strategy, '#', 1) || ':' || s.session and s.strategy like '%#%'
                             and prev.created_at >= coalesce(s.last_final, '-infinity'::timestamptz));
    -- 0126: with what the plan left out
    if kaibot.notify_emit('summary:' || s.strategy || ':' || s.session, 'summary',
         'Orders done: ' || concat_ws(', ',
            case when s.sold > 0 then s.sold || ' sold' end, case when s.bought > 0 then s.bought || ' bought' end,
            case when s.part + s.nofill = 0 then 'all filled' when s.nofill = s.total then 'none filled' end,
            case when s.part > 0 then s.part || ' only in part' end,
            case when s.nofill > 0 and s.nofill < s.total then s.nofill || ' not filled' end),
         kaibot.notify_day(s.session) || '. ' || coalesce(kaibot.plan_left_out(s.run_id, s.strategy, s.session) || ' ', '') || 'Activity has each order.', kaibot.notify_run_url('/activity', s.run_id),
         -- 0124: a second run's summary of the day stands beside the first one's; it does not take its place
         'summary-' || s.session || case when exists (select 1 from kaibot.notify_message prev where prev.tag = 'summary-' || s.session
                                                       and prev.key like 'summary:%' and prev.key <> 'summary:' || s.strategy || ':' || s.session)
                                         then '-' || coalesce(s.run_id::text, 'x') else '' end,
         null, t + interval '1 day', t) is not null then
      n := n + 1;
    end if;
  end loop;

  -- 0126: the plan and the reminder named buys, and the send sent nothing: no order is there to say why, so this does. Only when
  -- the plan of that day needed no order at all (a send that broke off is not explained by it), and its run goes on
  for s in select x.strategy, x.session, g.run_id, kaibot.plan_left_out(g.run_id, x.strategy, x.session) as why
             from kaibot.notify_send x cross join lateral kaibot.notify_run_state(x.decision_event_id) g
            where x.session >= today - 3 and x.close_at <= t - interval '25 minutes' and cardinality(x.buys) > 0 and g.state <> 'over'
              and not exists (select 1 from kaibot.notify_order y where y.strategy = x.strategy and y.session = x.session and y.purpose is distinct from 'stop') loop
    continue when s.why is null or exists (
      select 1 from kaibot.event e cross join lateral jsonb_array_elements(case when jsonb_typeof(e.payload->'targets') = 'array' then e.payload->'targets' else '[]'::jsonb end) y
       where e.run_id = s.run_id and e.type = 'multi_day_plan' and e.payload->>'strategy' = split_part(s.strategy, '#', 1)
         and e.payload->>'session' = s.session::text and y->>1 is distinct from y->>2);
    -- 0127: an emergency stop that sold that day is an order that went out, and has its own notification
    if kaibot.notify_emit('summary:' || s.strategy || ':' || s.session, 'summary',
         case when exists (select 1 from kaibot.notify_order y where y.strategy = s.strategy and y.session = s.session and y.purpose = 'stop' and y.filled > 0)
              then 'No planned orders went out' else 'No orders went out' end, kaibot.notify_day(s.session) || '. ' || s.why,
         kaibot.notify_run_url('/activity', s.run_id), 'summary-' || s.session || '-' || s.run_id, null, t + interval '1 day', t) is not null then
      n := n + 1;
    end if;
  end loop;

  -- 0127 (R16-APP-4): the daily stop, and kaibo's own pause after three of them, are a row of `halt` without a `halt` event, so
  -- nothing said them. Once each, while it is news: a row older than two hours is never said (none of an earlier day when
  -- this is applied). One minute is left for an engine that writes the event too
  for s in select h.id, h.kind from kaibot.halt h
            where h.kind in ('daily_stop', 'three_stops') and h.ts > t - interval '2 hours' and h.ts <= t - interval '1 minute'
              and not exists (select 1 from kaibot.event ev where ev.run_id = h.run_id and ev.type = 'halt' and ev.payload->>'kind' = h.kind
                                and ev.ts between h.ts - interval '2 minutes' and h.ts + interval '2 minutes') loop
    if kaibot.notify_emit('halt:' || s.id, 'safety',
         case s.kind when 'daily_stop' then 'Daily stop reached: no new buys today' else 'kaibo paused buying after three daily stops' end,
         case s.kind when 'daily_stop' then 'The pot fell to its limit for one day. The stop itself sells nothing.'
                     else 'No new buys until you resume. Sales still go out.' end,
         '/safety', 'halt-' || s.id, null, t + interval '1 day', t) is not null then
      n := n + 1;
    end if;
  end loop;

  -- the engine silent in market hours (0057's liveness rule), and silent while orders are due
  c_at := kaibot.notify_close_at(today);
  if c_at is not null and t >= (today + time '09:30') at time zone 'America/New_York' and t < c_at then
    begin
      live := kaibot.engine_liveness(t);
    exception when others then
      live := null;
    end;
    -- 0130 (R19-APP-1): each outage of the day is said, once. It is over when kaibo runs again: a check-in that says it is starting, has
    -- stopped or fails at every pass ends none (stale, failing, stale again is one outage)
    if live->>'verdict' = 'alive' and coalesce(live->>'state', '') not in ('error', 'starting', 'preparing', 'stopped') then
      insert into kaibot.deadman_mark (name, last_id, since) values ('notify_engine_back', 0, t)
        on conflict (name) do update set since = excluded.since;
    end if;
    select coalesce(max(k.since), '-infinity'::timestamptz) into back_ from kaibot.deadman_mark k where k.name = 'notify_engine_back';
    -- the last check-in's own time, which stands still while it is stale. In `error` it moves on: once a day, as before
    beat_ := today || case when live->>'verdict' = 'stale' then to_char((live->>'ts')::timestamptz at time zone 'UTC', ':HH24MISS') else '' end;
    if live->>'verdict' in ('stale', 'error', 'missing') then
      -- not twice for one outage, and at most one in half an hour: an engine that comes and goes is no storm
      if not exists (select 1 from kaibot.notify_message p where p.key like 'silent:' || today || '%'
                       and p.created_at > least(back_, t - interval '30 minutes'))
         and kaibot.notify_emit('silent:' || beat_, 'safety', 'kaibo is not running',
           'It cannot send orders until it is back.'
             || coalesce(' Last sign of life: ' || kaibot.notify_when((live->>'ts')::timestamptz, tz) || '.', ''),
           '/safety', 'silent-' || replace(beat_, ':', '-'), null, t + interval '1 day', t) is not null then
        n := n + 1;
      end if;
      if exists (select 1 from kaibot.notify_send x cross join lateral kaibot.notify_run_state(x.decision_event_id) g
                  where x.session = today and x.send_at <= t
                    and cardinality(x.sells) + case when g.state = 'paused' then 0 else cardinality(coalesce((select k.open from kaibot.plan_known(x.decision_event_id) k), x.buys)) end > 0
                    and g.state <> 'over')  -- 0124: of a run that goes on
         -- 0130: no half hour here: the window is ten minutes long
         and not exists (select 1 from kaibot.notify_message p where p.key like 'silent-send:' || today || '%' and p.created_at > back_)
         and kaibot.notify_emit('silent-send:' || beat_, 'safety', 'Orders are due and kaibo is not running',
               'The send window is open now; nothing goes out until kaibo is back.', '/safety', 'silent-send-' || replace(beat_, ':', '-'),
               null, t + interval '1 day', t) is not null then
        n := n + 1;
      end if;
    end if;
  end if;

  -- 0124: a side run that the evening job ended at its end line, once. Nobody has to get up for it: like a summary it
  -- waits for the end of the device's quiet hours
  for s in select r.id, r.last_session, p.name, y.close_equity,
                  greatest(r.amount_usd, (select max(z.close_equity) from kaibot.side_run_day z where z.side_run_id = r.id)) as peak
             from kaibot.side_run r
             join kaibot.run_profile p on p.id = r.profile_id
             left join kaibot.side_run_day y on y.side_run_id = r.id and y.session = r.last_session
            where r.status = 'ended' and r.end_reason = 'run_end' and r.finished_at > t - interval '1 day'
              and r.owner in (select w.user_id from kaibot.owner w) loop
    if kaibot.notify_emit('side-ended:' || s.id, 'summary',
         'Side run “' || kaibot.notify_clip(s.name, 40) || '” ended at its end line',
         'On ' || kaibot.notify_day(s.last_session)
           || coalesce(' at ' || kaibot.notify_money(s.close_equity)
                       || case when s.peak > s.close_equity then ', ' || round((1 - s.close_equity / s.peak) * 100, 1) || '% below its peak' else '' end, '')
           || '. It plays no more evenings. It was simulated: nothing was sold at the broker.',
         '/side/' || s.id, 'side-ended-' || s.id, null, t + interval '1 day', t) is not null then
      n := n + 1;
    end if;
  end loop;
  return n;
end $$;

-- ---------- 5) the pages: 0127's body ----------
create or replace function public.kb_multiday_plan(p_run bigint) returns jsonb
language plpgsql stable security definer set search_path = '' as $$
begin
  if not kaibot.is_owner() then raise exception 'not authorised' using errcode = '42501'; end if;
  return jsonb_build_object('rules', coalesce((
    select jsonb_agg(r.obj order by r.rule) from (
      select dec.rule, jsonb_build_object(
        'rule', dec.rule,
        'decided_after_close_of', dec.p->>'session',
        'decided_at', dec.p->>'decided_at',
        'fills_at_close_of', dec.p->>'fill_session',
        'decides', coalesce((dec.p->>'decides')::boolean, false),
        'sell', coalesce((select jsonb_agg(jsonb_build_object('symbol', s.key, 'why', s.value) order by s.key)
                          from jsonb_each_text(coalesce(dec.p->'sell', '{}'::jsonb)) s), '[]'::jsonb),
        'buy_candidates', coalesce(dec.p->'buy_candidates', dec.p->'buy', '[]'::jsonb),
        'orders', coalesce((
          select jsonb_agg(jsonb_build_object(
              'symbol', t->>0, 'shares_now', (t->>1)::numeric, 'shares_target', (t->>2)::numeric,
              'action', case when t->>3 in ('sell', 'resize', 'buy') then t->>3
                             when (t->>2)::numeric = 0 then 'sell'
                             when (t->>1)::numeric > 0 then 'resize' else 'buy' end,
              'why', t->4,
              'coid', sent.x->>'coid',
              -- 0124: why an order of the plan was not sent, in the engine's words ([[symbol, why]])
              'held', case when sent.x is null then (
                select kaibot.plan_held(p_run, (dec.p->>'fill_session')::date, h->>1) from jsonb_array_elements(
                    (case when jsonb_typeof(ord.p->'withheld') = 'array' then ord.p->'withheld' else '[]'::jsonb end)
                    || (case when jsonb_typeof(ord.p->'skipped') = 'array' then ord.p->'skipped' else '[]'::jsonb end)) h
                 where jsonb_typeof(h) = 'array' and h->>0 = t->>0 limit 1) end,
              -- 0124 (R11-APP-1): the shares of it that were filled that day: `filled` is also said of the first of five
              'filled_qty', (select sum((f.payload->>'qty')::numeric) from kaibot.event f where f.run_id = p_run and f.type = 'multi_day_fill'
                             and f.payload->>'strategy' = dec.rule and f.payload->>'symbol' = t->>0
                             and f.payload->>'side' = case when (t->>2)::numeric > (t->>1)::numeric then 'buy' else 'sell' end
                             and (coalesce(kaibot.results_ts(f.payload->>'ts'), f.ts) at time zone 'America/New_York')::date = (dec.p->>'fill_session')::date),
              'state', case
                when exists (select 1 from kaibot.event f where f.run_id = p_run and f.type = 'multi_day_fill'
                             and f.payload->>'strategy' = dec.rule and f.payload->>'symbol' = t->>0
                             and (coalesce(kaibot.results_ts(f.payload->>'ts'), f.ts) at time zone 'America/New_York')::date = (dec.p->>'fill_session')::date)
                  then 'filled'
                when ord.p->'deferred' ? (t->>0) then 'deferred'
                when sent.x->>'state' = 'rejected' then 'refused'
                when sent.x->>'state' in ('canceled', 'expired') then 'canceled'
                when sent.x->>'state' = 'filled' then 'filled'
                when sent.x is not null then 'working'
                else 'planned' end)
            order by case when t->>3 = 'sell' then 0 else 1 end, t->>0)
          from jsonb_array_elements(coalesce(plan.p->'targets', '[]'::jsonb)) t
          left join lateral (select x from jsonb_array_elements(coalesce(ord.p->'sent', '[]'::jsonb)) x
                             where x->>'symbol' = t->>0 limit 1) sent on true
          where (t->>1)::numeric <> (t->>2)::numeric), '[]'::jsonb),
        -- 0124 (R10-APP-1): the latest day on which the plan's buys were tried, its own or a later one. A day whose try says
        -- word for word what the last one said has no event of its own (engine/live_daily.py `_said`)
        'last', (select jsonb_build_object('session', l.s,
            'sent', coalesce((select jsonb_object_agg(y.sym, y.st) from (
                select distinct on (o->>'symbol') o->>'symbol' as sym, coalesce(o->>'state', '') as st
                  from kaibot.event e cross join lateral jsonb_array_elements(coalesce(e.payload->'sent', '[]'::jsonb)) o
                 where e.run_id = p_run and e.type = 'multi_day_orders' and e.payload->>'strategy' = dec.rule
                   and e.payload->>'session' = l.s and o->>'side' = 'buy' and o->>'symbol' is not null
                 order by o->>'symbol', e.id desc) y), '{}'::jsonb),
            'held', coalesce((select jsonb_object_agg(h->>0, kaibot.plan_held(p_run, l.s::date, h->>1))
                from (select e.payload as p from kaibot.event e where e.run_id = p_run and e.type = 'multi_day_orders'
                        and e.payload->>'strategy' = dec.rule and e.payload->>'session' = l.s order by e.id desc limit 1) w
                cross join lateral jsonb_array_elements(
                  (case when jsonb_typeof(w.p->'skipped') = 'array' then w.p->'skipped' else '[]'::jsonb end)
                  || (case when jsonb_typeof(w.p->'withheld') = 'array' then w.p->'withheld' else '[]'::jsonb end)) h
                where jsonb_typeof(h) = 'array' and h->>0 is not null), '{}'::jsonb),
            'bought', coalesce((select jsonb_object_agg(b.sym, b.qty) from (
                select f.payload->>'symbol' as sym, sum((f.payload->>'qty')::numeric) as qty from kaibot.event f
                 where f.run_id = p_run and f.type = 'multi_day_fill' and f.payload->>'strategy' = dec.rule
                   and f.payload->>'side' = 'buy' and f.payload->>'symbol' is not null
                   and (coalesce(kaibot.results_ts(f.payload->>'ts'), f.ts) at time zone 'America/New_York')::date >= (dec.p->>'fill_session')::date
                 group by 1) b), '{}'::jsonb))
          from (select max(e.payload->>'session') as s from kaibot.event e where e.run_id = p_run and e.type = 'multi_day_orders'
                  and e.payload->>'strategy' = dec.rule and e.payload->>'session' >= dec.p->>'fill_session') l),
        'skipped', coalesce((plan.p->>'skipped')::int, 0),
        -- 0126: why buys that were decided got no order (R15-APP-4, R15-APP-6)
        'paused', kaibot.plan_pause(plan.p), 'unaffordable', to_jsonb(kaibot.plan_unaffordable(plan.p)),
        -- 0127: the buys the rule's "orders at most" limit left out
        'over_orders_max', to_jsonb(kaibot.plan_over_orders_max(plan.p)),
        -- 0133: the buys that a limit left no room for; before the plan, what is known in the evening
        'limits', coalesce(kaibot.plan_limits(dec.id, plan.p, true), '[]'::jsonb),
        'note', case when plan.p is null then 'sized at 09:00 ET on the fill session' else plan.p->>'note' end
      ) as obj
      from (select distinct on (e.payload->>'strategy') e.payload->>'strategy' as rule, e.payload as p, e.id
            from kaibot.event e where e.run_id = p_run and e.type = 'multi_day_decision'
            order by e.payload->>'strategy', (e.payload->>'session')::date desc, e.id desc) dec
      left join lateral (select e.payload as p from kaibot.event e where e.run_id = p_run and e.type = 'multi_day_plan'
                         and e.payload->>'strategy' = dec.rule and e.payload->>'session' = dec.p->>'fill_session'
                         order by e.id desc limit 1) plan on true
      left join lateral (select e.payload as p from kaibot.event e where e.run_id = p_run
                         and e.type = 'multi_day_orders' and e.payload->>'strategy' = dec.rule
                         and e.payload->>'session' = dec.p->>'fill_session'
                         order by e.id desc limit 1) ord on true
    ) r), '[]'::jsonb));
end $$;

revoke all on function kaibot.plan_left_out(bigint, text, date), kaibot.notify_handle(bigint, timestamptz), kaibot.notify_due(timestamptz)
  from public, anon, authenticated;

commit;
