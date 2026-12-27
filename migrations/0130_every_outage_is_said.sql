-- 0130 (frontend, 27 Dec 2026; audit loop, R19-APP-1): every outage of kaibo is said, once.
--
-- Status (applied or pending): docs/ops/migrations_pending.md.
-- After 0129 (refused without it). Before or after the website, the apps and the engine.
--
-- What changes. `kaibot.notify_due` only (0127's body); its signature and rights stay. No table, index or column.
-- "kaibo is not running" had one key for the day, so a second outage on the same day was never said: 15:30 no sign of life,
-- a push; 16:00 back; 20:30 no sign of life again, nothing. The same for "Orders are due and kaibo is not running".
--   Key: the day and the time of the last check-in, which stands still while the check-in is stale. For an engine that fails at every
--   pass (its check-ins go on) or that has no check-in at all: the day only, as before.
--   One outage is said once: it is over when a check-in says that kaibo runs (not one that says starting, preparing, stopped or error).
--   So an engine that stops, is started, fails and stops again is one outage. When it was last seen running is one row of
--   `kaibot.deadman_mark` (`notify_engine_back`), written each minute of market hours.
--   At most one "kaibo is not running" in 30 minutes: an engine that comes and goes sends two an hour and not one every few minutes. One
--   that is held back by this and still down when the half hour is over is said then. "Orders are due" has no such pause: its
--   window is the ten minutes before the close, and an outage takes at least three minutes to be seen.
--   An outage that goes on into the next trading day is said again then, as before.
--   The notification's tag has the same time: with one tag for the day a phone put the second in the first one's place without a sound.
--
-- On a database with rows of today: what was said today under the old key counts as said until kaibo has been seen running.
-- Any time, also while the engine runs (it calls none of this). Changes no order, size, price or stop. Creates no trial.
--
-- Check after applying (read-only):
--   select prosrc like '%notify_engine_back%' from pg_proc where oid = 'kaibot.notify_due(timestamptz)'::regprocedure;  -- true
--   select has_function_privilege('authenticated', 'kaibot.notify_due(timestamptz)', 'execute');  -- false
--   select since from kaibot.deadman_mark where name = 'notify_engine_back';  -- in market hours: the last minute kaibo was seen running

begin;

do $kb_level$
declare lvl integer;
begin
  if to_regprocedure('public.kb_schema_level()') is not null then
    execute 'select public.kb_schema_level()' into lvl;
    if lvl > 130 then
      raise exception '0130 is older than this database (schema level %): an applied migration is never run again (#1519)', lvl;
    end if;
  end if;
end
$kb_level$;

do $kb_need$
begin
  if to_regprocedure('kaibot.book_difference(bigint, date)') is null then
    raise exception '0130 needs 0129: apply it first';
  end if;
end
$kb_need$;

set local lock_timeout = '5s';  -- as every file: behind a long reader it fails instead, nothing changed

-- 0127's body: the engine silent in market hours, each outage once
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
                    and cardinality(x.sells) + case when g.state = 'paused' then 0 else cardinality(x.buys) end > 0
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
revoke all on function kaibot.notify_due(timestamptz) from public, anon, authenticated;

commit;
