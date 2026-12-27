-- 0133 (frontend, 27 Dec 2026; audit loop, R30-APP-1): a buy that a limit holds back is said, and not promised.
-- And (section 6, the review of 0132) a parent sold on the evening of its spin-off day is judged on the cost it has left.
--
-- Status (applied or pending): docs/ops/migrations_pending.md.
-- After 0132 (refused without it). Before or after the website, the apps and the engine: one key is new, kb_multiday_plan's `limits`, and an
-- older page does not read it. An engine that does not write why it left a buy out (`multi_day_plan`.sizing, from Monday 28 Dec) gives less
-- of it: then only a limit that was passed at the close of the decision is named.
--
-- What changes. The engine leaves a buy out when a limit of the level or of the rule is reached (money in stocks, one sector, cash, places
-- and so on) and writes why; nobody read it. Weeks after a lower level the evening said "Buy up to 1 (COST)", nothing was bought and nothing
-- said why. Eight functions; their signatures and rights stay. No table, index or column.
-- 1) `kaibot.plan_left_out` (0127's body): the summary of the send, and the "No orders went out" when nothing was sent, say it too, for the
--    buys that the plan had named: "Not bought: COST. Stocks were 53% of the pot, the limit is 30%."
-- 2) `kb_multiday_plan` (0127's body): new key `limits`, [{why, symbols, pct?, max?, add?}], for Activity. After the plan: what the engine left
--    out; before it: what is known in the evening. `add`: a stock it holds and would have bought more of.
-- 3) `kaibot.notify_handle` (0131's body) and `kaibot.notify_due` (0130's body): the plan of the evening and the reminder do not promise a buy
--    that a limit already holds back at the close of the decision, after the sales of the plan: stocks above their limit, no cash
--    apart from the reserve, a sector above its limit ("COST is not bought while stocks are 53% of the pot and the limit is 30%"). In a week
--    in which the rule adjusts its sizes the trims go first and can make room, so no buy is called off then: "Buy up to 1 (COST) as far as
--    the size changes make room", with its reminder. The plan's stocks are kept as before. A limit that is only nearly reached depends on
--    the price of a share and is said afterwards. "Orders are due and kaibo is not running" does not
--    count such a buy.
-- 4) `kb_book_closed` and `kb_results` (0132's bodies): they judged a sale on the cost at the last close before it, and the parent's row of
--    that close is from before the spin-off. Now less what the engine moved to the new stock since (its event `spin_off_adopted`): in the
--    engine's own rows B's sale is +$240.42 and not +$14.76. A run without a spin-off gets 0132's answer to the byte.
-- 5) `kb_tape`, `kb_results_orders` and `kb_book_closed` (0132's bodies): a trim, a part sale and a price exit (stop loss, take profit, longest time) say why
--    they were sold, from the engine's own rows: they said "sold", or the reason of a decision that was not what sold them.
--    A weekly sale filled in part, whose rest something else sold in the same session, closed for that other reason, as in 0132.
-- 6) (R37-APP-1, in `kaibot.notify_due`) with kaibo down the reminder says so: "Orders are due in 10 minutes and kaibo is not running", and
--    not "Orders go out in 10 minutes" ("... and kaibo is stopped" when it was stopped as planned). (R37-APP-2, in `kaibot.notify_handle`) a decision caught up after its own send window has the
--    day on which its orders go out: "Late plan of Wed 30 Dec, for Thu 31 Dec, 21:50 (15:50 ET)", and lasts a day from then.
-- 7) (R38-APP-1) one notification when the past test of a rule made in the builder is done or could not run (`kaibot.run_profile_trial`, 0107),
--    as 0101 sends for the older rule cards: a trigger that never fails or holds the finish. Only the owner's rules, once per version, and only
--    the newest version of a rule that is not deleted.
-- Seven helpers are new, for these only, and the trigger's function. A plan that no limit holds back has the same words as before.
--
-- On a database with rows of today: a plan, a reminder or a summary that was said is not said again. A send of the last three days on which
-- nothing went out and nothing was said gets its "No orders went out" in the first minute, once for each.
-- Any time, also while the engine runs (it calls none of this). Changes no order, size, price or stop. Creates no trial.
--
-- Check after applying (read-only):
--   select count(*) from pg_proc where prosrc like '%0133%' and proname in ('notify_handle', 'notify_due', 'plan_left_out', 'kb_multiday_plan', 'kb_book_closed', 'kb_results', 'kb_results_orders', 'kb_tape');  -- 8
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
-- of a percent of the pot above it (a dividend of the morning moves less), so at the limit nothing is claimed. `resize` in `waits`: a week in which the rule
-- adjusts its sizes. The trims go before the buys and can make room, so then `open` keeps the buys (the review of 0133, M2)
create or replace function kaibot.plan_known(p_event bigint, out open text[], out waits jsonb)
language plpgsql stable security definer set search_path = '' as $$
declare
  e record; l record; r record;
  cands text[]; named text[]; sold text[]; over_ text[];
  n int; d date; eff jsonb; lim jsonb;
  most numeric; sector_most numeric; kept numeric; all_ numeric; tol numeric; pct numeric; sizes boolean;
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
  -- every second week (strategies/momentum.py resize_week: even weeks since 1970; the band rule never), or a Custom rule's own setting at every decision
  sizes := e.p->>'strategy' is distinct from 'mom_12_1_band' and (d - date '1969-12-29') / 7 % 2 = 0
           or coalesce(eff->>'resize_off_pct' is not null or eff->>'market_action' = 'hold_half', false);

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
  if sizes and waits is not null then
    waits := jsonb_set(waits, '{0,resize}', 'true');
    open := named;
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
       -- `cut` is a smaller size: a new stock was held back by it only when an outer limit cut it (`guard:`) and nothing else explains it
       and (k.list = 'left_out' or exists (select 1 from e where e.d->'held' ? u.s)
            or w.key like 'guard:%' and kaibot.plan_pause(p) is null and u.s <> all (kaibot.plan_over_orders_max(p)))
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
      select jsonb_agg(w - 'resize' || jsonb_build_object('symbols', y.l)) from jsonb_array_elements(e.waits) w
        cross join lateral (select jsonb_agg(s order by o) as l from jsonb_array_elements_text(w->'symbols') with ordinality u(s, o)
                             where not exists (select 1 from target t where t.s = u.s)
                               -- the engine since 28 Dec writes no `sizing` either when every buy got its full size: then the pause or the order limit took it out
                               and kaibot.plan_pause(p) is null and u.s <> all (kaibot.plan_over_orders_max(p))) y where y.l is not null)
    else (select jsonb_agg(jsonb_build_object('why', g.kind, 'symbols', g.l) || case when g.add then '{"add": true}'::jsonb else '{}'::jsonb end
              || case when g.kind = 'stocks' and e.waits->0->>'why' = 'stocks' then jsonb_build_object('pct', e.waits->0->'pct', 'max', e.waits->0->'max') else '{}'::jsonb end
              order by g.add, g.o, g.kind)
            from (select o.kind, o.add, min(o.o) as o, jsonb_agg(o.s order by o.o, o.s) as l from out_ o group by o.kind, o.add) g)
    end
    from e
$$;

-- the sentence of one of them. `p_now`: before the orders; in a week that adjusts sizes that is no sentence but the end of the buy's own. The website has the same words (apps/web/src/lib/planwords.ts limitText)
create or replace function kaibot.limit_words(x jsonb, p_now boolean) returns text
language sql immutable set search_path = '' as $$
  select case when p_now and x ? 'resize' then ' as far as the size changes make room' when p_now then s.names || case when s.n = 1 then ' is' else ' are' end || ' not bought while ' || case x->>'why'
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
  late_ date;   -- 0133: the day on which a decision taken after its own send window goes out
  words_ text;  -- 0133: the limit that holds buys back
  room_ text;   -- 0133: or that the size changes of this week may make room for them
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
    select k.open, l.words, l.room into more, words_, room_ from kaibot.plan_known(e.id) k cross join lateral (
      select string_agg(kaibot.limit_words(y.v, true), ' ') filter (where not y.v ? 'resize') as words, string_agg(kaibot.limit_words(y.v, true), '') filter (where y.v ? 'resize') as room
        from jsonb_array_elements(k.waits) y(v)) l;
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
      if e.ts >= c_at - interval '3 minutes' then  -- 0133 (R37-APP-2): caught up after its own window: the engine sends it once, at the next close
        late_ := d;
        while late_ < d + 14 and coalesce(kaibot.notify_close_at(late_) - interval '3 minutes' <= e.ts, true) loop late_ := late_ + 1; end loop;
      end if;
      title := case when late_ is null then 'Plan for ' || coalesce(kaibot.notify_when(s_at, tz), kaibot.notify_day(d))
                    else 'Late plan of ' || kaibot.notify_day(d) || coalesce(', for ' || kaibot.notify_when(kaibot.notify_close_at(late_) - interval '10 minutes', tz), '') end;
      body := concat_ws(', ',
                case when cardinality(sells) > 0 then 'sell ' || cardinality(sells) || ' (' || kaibot.notify_names(sells) || ')' end,
                case when cardinality(buys) > 0 then 'buy up to ' || cardinality(buys) || ' (' || kaibot.notify_names(buys) || ')' end);
      body := upper(left(body, 1)) || substr(body, 2) || coalesce(room_, '') || '.'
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
                                 'plan-' || d, e.id, greatest(coalesce(c_at, t), e.ts) + interval '1 day', t);  -- 0133: of a late one, a day from then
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
  room_ text;    -- 0133: or that the size changes of this week may make room for them
begin
  -- the reminder: 10 minutes before the send window
  for s in select * from kaibot.notify_send ns
            where ns.send_at is not null and t >= ns.send_at - interval '10 minutes' and t < ns.send_at
              and cardinality(ns.sells) + cardinality(ns.buys) > 0 loop
    select g.run_id, g.state into r_id, st from kaibot.notify_run_state(s.decision_event_id) g;  -- 0124
    continue when st = 'over' or kaibot.notify_said('reminder', s.strategy, s.session, s.decision_event_id);
    stop_ := case when st <> 'paused' then kaibot.notify_buying_stopped(t) end;
    -- 0133 (R30-APP-1): a limit that holds buys back, by the book of the plan's evening and the limits in force today
    select k.open, l.words, l.room into open_, words_, room_ from kaibot.plan_known(s.decision_event_id) k cross join lateral (
      select string_agg(kaibot.limit_words(y.v, true), ' ') filter (where not y.v ? 'resize') as words, string_agg(kaibot.limit_words(y.v, true), '') filter (where y.v ? 'resize') as room
        from jsonb_array_elements(k.waits) y(v)) l;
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
      body := 'At ' || kaibot.notify_clock(s.send_at, tz) || '. ' || upper(left(body, 1)) || substr(body, 2) || case when held_ then '' else coalesce(room_, '') end || '.'
              || case when not held_ then '' when stop_ is null then ' Planned but paused: buy ' || kaibot.notify_names(open_) || '.'
                      else ' Planned but held back: buy ' || kaibot.notify_names(open_) || '. ' || stop_ || '.' end
              || coalesce(' ' || words_, '');
      -- 0133 (R37-APP-1): not "go out" while kaibo is down (0057's liveness rule, as below)
      begin
        live := kaibot.engine_liveness(t);
      exception when others then
        live := null;
      end;
      if live->>'verdict' in ('stale', 'error', 'missing', 'planned_stop') then
        title := 'Orders are due in ' || mins || ' minute' || case when mins = 1 then '' else 's' end || ' and kaibo is '
                 || case when live->>'verdict' = 'planned_stop' then 'stopped' else 'not running' end;
        body := body || ' Nothing goes out until kaibo is back.';
      end if;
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

-- ---------- 6) a parent sold on the evening of its spin-off day ----------
-- What a share cost at the close of `p_session` (`p_was`, `p_at`: its name then, as kaibot.positions_now gives it) less what the spin-offs booked since, before
-- the sale `p_sale`, took of it. The event has the dollars of all rules together, and every share gives up the same part
create or replace function kaibot.cost_after_spin_off(p_run bigint, p_changes jsonb, p_session date, p_was text, p_at bigint, p_cost numeric, p_sale bigint) returns numeric
language sql stable security definer set search_path = '' as $$
  select case when s.usd > 0 and t.usd > s.usd then round(p_cost * (1 - s.usd / t.usd), 4) else p_cost end
    from (select sum((e.payload->>'cost_basis')::numeric) as usd from kaibot.event e
           where e.run_id = p_run and e.type = 'spin_off_adopted' and jsonb_typeof(e.payload->'cost_basis') = 'number' and e.id < p_sale
             and e.ts > (select d.ts from kaibot.ledger_day d where d.run_id = p_run and d.session = p_session)
             and e.payload->>'parent' = case when p_changes is null then p_was else (kaibot.symbol_now(p_changes, p_was, p_at, e.id)).symbol end) s,
         (select sum(p.qty * p.avg_cost) as usd from kaibot.ledger_position p where p.run_id = p_run and p.session = p_session and p.symbol = p_was and p.qty > 0) t
$$;
revoke all on function kaibot.cost_after_spin_off(bigint, jsonb, date, text, bigint, numeric, bigint) from public, anon, authenticated, service_role;

-- ---------- 7) why a trim, a part sale or a price exit was sold ----------
-- From what the engine wrote: the purpose of a trim and of a part sale, and for a whole sale its reason in the plan of its day when that is a
-- price exit (engine/daily.py PRICE_EXITS and "weak_market"), which no weekly decision has, or the rule's own (strategies/): a sale sent or filled a day
-- later than its decision meant has no decision for its day, and its plan says why all the same (R35-APP-1). Null for every other sale: it is read as before
create or replace function kaibot.sold_why(p_run bigint, p_rule text, p_symbol text, p_day date, p_purpose text, p_fill bigint) returns text
language sql stable security definer set search_path = '' as $$
  select case when p_purpose in ('resize', 'half_stop', 'half_profit', 'third_profit') then p_purpose
    else (select case when x.why in ('stop_loss', 'stop_swings', 'break_even', 'trailing_stop', 'take_profit', 'max_hold', 'weak_market',
                                         'rank', 'trend', 'gap', 'universe') then x.why end
      from (select t->>4 as why from kaibot.event d,
                   jsonb_array_elements(case when jsonb_typeof(d.payload->'targets') = 'array' then d.payload->'targets' else '[]'::jsonb end) t
             where d.run_id = p_run and d.type = 'multi_day_plan' and d.id < p_fill and d.payload->>'session' = p_day::text and d.payload->>'strategy' = p_rule
               and t->>0 = p_symbol and t->>3 = 'sell'
             order by d.id desc limit 1) x) end
$$;
revoke all on function kaibot.sold_why(bigint, text, text, date, text, bigint) from public, anon, authenticated, service_role;

-- the closed holdings: 0132's body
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
      select sum(f.qty * f.px) filter (where f.closing) / nullif(sum(f.qty * f.later) filter (where f.closing), 0) as px,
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
    order by h.closed_session desc, h.rule, h.symbol
    limit greatest(coalesce(p_limit, 50), 0)
  ) c), '[]'::jsonb);
end $$;

-- the stocks of a run: 0132's body
create or replace function public.kb_results(p_run bigint, p_from date default null, p_to date default null)
returns jsonb
language plpgsql stable security definer set search_path = '' as $$
declare
  v_amount numeric; v_level text; v_first date; v_last date; v_prev date; v_run_last date;
  v_start numeric; v_end numeric; v_stocks jsonb; v_weeks jsonb; v_total jsonb; v_sum numeric;
  v_changes jsonb := kaibot.symbol_changes(p_run);  -- 0132: null for almost every run
  v_names text[] := array(select n.value from jsonb_array_elements(v_changes) c, jsonb_each_text(c) n where n.key in ('old', 'new', 'cash'));  -- the stocks of those
  v_spun boolean := exists (select 1 from kaibot.event e where e.run_id = p_run and e.type = 'spin_off_adopted');  -- 0133: false for almost every run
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
        -- 0133: less what a spin-off booked since took of it
        from (select p.*, case when v_spun then kaibot.cost_after_spin_off(p_run, v_changes, p.session, p.was, p.at, w.cost, o.eid) else w.cost end as cost from pos p cross join lateral (
              select case when v_changes is null then p.avg_cost
                               else round(case when o.eid < p.joined then coalesce((p.costs->>o.was)::numeric, p.avg_cost) else p.avg_cost end * o.ratio, 4) end as cost) w) p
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

-- the orders of Results, which read the same fills: 0132's body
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
              kaibot.sold_why(p_run_id, m.strategy, m.symbol, (coalesce(kaibot.results_ts(m.filled_at), m.ts) at time zone 'America/New_York')::date, m.purpose, m.n),  -- 0133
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

-- Activity: 0132's body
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
              kaibot.sold_why(p_run, m.strategy, m.symbol, (coalesce(kaibot.results_ts(m.filled_at), m.ts) at time zone 'America/New_York')::date, m.purpose, m.id),  -- 0133
              (select d.payload->'sell'->>m.symbol from kaibot.event d where d.run_id = p_run
                 and d.type = 'multi_day_decision' and d.payload->>'strategy' = m.strategy
                 and d.payload->>'fill_session' = (coalesce(kaibot.results_ts(m.filled_at), m.ts) at time zone 'America/New_York')::date::text
               order by d.id desc limit 1)) end,
          'pnl_usd', null) as item
      from (
        select e.id, e.ts, e.payload->>'side' as side, e.payload->>'symbol' as symbol, e.payload->>'strategy' as strategy,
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

-- ---------------------------------------------------------------- 7. the test of a rule made in the builder is done (R38-APP-1)
create or replace function kaibot.notify_profile_trial_finished() returns trigger
language plpgsql security definer set search_path = '' as $$
declare
  v_name text;
  v_owner uuid;
begin
  begin
    perform set_config('lock_timeout', '250ms', true);  -- undone with the block's own subtransaction on any error, as in 0101
    select p.name, p.owner into v_name, v_owner from kaibot.run_profile p
     where p.id = new.profile_id and p.archived_at is null  -- a deleted rule cannot be run, and the page shows the newest version's test only
       and not exists (select 1 from kaibot.run_profile_version v where v.profile_id = p.id and v.version > new.version);
    if exists (select 1 from kaibot.owner o where o.user_id = v_owner) then
      perform kaibot.notify_emit('rule_test:profile:' || new.id, 'rule_test',
        'Your rule''s test ' || case when new.state = 'could_not_run' then 'could not run' else 'is in' end,
        '“' || kaibot.notify_clip(coalesce(nullif(btrim(v_name), ''), 'Your rule'), 40) || '”, version ' || new.version || ': '
          || case when new.state = 'could_not_run' then 'open it to see why. You can still run it on paper.'
                  when new.outcome = 'passed' then 'it beat the S&P 500 on past prices. One look at the past; it can be luck.'
                  else 'it did not beat the S&P 500 on past prices. You can still run it on paper.' end,
        '/profiles/custom/' || new.profile_id, 'rule_test_p' || new.profile_id, null, now() + interval '3 days');
    end if;
    perform set_config('lock_timeout', '0', true);
  exception when others then
    raise warning 'kaibot.notify_profile_trial_finished: test % finished, notification not sent: %', new.id, sqlerrm;
  end;
  return null;
end $$;
revoke all on function kaibot.notify_profile_trial_finished() from public, anon, authenticated, service_role;

create or replace trigger profile_trial_notify after update of state on kaibot.run_profile_trial for each row
  when (old.state = 'running' and new.state in ('done', 'could_not_run'))
  execute function kaibot.notify_profile_trial_finished();

revoke all on function kaibot.plan_left_out(bigint, text, date), kaibot.notify_handle(bigint, timestamptz), kaibot.notify_due(timestamptz)
  from public, anon, authenticated;

commit;
