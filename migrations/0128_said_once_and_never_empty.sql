-- 0128 (frontend, 26 Dec 2026; audit loop, R17-APP-2): said once, and never empty.
--
-- Status (applied or pending): docs/ops/migrations_pending.md.
-- After 0127 (refused without it). Before or after the website, the apps and the engine: it reads only what the engine writes today.
--
-- What changes. The notifier only; every signature and right stays. No table, index or row changes.
-- 1) A run whose rule is retired (decisions 15 and 17: only the line in the Mac's `.env` brings it back) gets one notification
--    (category safety) at its first `multi_day_no_decision` with `reenable`. The engine writes that event each morning; the
--    trigger on `kaibot.event` now queues it. No other cause of "no decision" is queued.
--
-- On a database with rows of today: nothing old is said. Only events written after applying are queued; a run that is on a
-- retired rule already is told at its next morning.
-- Any time; it takes a short lock on `kaibot.event` for the trigger (an engine's insert waits for it, or it gives up after
-- 5 seconds with nothing changed). Changes no order, size, price or stop. Creates no trial.
--
-- Check after applying (read-only):
--   select count(*) from pg_proc where prosrc like '%0128%' and proname = 'notify_handle';  -- 1
--   select pg_get_triggerdef(oid) like '%multi_day_no_decision%' from pg_trigger where tgname = 'event_notify_outbox';  -- true

begin;

do $kb_level$
declare lvl integer;
begin
  if to_regprocedure('public.kb_schema_level()') is not null then
    execute 'select public.kb_schema_level()' into lvl;
    if lvl > 128 then
      raise exception '0128 is older than this database (schema level %): an applied migration is never run again (#1519)', lvl;
    end if;
  end if;
end
$kb_level$;

do $kb_need$
begin
  if to_regprocedure('kaibot.notify_one_stock(jsonb)') is null or to_regprocedure('kaibot.notify_books_cause(jsonb)') is null then
    raise exception '0128 needs 0127: apply it first';
  end if;
end
$kb_need$;

set local lock_timeout = '5s';  -- as every file: behind a long reader it fails instead, nothing changed

-- 0127's body: a retired rule, once a run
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

-- 0112's list, and a retired rule
create or replace trigger event_notify_outbox after insert on kaibot.event for each row
  when (new.type in ('multi_day_decision', 'multi_day_orders', 'multi_day_fill', 'multi_day_unfilled', 'halt',
                     'multi_day_error', 'multi_day_sale_refused', 'watchdog_flatten', 'ledger_mismatch',
                     'reconcile_blocked', 'account_not_clean', 'account_restricted', 'engine_degraded_start',
                     'multi_day_book_ended', 'daily_bars_off_session',
                     -- 0112: a held store, a lost decision, a failed fetch, and the Mac's own two
                     'multi_day_data_late', 'daily_fetch_failed', 'multi_day_decision_lost', 'mac_alarms_off',
                     'daily_job_failed')
        -- 0128: a retired rule (the other causes of "no decision" are on the pages only)
        or (new.type = 'multi_day_no_decision' and new.payload ? 'reenable'))
  execute function kaibot.notify_enqueue();

commit;
