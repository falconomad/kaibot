-- 0137 (frontend, 28 Dec 2026; audit loop, R50-WEB-1): a week without buys because the market is weak says so.
--
-- Status (applied or pending): docs/ops/migrations_pending.md.
-- After 0136 (refused without it). Any time, also while the engine runs (it calls none of this), and in any order with the website, the apps
-- and the engine: an engine that does not write `risk_off` in its decision (before 28 Dec 2026's install) is told of as before, and a page that
-- does not know the reason leaves it out.
--
-- What changes. The engine writes `risk_off: true` in a `multi_day_decision` that was taken while the market was weak (by default SPY below its
-- 200-day average): the rule then buys nothing. The decision names no stock, so nothing said why.
-- 1) `kaibot.plan_known` (0133's body): such a decision waits for one reason, {"why": "weak", "symbols": []}.
-- 2) `kaibot.plan_limits` (0133's body): the same, before and after the orders. So `kb_multiday_plan` has it in `limits`.
-- 3) `kaibot.limit_words` (0133's body): its sentence, for the plan, the reminder and the summary.
-- Every other answer is the same to the byte. Three functions; their signatures and rights stay. No table, index or column.
--
-- On a database with rows of today: nothing is said again.
-- Changes no order, size, price or stop. Creates no trial.
--
-- Check after applying (read-only; the fingerprints of scripts/migration_body_check.py say the same):
--   select kaibot.limit_words('{"why": "weak", "symbols": []}', true);                    -- The market is weak: the rule buys nothing new.
--   select has_function_privilege('authenticated', 'kaibot.plan_known(bigint)', 'execute');  -- false

begin;

do $kb_level$
declare lvl integer;
begin
  if to_regprocedure('public.kb_schema_level()') is not null then
    execute 'select public.kb_schema_level()' into lvl;
    if lvl > 137 then
      raise exception '0137 is older than this database (schema level %): an applied migration is never run again (#1519)', lvl;
    end if;
  end if;
end
$kb_level$;

do $kb_need$
begin
  if not exists (select 1 from pg_proc p join pg_namespace n on n.oid = p.pronamespace
                  where n.nspname = 'public' and p.proname = 'kb_book_closed' and p.prosrc like '%coalesce(y.qty, x.early_qty) is not null%') then
    raise exception '0137 needs 0136: apply it first';
  end if;
end
$kb_need$;

set local lock_timeout = '5s';  -- as every file: behind a long reader it fails instead, nothing changed

-- ---------- 1) what is known in the evening: 0133's body ----------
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
  if e.p->>'risk_off' = 'true' then  -- 0137: the rule buys nothing while the market is weak, so the decision names no stock
    open := '{}';
    waits := '[{"why": "weak", "symbols": []}]';
    return;
  end if;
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

-- ---------- 2) what was left out: 0133's body ----------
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
    when e.d->>'risk_off' = 'true' then '[{"why": "weak", "symbols": []}]'::jsonb  -- 0137: known in the evening, and still the reason afterwards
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

-- ---------- 3) the sentence: 0133's body ----------
create or replace function kaibot.limit_words(x jsonb, p_now boolean) returns text
language sql immutable set search_path = '' as $$
  select case when x->>'why' = 'weak' then case when p_now then 'The market is weak: the rule buys nothing new.' else 'The market was weak: the rule bought nothing new.' end  -- 0137
    when p_now and x ? 'resize' then ' as far as the size changes make room' when p_now then s.names || case when s.n = 1 then ' is' else ' are' end || ' not bought while ' || case x->>'why'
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

commit;
