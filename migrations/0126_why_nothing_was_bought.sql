-- 0126 (frontend, 26 Dec 2026; audit loop, R15-APP-1, -4 and -6): why nothing was bought, and a broker that could not be read.
--
-- Status (applied or pending): docs/ops/migrations_pending.md.
-- After 0124 (refused without it). Independent of 0125. Before or after the website, the apps and the engine: the engine
-- writes the same events, and an engine that does not know the new codes of its heartbeat never sends them.
--
-- What changes. Read functions and the notifier's words; every signature and right stays.
-- 1) The push of `reconcile_blocked` and the reminder no longer say that the books differ when the broker just could not be
--    read. The reminder also names an account that could not be read, a restricted account, shorting that is on, and a
--    Custom rule's own stop on buying.
-- 2) kb_multiday_plan: new keys `paused` (the limit of the rule that held the plan's buys: week_loss, month_loss,
--    losing_sales, or null) and `unaffordable` (the stocks of which one share costs more than the size), so Activity can say it.
-- 3) The summary of a send says the same. When a send had no order for one of these reasons, one notification says so.
-- No table, index, constraint or row changes. Any time, also while the engine runs (it calls none of them). Changes no
-- order, size, price or stop. Creates no trial.
--
-- Check after applying (read-only):
--   select count(*) from pg_proc where prosrc like '%0126%' and proname in ('notify_buying_stopped', 'notify_safety_text', 'notify_due', 'kb_multiday_plan');  -- 4
--   select has_function_privilege('authenticated', 'kaibot.plan_left_out(bigint, text, date)', 'execute');   -- false
--   select has_function_privilege('anon', 'public.kb_multiday_plan(bigint)', 'execute');                     -- false

begin;

-- #1519 (audit 6 B6-3): refuses to run over a database that already has a later migration, so re-running this
-- file can never put back older function bodies (docs/ops/migrations_pending.md, "Never").
do $kb_level$
declare lvl integer;
begin
  if to_regprocedure('public.kb_schema_level()') is not null then
    execute 'select public.kb_schema_level()' into lvl;
    if lvl > 126 then
      raise exception '0126 is older than this database (schema level %): an applied migration is never run again (#1519)', lvl;
    end if;
  end if;
end
$kb_level$;

do $kb_need$
begin
  if to_regprocedure('kaibot.notify_run_state(bigint)') is null or to_regprocedure('kaibot.plan_held(bigint, date, text)') is null then
    raise exception '0126 needs 0124: apply it first';
  end if;
end
$kb_need$;

set local lock_timeout = '5s';  -- as every file: behind a long reader it fails instead, nothing changed

-- a comparison (`{ok, diffs}`) that found no difference: the broker could not be read for it (engine/reconcile.py)
create or replace function kaibot.notify_unread(p jsonb) returns boolean
language sql immutable set search_path = '' as $$
  select coalesce(jsonb_typeof(p->'diffs') = 'array' and jsonb_array_length(p->'diffs') > 0
                  and not jsonb_path_exists(p->'diffs', '$[*] ? (!(@.kind == "unavailable"))') and coalesce(p->>'more', '0') = '0', false)
$$;

-- what the day's plan (`multi_day_plan`, engine/live_daily.py) says of the buys it left out
create or replace function kaibot.plan_pause(p jsonb) returns text
language sql immutable set search_path = '' as $$
  select p->>'paused' where p->>'paused' in ('week_loss', 'month_loss', 'losing_sales')
$$;
-- without the stocks that have a target: a held one is sold or resized, and its order says so
create or replace function kaibot.plan_unaffordable(p jsonb) returns text[]
language sql immutable set search_path = '' as $$
  select coalesce(array_agg(u.s order by u.o), '{}')
    from jsonb_array_elements_text(case when jsonb_typeof(p #> '{sizing,left_out,unaffordable}') = 'array' then p #> '{sizing,left_out,unaffordable}' else '[]'::jsonb end) with ordinality u(s, o)
   where not exists (select 1 from jsonb_array_elements(case when jsonb_typeof(p->'targets') = 'array' then p->'targets' else '[]'::jsonb end) t where t->>0 = u.s)
$$;
-- the same in words, of the newest plan of that day; null when it left nothing out. `p_key`: "trend_momentum#57" or the rule alone.
-- The website says the same (apps/web/src/lib/planwords.ts leftOut)
create or replace function kaibot.plan_left_out(p_run bigint, p_key text, p_session date) returns text
language sql stable security definer set search_path = '' as $$
  select nullif(concat_ws(' ',
      case kaibot.plan_pause(e.payload) when 'week_loss' then 'Your rule had paused buying: its limit for a week''s loss was reached.'
        when 'month_loss' then 'Your rule had paused buying: its limit for a month''s loss was reached.'
        when 'losing_sales' then 'Your rule had paused buying: its limit of losing sales in a row was reached.' end,
      case when kaibot.plan_unaffordable(e.payload) <> '{}' then 'Not bought: ' || kaibot.notify_names(kaibot.plan_unaffordable(e.payload))
        || '. One share costs more than the rule puts in a stock with this pot.' end), '')
    from kaibot.event e
   where e.run_id = p_run and e.type = 'multi_day_plan' and e.payload->>'strategy' = split_part(p_key, '#', 1) and e.payload->>'session' = p_session::text
   order by e.id desc limit 1
$$;
revoke all on function kaibot.notify_unread(jsonb), kaibot.plan_pause(jsonb), kaibot.plan_unaffordable(jsonb), kaibot.plan_left_out(bigint, text, date)
  from public, anon, authenticated, service_role;

-- 0124's body: more of the heartbeat's codes in words
create or replace function kaibot.notify_buying_stopped(p_now timestamptz) returns text
language sql stable security definer set search_path = '' as $$
  select case h.detail->>'entry_block'
           when 'halted' then 'A safety stop is in force'
           when 'daily_stop' then 'The daily stop is in force'
           when 'reconcile_difference' then case when kaibot.notify_unread(h.detail->'reconcile') then 'The books could not be compared with the broker'
                                                 else 'The books and the broker differ' end
           -- 0126: what was read and what could not be; the last three only report a hold (engine/state.py REPORTED_HOLDS)
           when 'account_unread' then 'The paper account could not be read'
           when 'session_start_incomplete' then 'The start of the day is not finished'
           when 'account_restricted' then 'Alpaca restricts the paper account'
           when 'shorting_on' then 'Shorting is on in the paper account'
           when 'rule_pause' then 'Your rule paused buying' || coalesce(': ' || case
             when h.detail->>'entry_block_why' ~ '^(week|month) loss: [0-9.]+%' then 'the pot fell '
               || substring(h.detail->>'entry_block_why' from '^[a-z]+ loss: ([0-9.]+%)') || ' or more this ' || substring(h.detail->>'entry_block_why' from '^[a-z]+')
             when h.detail->>'entry_block_why' ~ '^losing sales: [0-9]+' then substring(h.detail->>'entry_block_why' from '^losing sales: ([0-9]+)') || ' losing sales in a row'
             end, '')
           else 'A check that every buy needs is not passed' end
    from kaibot.heartbeat h
   where h.process = 'engine' and h.ts >= p_now - interval '5 minutes' and h.detail->>'entry_block' not in ('paused', 'market_filter_off')
$$;

-- 0112's body: a broker that could not be read
create or replace function kaibot.notify_safety_text(p_type text, p jsonb, out title text, out body text)
language plpgsql immutable set search_path = '' as $$
declare
  step text := p->>'step';
begin
  title := case p_type
    when 'halt' then 'Halted: kaibo stopped new buys'
    when 'multi_day_sale_refused' then 'The broker refused a sale all through the send window'
    when 'watchdog_flatten' then case  -- 0112: it is written at every silent close, also when nothing was sold
      when jsonb_typeof(p->'failed') = 'object' and p->'failed' <> '{}'::jsonb then 'The watchdog could not finish at the close'
      when jsonb_typeof(p->'closed') is distinct from 'array' then 'The watchdog acted at the close'
      when jsonb_array_length(p->'closed') = 0 then 'kaibo was silent at the close'
      else 'The watchdog sold day-trade shares' end
    when 'ledger_mismatch' then 'Books differ from the broker'
    when 'reconcile_blocked' then case when kaibot.notify_unread(p) then 'The broker could not be read: new buys wait'  -- 0126
      else 'Books differ from the broker: new buys stopped' end
    when 'account_not_clean' then 'Paper account not clean'
    when 'account_restricted' then 'The paper account is restricted at the broker'
    when 'engine_degraded_start' then 'kaibo started without its database: selling only'
    when 'multi_day_book_ended' then 'The rule reached its stop line: the experiment ended'
    when 'daily_bars_off_session' then 'Daily prices may include trades outside the session'
    when 'multi_day_error' then case step
      when 'sale_unsent' then coalesce(p->>'count', '') || ' due sale' || case when p->>'count' = '1' then '' else 's' end
                              || ' not sent in the window'
      when 'send_window_over' then 'The send window ended before every order went out'
      when 'pass_cap' then 'Some buys were held back: the send reached its cap'
      when 'presend_quotes' then 'Some prices could not be read before the send'
      else 'A step of the daily rule failed: no orders sent' end
    else replace(p_type, '_', ' ') end;
  body := case p_type
    when 'reconcile_blocked' then case when kaibot.notify_unread(p)  -- 0126: nothing wrong was found
      then 'kaibo could not compare its books with the broker. It tries again every 15 minutes while it runs. Sales still go out.'
      else coalesce(p->>'action', p->>'reason', p->>'error', p->>'why', '') end
    when 'halt' then coalesce(p->>'reason', p->>'kind', '')
    when 'watchdog_flatten' then case
      when jsonb_typeof(p->'failed') = 'object' and p->'failed' <> '{}'::jsonb then concat_ws(' ',
        case when p->'failed' ? 'positions' then 'The holdings could not be read.' end,
        'Not sold: ' || (select string_agg(k, ', ' order by k) from jsonb_object_keys(p->'failed') k where k <> 'positions') || '.')
      when jsonb_typeof(p->'closed') = 'array' then case
      when jsonb_array_length(p->'closed') = 0 then
        'The watchdog sold nothing. The holdings stay as they are until kaibo is back.'
      else (select string_agg(s, ', ') from jsonb_array_elements_text(p->'closed') s) end else '' end
    when 'multi_day_sale_refused' then
      coalesce((select string_agg(s->>1, ', ') from jsonb_array_elements(case when jsonb_typeof(p->'sales') = 'array'
                then p->'sales' else '[]'::jsonb end) s), '') || '. ' || coalesce(p->>'action', '')
    when 'multi_day_error' then case step
      when 'sale_unsent' then coalesce((select string_agg(s->>1, ', ') from jsonb_array_elements(
                case when jsonb_typeof(p->'sales') = 'array' then p->'sales' else '[]'::jsonb end) s) || '. ', '')
                || 'They are sent at the next session''s window.'
      else coalesce(p->>'error', '') || coalesce('. ' || (p->>'action'), '') end
    else coalesce(p->>'action', p->>'reason', p->>'error', p->>'why', '') end;
  body := regexp_replace(body, '<[^>]*>', ' ', 'g');  -- a broker's HTML error page says nothing on a lock screen
end $$;

-- 0124's body: what the plan left out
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
      title := case when stop_ is null then 'Buying is paused: no orders go out today' else 'Buying is stopped: no orders go out as it stands' end;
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
    if kaibot.notify_emit('summary:' || s.strategy || ':' || s.session, 'summary', 'No orders went out', kaibot.notify_day(s.session) || '. ' || s.why,
         kaibot.notify_run_url('/activity', s.run_id), 'summary-' || s.session || '-' || s.run_id, null, t + interval '1 day', t) is not null then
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

-- 0124's body with two keys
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
