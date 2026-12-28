-- 0142 (frontend, 28 Dec 2026; audit loop, rounds 66 to 71): a plan notification held by quiet hours says what holds when they end,
-- and "Orders done" waits for the whole of "Sell everything".
--
-- Status (applied or pending): docs/ops/migrations_pending.md.
-- After 0141 (refused without it). Any time, also while the engine runs (it calls none of this), and in any order with the website and the apps.
--
-- What changes. `kaibot.notify_tick` (0120's body, R66-PHONE-1): the plan's notification is written when the engine decides, and quiet hours
-- hold it until the morning. Paused, resumed or told to sell everything in between, it still said the night's words. Just before it is first
-- sent it is now worked out once more and takes the words of that moment; nothing pressed, nothing changes. One sent at once keeps its words.
-- `kaibot.notify_due` (0133's body, R67-WEB-1, R68-WEB-1): with "Sell everything", a new run or a run's own end line the engine reports each filled sale but no list of what it
-- sent. With one stock halted the summary said "18 sold, all filled" minutes later. It now waits until all is sold, or until 25
-- minutes after the close, and then says "not everything is sold yet".
-- `kaibot.plan_known` (0139's body, R70-PHONE-1): in a weak market a Custom rule with "Hold half" sells half of every stock; the plan said that
-- there is nothing to sell. It now says that the rule holds every stock at half its size. The website and the apps show the same words;
-- `kaibot.plan_limits` (0139's body, R71-PHONE-1) gives them also when the decision was made up late.
-- Four functions; their signatures and rights stay. No table, index or column. No key is new.
-- Changes no order, size, price or stop. Creates no trial.
--
-- Check after applying (read-only; the fingerprints of scripts/migration_body_check.py say the same):
--   select proname, prosrc like '%only the words%' or prosrc like '%s.selling%' or prosrc like '%hold_half%half its size%' or prosrc like '%''no decision''%' from pg_proc
--    where proname in ('notify_tick', 'notify_due', 'plan_known', 'plan_limits');  -- four times true

begin;

do $kb_level$
declare lvl integer;
begin
  if to_regprocedure('public.kb_schema_level()') is not null then
    execute 'select public.kb_schema_level()' into lvl;
    if lvl > 142 then
      raise exception '0142 is older than this database (schema level %): an applied migration is never run again (#1519)', lvl;
    end if;
  end if;
end
$kb_level$;

do $kb_need$
begin
  if not exists (select 1 from pg_proc p join pg_namespace n on n.oid = p.pronamespace
                  where n.nspname = 'kaibot' and p.proname = 'notify_order_text' and p.prosrc like '%cost := cost / by_;%') then
    raise exception '0142 needs 0141: apply it first';
  end if;
end
$kb_need$;

set local lock_timeout = '5s';  -- as every file: behind a long reader it fails instead, nothing changed

create or replace function kaibot.notify_tick(p_now timestamptz default null) returns jsonb
language plpgsql security definer set search_path = '' as $$
declare
  t timestamptz := coalesce(p_now, now());
  r record;
  said text;
  new_title text;  -- 0142
  new_body text;   -- 0142
  handled int := 0;
  failed int := 0;
  due int := 0;
  poked boolean := false;
begin
  -- 0142 (R66-PHONE-1): a plan that quiet hours held back is said as things stand when they end, not as they stood in the night (paused,
  -- resumed or told to sell everything since). It is worked out once more, that work undone, and only the words kept
  for r in select m.id, m.key, m.title, m.body, m.source_event_id as event_id from kaibot.notify_message m
            where m.key like 'plan:%' and m.source_event_id is not null and m.expires_at > t
              and exists (select 1 from kaibot.notify_delivery x where x.message_id = m.id and x.status = 'pending' and x.attempts = 0
                                                                  and x.not_before <= t and x.not_before > m.created_at) loop
    new_title := null;
    begin
      update kaibot.notify_message set key = 'before:' || key where id = r.id;
      perform kaibot.notify_handle(r.event_id, t);
      select m.title, m.body into new_title, new_body from kaibot.notify_message m where m.key = r.key;
      raise exception 'only the words';
    exception when others then
      if sqlerrm <> 'only the words' then raise warning 'kaibot.notify_tick: the plan message % keeps its words: %', r.id, sqlerrm; end if;
    end;
    if (new_title, new_body) is distinct from (r.title, r.body) and new_title is not null then
      update kaibot.notify_message set title = new_title, body = new_body where id = r.id;
    end if;
  end loop;
  for r in select b.id, b.event_id from kaibot.notify_outbox b where b.done_at is null order by b.id limit 500
           for update skip locked loop
    begin
      said := kaibot.notify_handle(r.event_id, t);
      update kaibot.notify_outbox set done_at = t, error = null where id = r.id;
      handled := handled + 1;
    exception when others then
      get stacked diagnostics said = message_text;
      update kaibot.notify_outbox set done_at = t, error = left(said, 500) where id = r.id;
      raise warning 'kaibot.notify_tick: outbox row % (event %) failed: %', r.id, r.event_id, said;
      failed := failed + 1;
    end;
  end loop;
  begin
    due := kaibot.notify_due(t);
  exception when others then
    get stacked diagnostics said = message_text;
    raise warning 'kaibot.notify_tick: notify_due failed: %', said;
  end;
  begin
    due := due + kaibot.notify_trades_due(t);
  exception when others then
    get stacked diagnostics said = message_text;
    raise warning 'kaibot.notify_tick: notify_trades_due failed: %', said;
  end;
  -- housekeeping: two weeks of outbox, ninety days of notifications
  delete from kaibot.notify_outbox where done_at < t - interval '14 days';
  delete from kaibot.notify_message where created_at < t - interval '90 days';
  if exists (select 1 from kaibot.notify_delivery dl where dl.status = 'pending' and dl.not_before <= t) then
    poked := kaibot.notify_poke(t) is not null;
  end if;
  return jsonb_build_object('outbox', handled, 'failed', failed, 'due', due, 'poked', poked);
end $$;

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
                  max(x.run_id) as run_id, max(x.final_at) as last_final,
                  -- 0142 (R67-WEB-1): sales of "Sell everything" or of a new run that is not done; the engine names only those that were filled
                  -- (R68-WEB-1: and of a run that reached its own end line, while its book is not empty)
                  bool_or(x.purpose = 'flatten') and (exists (select 1 from kaibot.command c where c.applied_at is null and c.kind in ('flatten_and_stop', 'new_run'))
                    or exists (select 1 from kaibot.event b where b.run_id = max(x.run_id) and b.type = 'multi_day_book_ended')
                       and coalesce((select kaibot.notify_num(p.payload->'sleeves') from kaibot.event p where p.run_id = max(x.run_id) and p.type = 'positions_rewritten' order by p.id desc limit 1), 0) > 0) as selling
             from kaibot.notify_order x
            where x.session >= today - 3 and x.purpose is distinct from 'stop'
            group by x.strategy, x.session loop
    c_at := coalesce(kaibot.notify_close_at(s.session), (s.session + time '16:00') at time zone 'America/New_York');
    continue when not (s.all_final and not s.selling or t >= c_at + interval '25 minutes');
    -- 0124: said already before the update, for these same orders
    continue when exists (select 1 from kaibot.notify_message prev
                           where prev.key = 'summary:' || split_part(s.strategy, '#', 1) || ':' || s.session and s.strategy like '%#%'
                             and prev.created_at >= coalesce(s.last_final, '-infinity'::timestamptz));
    -- 0126: with what the plan left out
    if kaibot.notify_emit('summary:' || s.strategy || ':' || s.session, 'summary',
         'Orders done: ' || concat_ws(', ',
            case when s.sold > 0 then s.sold || ' sold' end, case when s.bought > 0 then s.bought || ' bought' end,
            case when s.selling then 'not everything is sold yet' when s.part + s.nofill = 0 then 'all filled' when s.nofill = s.total then 'none filled' end,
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
    -- 0142 (R71-PHONE-1): the empty plan of a day whose decision was made up late ("no decision") is no plan of this decision
    when p is null or p->>'note' = 'no decision' then coalesce(e.waits, (  -- 0139 (R54-WEB-2): nothing is sold and every place is taken, also by the version in force at the open of the orders' day
      select '[{"why": "rule", "symbols": [], "text": "All places for stocks are taken"}]'::jsonb from kaibot.event v
       where v.id = p_event and e.n = 0 and exists (select 1 from cand)
         and kaibot.notify_places(v.run_id, greatest(v.ts, (kaibot.notify_day_in(v.payload->>'fill_session') + time '09:30') at time zone 'America/New_York')) <= kaibot.notify_places(v.run_id, v.ts)))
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

commit;
