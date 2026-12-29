-- 0143 (frontend, 28 Dec 2026; audit loop, round 72): the words of a decision that was made up a day late.
--
-- Status (applied or pending): docs/ops/migrations_pending.md.
-- After 0142 (refused without it). Any time, also while the engine runs (it calls none of this), and in any order with the website and the apps.
--
-- What changes, first for a decision whose prices came too late for its own day.
-- `kaibot.plan_known` (0142's body, R72-WEB-1, R72-PHONE-1): what holds its buys back was read for the missed day. It is now read for the day its
-- orders go out: the level or the rule's limits in force then, and the rule's own pause. And for every decision of an own rule (R73-WEB-1): the
-- share "Cash aside" leaves for stocks holds buys back too, not only "In stocks overall".
-- `kaibot.plan_left_out` (0133's body, R72-WEB-2): "No orders went out" gave a limit as the reason of a day that had no decision at all.
-- Two functions; their signatures and rights stay. No table, index or column. No key is new.
-- Changes no order, size, price or stop. Creates no trial.
--
-- Check after applying (read-only; the fingerprints of scripts/migration_body_check.py say the same):
--   select proname, prosrc like '%loop d := d + 1; end loop;%' or prosrc like '%''no decision''%' from pg_proc where proname in ('plan_known', 'plan_left_out');  -- true, true

begin;

do $kb_level$
declare lvl integer;
begin
  if to_regprocedure('public.kb_schema_level()') is not null then
    execute 'select public.kb_schema_level()' into lvl;
    if lvl > 143 then
      raise exception '0143 is older than this database (schema level %): an applied migration is never run again (#1519)', lvl;
    end if;
  end if;
end
$kb_level$;

do $kb_need$
begin
  if not exists (select 1 from pg_proc p join pg_namespace n on n.oid = p.pronamespace
                  where n.nspname = 'kaibot' and p.proname = 'plan_known' and p.prosrc like '%holds every stock at half its size%') then
    raise exception '0143 needs 0142: apply it first';
  end if;
end
$kb_need$;

set local lock_timeout = '5s';  -- as every file: behind a long reader it fails instead, nothing changed

create or replace function kaibot.plan_known(p_event bigint, out open text[], out waits jsonb)
language plpgsql stable security definer set search_path = '' as $$
declare
  e record; l record; r record;
  cands text[]; named text[]; sold text[]; over_ text[];
  n int; d date; eff jsonb; lim jsonb;
  most numeric; sector_most numeric; kept numeric; all_ numeric; tol numeric; pct numeric; sizes boolean;
  why_ text;  -- 0139
begin
  select ev.id, ev.run_id, ev.ts, ev.payload as p into e from kaibot.event ev where ev.id = p_event and ev.type = 'multi_day_decision';
  if not found then return; end if;
  cands := coalesce((select array_agg(b order by o) from jsonb_array_elements_text(
             case when jsonb_typeof(e.p->'buy_candidates') = 'array' then e.p->'buy_candidates'
                  when jsonb_typeof(e.p->'buy') = 'array' then e.p->'buy' else '[]'::jsonb end) with ordinality b(b, o)), '{}');
  if e.p->>'risk_off' = 'true' then  -- 0137: the rule buys nothing while the market is weak, so the decision names no stock
    open := '{}';
    waits := '[{"why": "weak", "symbols": []}]';
    -- 0142 (R70-PHONE-1): "Hold half" sells there too: half of every stock, at the first decision in a weak market
    -- (R71-WEB-1: by the version the engine decided with: the one in force at the last 09:30 open before it)
    if public.kb_engine_run_profile(e.run_id, greatest(((e.p->>'session')::date + time '09:30') at time zone 'America/New_York',
         case when (e.ts at time zone 'America/New_York')::time >= '09:30' then ((e.ts at time zone 'America/New_York')::date + time '09:30') at time zone 'America/New_York' end)
       )->'effective'->>'market_action' = 'hold_half' and exists (
         select 1 from jsonb_object_keys(case when jsonb_typeof(e.p->'held') = 'object' then e.p->'held' else '{}'::jsonb end)) then
      waits := '[{"why": "rule", "symbols": [], "text": "The market is weak: your rule holds every stock at half its size and buys nothing new"}]';
    end if;
    return;
  end if;
  n := kaibot.plan_places(p_event);
  named := coalesce(cands[1:n], '{}');
  open := named;
  if cardinality(named) = 0 or coalesce(e.p->>'session', '') !~ '^\d{4}-\d\d-\d\d$' or coalesce(e.p->>'fill_session', '') !~ '^\d{4}-\d\d-\d\d$' then return; end if;
  d := (e.p->>'fill_session')::date;
  -- 0143 (R72-WEB-1, R72-PHONE-1): made up after that day's own send window: the orders go out at the next close, by the limits and the pause of that day
  while d < (e.p->>'fill_session')::date + 14 and coalesce(kaibot.notify_close_at(d) - interval '3 minutes' <= e.ts, true) loop d := d + 1; end loop;
  -- 0139 (R53-WEB-1): the rule's own limit has paused its buys for the session of these orders: the engine's check-in says so from the last send
  -- until this one (engine/live_daily.py `reported_hold`), by the check-in's own time, however old it is
  select kaibot.notify_buying_stopped(h.ts) into why_ from kaibot.heartbeat h
   where h.process = 'engine' and h.detail->>'entry_block' = 'rule_pause' and h.ts >= e.ts - interval '5 minutes' and h.ts < kaibot.notify_close_at(d) - interval '3 minutes';
  -- R54-PHONE-1: before that day's open the engine reports by the version of the session that closed; limits saved since then are in force at the open
  if why_ is not null and exists (select 1 from kaibot.heartbeat h where h.process = 'engine' and h.ts < (d + time '09:30') at time zone 'America/New_York')
     and (select count(distinct array[x->>'week_loss_pct', x->>'month_loss_pct', x->>'losing_sales_max'])
            from (select public.kb_engine_run_profile(e.run_id, (g + time '09:30') at time zone 'America/New_York')->'effective' as x
                    from unnest(array[(e.p->>'session')::date, d]) g) y) > 1 then
    why_ := null;
  end if;
  if why_ is not null then
    open := '{}';
    waits := jsonb_build_array(jsonb_build_object('why', 'rule', 'symbols', '[]'::jsonb, 'text', why_));
    return;
  end if;
  select x.cash, x.gross * 100 as pct, x.close_equity as eq into l from kaibot.ledger_day x where x.run_id = e.run_id and x.session = (e.p->>'session')::date;
  if not found or coalesce(l.eq, 0) <= 0 or l.cash is null then return; end if;

  -- the limits in force on the day of the orders: the level's (the newest change up to that day), or a Custom rule's own; null there: switched off
  select x.kind, x.level into r from (select p.kind, r_.level from kaibot.run r_ left join kaibot.run_profile p on p.id = r_.profile_id where r_.id = e.run_id) x;
  select y into lim from jsonb_array_elements(kaibot.book_level_limits()) y
   where y->>'level' = coalesce((select s.level from kaibot.segment s where s.run_id = e.run_id and s.from_session <= d order by s.from_session desc, s.id desc limit 1), r.level);
  if r.kind = 'custom' then
    eff := public.kb_engine_run_profile(e.run_id, (d + time '09:30') at time zone 'America/New_York')->'effective';
    if eff is null then return; end if;
    -- 0143 (R73-WEB-1): never more than "Cash aside" leaves, as the engine counts it (risk/gate.py); up to 3% is the reserve below
    most := least(coalesce((eff->>'max_exposure_pct')::numeric, 100), 100 - case when (eff->>'min_cash_pct')::numeric > 3 then (eff->>'min_cash_pct')::numeric else 0 end);
    sector_most := coalesce((eff->>'max_sector_pct')::numeric, 100);
  else
    most := (lim->>'max_exposure_pct')::numeric;
    sector_most := (lim->>'max_sector_pct')::numeric;
  end if;
  if most is null or sector_most is null then return; end if;
  -- every second week (strategies/momentum.py resize_week: even weeks since 1970; the band rule never), or a Custom rule's own setting at every decision
  sizes := e.p->>'strategy' is distinct from 'mom_12_1_band' and ((e.p->>'fill_session')::date - date '1969-12-29') / 7 % 2 = 0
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
     and e.payload->>'note' is distinct from 'no decision'  -- 0143 (R72-WEB-2): nothing went out because there was no decision, not for a limit
   order by e.id desc limit 1
$$;

commit;
