-- 0127 (frontend, 26 Dec 2026; audit loop, R16-APP-3, R16-APP-4, R16-ENGINE-1, R16-ENGINE-2 and round 15's left item): what the
-- owner is told, and how often.
--
-- Status (applied or pending): docs/ops/migrations_pending.md.
-- After 0126 (refused without it). Before or after the website, the apps and the engine: an engine that does not write
-- `over_orders_max` leaves the new key empty, and nothing else here needs a newer engine.
--
-- What changes. The notifier's words and two read functions; every signature and right stays. No table, index or row changes.
-- 1) kb_multiday_plan: new key `over_orders_max` (the buys a Custom rule's "orders at most" limit left out of the plan), so
--    Activity can say it. The summary of the send says it too.
-- 2) The plan notification names the sales the rule's own lines decided that evening (`multi_day_price_exit`), and its buys
--    count the places of the run's own rule ("at most N stocks") when that is fewer than the notifier's 30. With nothing to
--    name it says "Nothing to sell or buy on <day>" and that sizes may still be adjusted, no longer "No orders on <day>"
--    (the words the push sender has put in their place since round 6; the row itself says them now).
--    The reminder says "no buys" instead of "no orders go out" when stocks are held.
-- 3) `reconcile_blocked` (the engine writes it every 15 minutes while its cause lasts): one notification while the same
--    difference goes on (the same stocks, kinds and amounts, each comparison at most 35 minutes after the one before), and
--    once more after 24 hours of it. Another amount, another stock, a difference that is back after a gap or after an
--    "accept" are said. A refused "accept" is said each time, as before.
--    When every difference holds the buys of its own stock only (a split the paper account has not applied, a fill not in
--    the books, a fill of an order kaibo did not place), it names the stock and says that only its buys wait, not "new buys
--    stopped": the engine buys the rest.
-- 4) The daily stop and kaibo's own pause after three of them get a notification (category safety), once each, from their
--    row in `halt`. No engine change.
-- 5) "No planned orders went out" instead of "No orders went out" when an emergency stop sold that day.
--
-- On a database with rows of today. Nothing that was said is said again, and nothing waits that would now be lost: a
-- message is keyed by its fact, and the keys of plans, reminders, orders and summaries are the same as before. New in the
-- first minute after applying: a daily stop or a pause after three stops whose row is at most two hours old (never one of
-- an earlier day), once. For a `reconcile_blocked` that goes on unchanged and was said in the last 24 hours (under the
-- old key too) nothing more is said until 24 hours have passed. Of the last three days nothing is sent: their plans, reminders and
-- summaries have their keys, and their halt rows are older than two hours. A reminder that is still to come today is
-- written from the row made when the decision came in (its names and numbers), with the new words.
-- Any time, also while the engine runs (it calls none of this). Changes no order, size, price or stop. Creates no trial.
--
-- Check after applying (read-only):
--   select count(*) from pg_proc where prosrc like '%0127%' and proname in ('notify_handle', 'notify_due', 'plan_left_out', 'kb_multiday_plan');  -- 4
--   select has_function_privilege('authenticated', 'kaibot.notify_places(bigint, timestamptz)', 'execute');  -- false
--   select has_function_privilege('anon', 'public.kb_multiday_plan(bigint)', 'execute');                     -- false

begin;

do $kb_level$
declare lvl integer;
begin
  if to_regprocedure('public.kb_schema_level()') is not null then
    execute 'select public.kb_schema_level()' into lvl;
    if lvl > 127 then
      raise exception '0127 is older than this database (schema level %): an applied migration is never run again (#1519)', lvl;
    end if;
  end if;
end
$kb_level$;

do $kb_need$
begin
  if to_regprocedure('kaibot.plan_left_out(bigint, text, date)') is null or to_regprocedure('kaibot.notify_unread(jsonb)') is null then
    raise exception '0127 needs 0126: apply it first';
  end if;
end
$kb_need$;

set local lock_timeout = '5s';  -- as every file: behind a long reader it fails instead, nothing changed

-- the stocks whose buy the rule's "orders at most" limit left out of the day's plan (`multi_day_plan`.over_orders_max, engine/live_daily.py)
create or replace function kaibot.plan_over_orders_max(p jsonb) returns text[]
language sql immutable set search_path = '' as $$
  select coalesce(array_agg(u.s order by u.o), '{}')
    from jsonb_array_elements_text(case when jsonb_typeof(p->'over_orders_max') = 'array' then p->'over_orders_max' else '[]'::jsonb end) with ordinality u(s, o)
   where not exists (select 1 from jsonb_array_elements(case when jsonb_typeof(p->'targets') = 'array' then p->'targets' else '[]'::jsonb end) t where t->>0 = u.s)
$$;
revoke all on function kaibot.plan_over_orders_max(jsonb) from public, anon, authenticated, service_role;

-- 0126's body: with the "orders at most" limit. The website says the same (apps/web/src/lib/planwords.ts leftOut)
create or replace function kaibot.plan_left_out(p_run bigint, p_key text, p_session date) returns text
language sql stable security definer set search_path = '' as $$
  select nullif(concat_ws(' ',
      case kaibot.plan_pause(e.payload) when 'week_loss' then 'Your rule had paused buying: its limit for a week''s loss was reached.'
        when 'month_loss' then 'Your rule had paused buying: its limit for a month''s loss was reached.'
        when 'losing_sales' then 'Your rule had paused buying: its limit of losing sales in a row was reached.' end,
      case when kaibot.plan_over_orders_max(e.payload) <> '{}' then 'Not bought: ' || kaibot.notify_names(kaibot.plan_over_orders_max(e.payload))
        || ': your rule''s limit of orders a day.' end,  -- 0127
      case when kaibot.plan_unaffordable(e.payload) <> '{}' then 'Not bought: ' || kaibot.notify_names(kaibot.plan_unaffordable(e.payload))
        || '. One share costs more than the rule puts in a stock with this pot.' end), '')
    from kaibot.event e
   where e.run_id = p_run and e.type = 'multi_day_plan' and e.payload->>'strategy' = split_part(p_key, '#', 1) and e.payload->>'session' = p_session::text
   order by e.id desc limit 1
$$;

-- how many stocks the run may hold: the notifier's own number, or the run's rule when that allows fewer (R16-ENGINE-2).
-- A run without a rule of its own, or one that cannot be read, has the notifier's number as before
create or replace function kaibot.notify_places(p_run bigint, p_at timestamptz) returns int
language plpgsql stable security definer set search_path = '' as $$
declare
  own int;
begin
  begin
    own := (public.kb_engine_run_profile(p_run, p_at)->'effective'->>'max_names')::numeric::int;
  exception when others then
    own := null;
  end;
  return least((select c.max_names from kaibot.notify_config c), case when own > 0 then own end);
end $$;
revoke all on function kaibot.notify_places(bigint, timestamptz) from public, anon, authenticated, service_role;

-- what a `reconcile_blocked` is about: the broker could not be read, or which stocks differ in which way and by how much
-- (R16-APP-3). The amount is what the engine itself takes for "the same difference" (engine/reconcile.py `Difference.offset`:
-- broker minus books), so a sale or a fill on both sides is no new difference, and one more share or dollar is. A read that
-- failed beside a difference does not make another cause of it
create or replace function kaibot.notify_books_cause(p jsonb) returns text
language sql immutable set search_path = '' as $$
  select case when kaibot.notify_unread(p) then 'unread' else 'differ-' || md5(coalesce(p->>'more', '0') || ';' || coalesce((
      select string_agg(y.k, ',' order by y.k)
        from (select coalesce(x->>'kind', '') || ' ' || coalesce(x->>'symbol', '') || ' ' || case
                 when x->>'kind' = 'quantity' and jsonb_typeof(x->'broker') = 'number' and jsonb_typeof(x->'ledger') = 'number'
                   then round((x->>'broker')::numeric - (x->>'ledger')::numeric, 6)::text
                 when x->>'kind' = 'cash' and jsonb_typeof(x->'broker_change') = 'number' and jsonb_typeof(x->'ledger_change') = 'number'
                   then round((x->>'broker_change')::numeric - (x->>'ledger_change')::numeric, 2)::text
                 when x->>'kind' = 'foreign_fill' then coalesce(x->>'activity', '')
                 when x->>'kind' = 'unbooked' then concat_ws('/', x->>'coid', x->>'venue', x->>'booked', x->>'aged')
                 else (x - 'action' - 'error' - 'tolerance')::text end as k
                from jsonb_array_elements(case when jsonb_typeof(p->'diffs') = 'array' then p->'diffs' else '[]'::jsonb end) x
               where x->>'kind' is distinct from 'unavailable') y), '')) end
$$;
revoke all on function kaibot.notify_books_cause(jsonb) from public, anon, authenticated, service_role;

-- A `reconcile_blocked` of nothing but differences that hold the buys of their own stock (engine/reconcile.py SYMBOL_ONLY: a split
-- the paper account has not applied, a fill not in the books, a fill of an order kaibo did not place): the engine buys the
-- rest, so "new buys stopped" is not true of it. Its own words, as the pages say it (R16-APP-5). No title: not such a state
-- (a share or cash difference, a failed read or a list cut short beside it stops every buy)
create or replace function kaibot.notify_one_stock(p jsonb, out title text, out body text)
language plpgsql immutable set search_path = '' as $$
declare
  d jsonb := case when jsonb_typeof(p->'diffs') = 'array' then p->'diffs' else '[]'::jsonb end;
  names text;
  splits text;
  aged text;
  fresh boolean;
  foreign_ boolean;
begin
  if jsonb_array_length(d) = 0 or coalesce(p->>'more', '0') <> '0'
     or exists (select 1 from jsonb_array_elements(d) x
                 where x->>'kind' is null or x->>'kind' not in ('split_not_applied_at_venue', 'foreign_fill', 'unbooked')
                    or coalesce(x->>'symbol', '') = '') then
    return;
  end if;
  select string_agg(y.s, ', ' order by y.s), string_agg(y.s, ', ' order by y.s) filter (where y.split),
         string_agg(y.s, ', ' order by y.s) filter (where y.aged), bool_and(y.fresh), bool_and(y.foreign_)
    into names, splits, aged, fresh, foreign_
    from (select x->>'symbol' as s, bool_or(x->>'kind' = 'split_not_applied_at_venue') as split,
                 bool_or(x->>'kind' = 'unbooked' and x->>'aged' = 'true') as aged,
                 bool_and(x->>'kind' = 'unbooked' and x->>'aged' is distinct from 'true') as fresh,
                 bool_and(x->>'kind' = 'foreign_fill') as foreign_
            from jsonb_array_elements(d) x group by x->>'symbol') y;
  title := case when splits = names then names || ': a split is not applied in the paper account'
                when aged is not null then aged || ': a fill was never reported. Book it or accept it'
                when foreign_ then names || ': the broker filled an order kaibo did not place'
                when fresh then names || ': a fill is not in the books yet'
                else 'Books differ from the broker in ' || names || ' only' end;
  body := 'Only buys of ' || names || ' wait. No other buy is stopped by this.'
          || coalesce(' Ask Alpaca support to apply the split of ' || splits || ' to the paper position.', '')
          || coalesce(' The broker says an order of ' || aged || ' filled and never sent the report: decide on Safety.', '')
          || case when fresh then ' It usually clears by itself within minutes.' else '' end;
end $$;
revoke all on function kaibot.notify_one_stock(jsonb) from public, anon, authenticated, service_role;

-- 0124's body: the sales of the rule's own lines, the run's own number of stocks, one notification for a cause of
-- `reconcile_blocked`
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
begin
  select ev.id, ev.ts, ev.type, ev.payload, ev.run_id into e from kaibot.event ev where ev.id = p_event;
  if not found then
    return 'gone';
  end if;
  p := e.payload;
  rule := kaibot.notify_run_key(coalesce(p->>'strategy', ''), e.run_id);  -- 0124: the rule and the run
  select r.status into run_st from kaibot.run r where r.id = e.run_id;

  if e.type = 'multi_day_decision' then
    if coalesce((p->>'decides')::boolean, true) is false or p->>'fill_session' is null then
      return 'no decision';
    end if;
    d := (p->>'fill_session')::date;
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
    if not kaibot.notify_said('plan', rule, d, e.id) then  -- 0124
      perform kaibot.notify_emit('plan:' || rule || ':' || d, 'plan', title, body, kaibot.notify_run_url('/activity', e.run_id),
                                 'plan-' || d, e.id, coalesce(c_at, t) + interval '1 day', t);
    end if;
    return 'plan';

  elsif e.type = 'multi_day_orders' then
    d := (p->>'session')::date;
    select n.sells into sells from kaibot.notify_send n where n.strategy = rule and n.session = d;
    for x in select * from jsonb_array_elements(case when jsonb_typeof(p->'sent') = 'array' then p->'sent' else '[]'::jsonb end) loop
      continue when x->>'symbol' is null or x->>'side' not in ('buy', 'sell');
      insert into kaibot.notify_order as o (strategy, session, symbol, side, run_id, purpose, ordered, coids, state, reason)
        values (rule, d, x->>'symbol', x->>'side', e.run_id, x->>'side', (x->>'qty')::numeric,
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
    q := (p->>'qty')::numeric;
    if q is null or q <= 0 or p->>'symbol' is null or p->>'side' not in ('buy', 'sell') then
      return 'not a fill';
    end if;
    d := kaibot.notify_session_of(p->>'coid', coalesce((p->>'ts')::timestamptz, e.ts));
    insert into kaibot.notify_order as o (strategy, session, symbol, side, run_id, purpose, coids, filled, value, last_fill_ts)
      values (rule, d, p->>'symbol', p->>'side', e.run_id, coalesce(p->>'purpose', p->>'side'),
              array_remove(array[p->>'coid'], null), q, q * (p->>'px')::numeric,
              coalesce((p->>'ts')::timestamptz, e.ts))
      on conflict (strategy, session, symbol, side) do update set
        filled = o.filled + excluded.filled, value = o.value + excluded.value, run_id = coalesce(o.run_id, excluded.run_id),
        purpose = case when excluded.purpose = 'stop' then 'stop' else coalesce(o.purpose, excluded.purpose) end,
        coids = case when excluded.coids[1] is null or excluded.coids[1] = any (o.coids) then o.coids
                     else o.coids || excluded.coids end,
        last_fill_ts = greatest(o.last_fill_ts, excluded.last_fill_ts);
    return 'fill';

  elsif e.type = 'multi_day_unfilled' then
    if p->>'symbol' is null or p->>'side' not in ('buy', 'sell') then
      return 'not an order';
    end if;
    d := coalesce((p->>'session')::date, kaibot.notify_session_of(p->>'coid', e.ts));
    insert into kaibot.notify_order as o (strategy, session, symbol, side, run_id, purpose, ordered, coids, state, unfilled_seen)
      values (rule, d, p->>'symbol', p->>'side', e.run_id, coalesce(p->>'purpose', p->>'side'), (p->>'qty')::numeric,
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

-- 0126's body: "no buys", the daily stop and the pause after three, "No planned orders went out"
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
begin
  -- the reminder: 10 minutes before the send window
  for s in select * from kaibot.notify_send ns
            where ns.send_at is not null and t >= ns.send_at - interval '10 minutes' and t < ns.send_at
              and cardinality(ns.sells) + cardinality(ns.buys) > 0 loop
    select g.run_id, g.state into r_id, st from kaibot.notify_run_state(s.decision_event_id) g;  -- 0124
    continue when st = 'over' or kaibot.notify_said('reminder', s.strategy, s.session, s.decision_event_id);
    stop_ := case when st <> 'paused' then kaibot.notify_buying_stopped(t) end;
    held_ := (st = 'paused' or stop_ is not null) and cardinality(s.buys) > 0;
    mins := greatest(1, ceil(extract(epoch from (s.send_at - t)) / 60)::int);
    if held_ and cardinality(s.sells) = 0 then  -- nothing goes out
      -- 0127 (R16-ENGINE-1): with stocks held, sizes may still be adjusted: "no buys", not "no orders go out"
      title := case when stop_ is null then 'Buying is paused: no ' || case when coalesce(s.held, 0) > 0 then 'buys' else 'orders go out' end || ' today'
                    else 'Buying is stopped: no ' || case when coalesce(s.held, 0) > 0 then 'buys' else 'orders go out' end || ' as it stands' end;
      body := 'Planned for ' || kaibot.notify_clock(s.send_at, tz) || ': buy ' || kaibot.notify_names(s.buys)
              || case when stop_ is null then '. Nothing is bought unless you resume before then.'
                      else '. ' || stop_ || '. Nothing is bought unless that ends before then.' end;
    else
      title := 'Orders go out in ' || mins || ' minute' || case when mins = 1 then '' else 's' end || ': '
           || concat_ws(', ', case when cardinality(s.sells) > 0 then kaibot.notify_count(cardinality(s.sells), 'sell', 'sells') end,
                              case when held_ then 'no buys while buying is ' || case when stop_ is null then 'paused' else 'stopped' end
                                   when cardinality(s.buys) > 0 then 'up to ' || kaibot.notify_count(cardinality(s.buys), 'buy', 'buys') end);
      body := concat_ws('; ', case when cardinality(s.sells) > 0 then 'sell ' || kaibot.notify_names(s.sells) end,
                              case when cardinality(s.buys) > 0 and not held_ then 'buy ' || kaibot.notify_names(s.buys) end);
      body := 'At ' || kaibot.notify_clock(s.send_at, tz) || '. ' || upper(left(body, 1)) || substr(body, 2) || '.'
              || case when not held_ then '' when stop_ is null then ' Planned but paused: buy ' || kaibot.notify_names(s.buys) || '.'
                      else ' Planned but held back: buy ' || kaibot.notify_names(s.buys) || '. ' || stop_ || '.' end;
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
    if live->>'verdict' in ('stale', 'error', 'missing') then
      if kaibot.notify_emit('silent:' || today, 'safety', 'kaibo is not running',
           'It cannot send orders until it is back.'
             || coalesce(' Last sign of life: ' || kaibot.notify_when((live->>'ts')::timestamptz, tz) || '.', ''),
           '/safety', 'silent-' || today, null, t + interval '1 day', t) is not null then
        n := n + 1;
      end if;
      if exists (select 1 from kaibot.notify_send x cross join lateral kaibot.notify_run_state(x.decision_event_id) g
                  where x.session = today and x.send_at <= t
                    and cardinality(x.sells) + case when g.state = 'paused' then 0 else cardinality(x.buys) end > 0
                    and g.state <> 'over')  -- 0124: of a run that goes on
         and kaibot.notify_emit('silent-send:' || today, 'safety', 'Orders are due and kaibo is not running',
               'The send window is open now; nothing goes out until kaibo is back.', '/safety', 'silent-send-' || today,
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

-- 0126's body with one key more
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
        'note', case when plan.p is null then 'sized at 09:00 ET on the fill session' else plan.p->>'note' end
      ) as obj
      from (select distinct on (e.payload->>'strategy') e.payload->>'strategy' as rule, e.payload as p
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

commit;
