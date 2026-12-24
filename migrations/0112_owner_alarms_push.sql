-- 0112: what stops a decision, and what fails on the Mac at night, reaches the owner's phone (audit 8, O9-1, #2090).
--
-- Status (applied or pending): docs/ops/migrations_pending.md.
-- After 0074, 0088 and 0101; numbered after 0110 and 0111. **Apply it after those two, never before:** their own level
-- guards refuse a database that already has 0112. Any time, also while the engine runs. Product applies it.
--
-- Why. The push trigger knew the halts and the critical events only. A store of daily prices held for a person, a
-- decision that was never taken, a failed fetch, a failed nightly job and the Mac's alarms being off showed on the
-- dashboard and nowhere else: through a holiday nobody would have known.
--
-- What it changes.
-- 1) The trigger event_notify_outbox on kaibot.event also takes multi_day_data_late, daily_fetch_failed,
--    multi_day_decision_lost, mac_alarms_off and daily_job_failed. It still only appends one row and never fails the
--    engine's insert (kaibot.notify_enqueue is not touched).
-- 2) kaibot.notify_handle is 0074's with one branch: these five go to the new kaibot.notify_owner_alarm, which writes
--    one notification per cause and day of the owner (held, prices, lost, backup, job, alarms), whatever number of
--    events tells the same thing. Category Safety. What is found at night (a failed fetch, the Mac's nightly job
--    with a hold it met, its alarms) waits for the end of the device's quiet hours: there is time until the send
--    window. The engine's own word at the deadline (03:30 New York) and a lost decision do not wait.
-- 3) kaibot.notify_safety_text is 0074's; only the words of `watchdog_flatten` change. It is written at every close with
--    kaibo silent, also when nothing was sold (today's rule: always), and the phone said "The watchdog sold the holdings".
-- 4) public.kb_health is 0088's with the two events of the Mac at the end of its list.
-- No table, no row, no delete. Changes no trading behaviour.
--
-- Check after applying (read-only):
--   select pg_get_triggerdef(oid) like '%multi_day_decision_lost%' from pg_trigger where tgname = 'event_notify_outbox';     -- true
--   select prosrc like '%notify_owner_alarm%' from pg_proc where oid = 'kaibot.notify_handle(bigint, timestamptz)'::regprocedure;  -- true
--   select prosrc like '%daily_job_failed%' from pg_proc where oid = 'public.kb_health()'::regprocedure;                      -- true
--   select has_function_privilege('authenticated', 'kaibot.notify_owner_alarm(bigint, text, jsonb, timestamptz, text)', 'execute');  -- false

begin;

-- #1519 (audit 6 B6-3): refuses to run over a database that already has a later migration, so re-running this
-- file can never put back older function bodies (docs/ops/migrations_pending.md, "Never").
do $kb_level$
declare lvl integer;
begin
  if to_regprocedure('public.kb_schema_level()') is not null then
    execute 'select public.kb_schema_level()' into lvl;
    if lvl > 112 then
      raise exception '0112 is older than this database (schema level %): an applied migration is never run again (#1519)', lvl;
    end if;
  end if;
end
$kb_level$;

set local lock_timeout = '5s';  -- #2040: the trigger locks kaibot.event for a moment; the engine writes to it.
-- Behind a long reader every later write would queue: after 5 s the file fails, nothing changed; run it again

do $kb_need$
begin
  if to_regprocedure('kaibot.notify_handle(bigint, timestamptz)') is null
     or to_regprocedure('kaibot.notify_emit(text, text, text, text, text, text, bigint, timestamptz, timestamptz, bigint)') is null then
    raise exception '0112 needs 0074 (kaibot.notify_handle, kaibot.notify_emit): nothing changed';
  end if;
end
$kb_need$;

-- ---------- 1) one notification per cause and day ----------
create or replace function kaibot.notify_owner_alarm(p_event bigint, p_type text, p jsonb, p_now timestamptz, p_tz text)
returns text
language plpgsql security definer set search_path = '' as $$
declare
  day date := (p_now at time zone p_tz)::date;  -- the owner's day
  failed text[] := '{}';
  why text[] := '{}';
  causes text[] := '{}';
  off text[] := '{}';  -- which of the Mac's alarms are off, in plain words (engine/mac_report.py, CHECKS)
  c text;
  title text;
  body text;
  mid bigint;
  fill date := kaibot.notify_date(p->>'fill_session');  -- the day a lost decision was for
begin
  if p_type = 'daily_job_failed' then
    failed := array(select jsonb_array_elements_text(case when jsonb_typeof(p->'failed') = 'array' then p->'failed' else '[]'::jsonb end));
    why := array(select jsonb_array_elements_text(case when jsonb_typeof(p->'why') = 'array' then p->'why' else '[]'::jsonb end));
    if 'fetch_daily' = any (failed) then
      causes := causes || case when 'prices_held' = any (why) then 'held' else 'prices' end;
    end if;
    if 'backup' = any (failed) then causes := causes || 'backup'::text; end if;
    if exists (select 1 from unnest(failed) f where f not in ('fetch_daily', 'backup')) or failed = '{}' then
      causes := causes || 'job'::text;
    end if;
  else
    causes := array[case
      when p_type = 'mac_alarms_off' then 'alarms'
      when p_type = 'multi_day_decision_lost' then 'lost'
      when coalesce(p->'held', 'null'::jsonb) not in ('null'::jsonb, 'false'::jsonb) then 'held'
      else 'prices' end];
  end if;

  if p_type = 'mac_alarms_off' and jsonb_typeof(p->'checks') = 'array' then
    off := array(select w.word from (values (1, 'engine', 'kaibo itself'), (2, 'daily', 'the nightly job'),
                                            (3, 'release', 'updates of kaibo')) w(o, name, word)
                 where p->'checks' ? w.name order by w.o);
  end if;

  foreach c in array causes loop
    title := case c
      when 'held' then 'Daily prices are on hold: a person has to look'
      when 'lost' then 'A decision was never taken'
      when 'backup' then 'Last night''s backup failed'
      when 'job' then 'A nightly job on the Mac failed'
      when 'alarms' then case when cardinality(off) in (1, 2) then 'Some of the Mac''s alarms are off'
                              else 'The Mac''s alarms are off' end
      else case when p_type = 'multi_day_data_late' then 'No daily prices yet: kaibo cannot decide'
                else 'Fetching the daily prices failed' end end;
    body := case c
      when 'held' then 'The vendor changed many past prices at once. kaibo makes no new decision until somebody has checked them. Safety says how.'
      -- the engine has two reasons (live_daily._lookback); any other is not guessed at. Its day is usually over
      when 'lost' then concat_ws(' ',
        case when fill is null then null
             when p_now >= coalesce(kaibot.notify_close_at(fill), (fill + 1)::timestamp at time zone 'America/New_York')
               then 'Its orders for ' || kaibot.notify_day(fill) || ' were never sent.'
             else 'It sends no orders on ' || kaibot.notify_day(fill) || '.' end,
        -- only what is known: the first text means "too many sessions back" (no price was looked at), the second that a
        -- newer decision day exists (it may not be decided yet)
        case when p->>'why' ~ '^no daily prices within \d+ sessions$'
               then 'It was not taken within ' || substring(p->>'why' from '\d+') || ' sessions.'
             when p->>'why' = 'a newer decision day replaced it' then 'A newer decision day has taken its place.'
             else 'Safety has the entry in its log.' end)
      when 'backup' then case when 'offbox_permission' = any (why)
                              then 'The copy to iCloud was not written: macOS does not allow it. Safety says how to fix it.'
                              else 'Safety says what is missing and what to do.' end
      when 'job' then 'Safety says which one.'
      when 'alarms' then case cardinality(off)
        when 3 then 'If something fails there, no alarm of its own goes out. Safety says how to switch them on.'
        when 0 then 'Safety says which ones and how to switch them on.'  -- a payload nobody can read: nothing is guessed
        else 'No alarm goes out when these fail: ' || array_to_string(off, ', ') || '. Safety says how to switch them on.' end
      else 'kaibo tries again by itself. Without them it makes no new decision.' end;
    mid := kaibot.notify_emit('alarm:' || c || ':' || day, 'safety', title, body, '/safety', 'alarm-' || c || '-' || day,
                              p_event, p_now + interval '1 day', p_now);
    -- nobody has to get up for these: they wait for the end of the device's quiet hours (notify_emit's own rule for
    -- every category but safety)
    if mid is not null and p_type in ('daily_fetch_failed', 'mac_alarms_off', 'daily_job_failed') then
      update kaibot.notify_delivery dl set not_before = q.till
        from kaibot.notify_device d
        cross join lateral (select (p_now at time zone d.tz)::time as lt, (p_now at time zone d.tz)::date as ld) l
        cross join lateral (select case when l.ld + d.quiet_until > p_now at time zone d.tz then l.ld + d.quiet_until
                                        else l.ld + 1 + d.quiet_until end at time zone d.tz as till) q
       where dl.message_id = mid and dl.device_id = d.id and dl.status = 'pending'
         and d.quiet_from is not null and d.quiet_until is not null and d.quiet_from <> d.quiet_until
         and case when d.quiet_from < d.quiet_until then l.lt >= d.quiet_from and l.lt < d.quiet_until
                  else l.lt >= d.quiet_from or l.lt < d.quiet_until end;
    end if;
  end loop;
  return 'alarm: ' || array_to_string(causes, ', ');
end $$;
revoke all on function kaibot.notify_owner_alarm(bigint, text, jsonb, timestamptz, text) from public, anon, authenticated, service_role;

-- a date written by the engine, or null: a value nobody can read never costs the notification
create or replace function kaibot.notify_date(s text) returns date
language plpgsql immutable set search_path = '' as $$
begin
  return s::date;
exception when others then
  return null;
end $$;
revoke all on function kaibot.notify_date(text) from public, anon, authenticated, service_role;

-- ---------- 2) 0074's handler with one branch ----------
create or replace function kaibot.notify_handle(p_event bigint, p_now timestamptz default null) returns text
language plpgsql security definer set search_path = '' as $$
declare
  t timestamptz := coalesce(p_now, now());
  tz text := coalesce((select c.tz from kaibot.notify_config c), 'Europe/Berlin');
  e record;
  p jsonb;
  rule text;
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
begin
  select ev.id, ev.ts, ev.type, ev.payload, ev.run_id into e from kaibot.event ev where ev.id = p_event;
  if not found then
    return 'gone';
  end if;
  p := e.payload;
  rule := coalesce(p->>'strategy', '');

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
    -- only as many candidates as there are free places (held less sold, against max_names)
    buys := buys[1:greatest(0, (select c.max_names from kaibot.notify_config c)
                 - ((select count(*) from jsonb_object_keys(case when jsonb_typeof(p->'held') = 'object' then p->'held' else '{}'::jsonb end))::int
                    - cardinality(sells)))];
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
      title := 'No orders on ' || kaibot.notify_day(d);
      body := 'kaibo keeps all ' || (select n.held from kaibot.notify_send n where n.strategy = rule and n.session = d)
              || ' stocks this time.';
    else
      title := 'Plan for ' || coalesce(kaibot.notify_when(s_at, tz), kaibot.notify_day(d));
      body := concat_ws(', ',
                case when cardinality(sells) > 0 then 'sell ' || cardinality(sells) || ' (' || kaibot.notify_names(sells) || ')' end,
                case when cardinality(buys) > 0 then 'buy up to ' || cardinality(buys) || ' (' || kaibot.notify_names(buys) || ')' end);
      body := upper(left(body, 1)) || substr(body, 2) || '.';
    end if;
    perform kaibot.notify_emit('plan:' || rule || ':' || d, 'plan', title, body, '/activity', 'plan-' || d, e.id,
                               coalesce(c_at, t) + interval '1 day', t);
    return 'plan';

  elsif e.type = 'multi_day_orders' then
    d := (p->>'session')::date;
    select n.sells into sells from kaibot.notify_send n where n.strategy = rule and n.session = d;
    for x in select * from jsonb_array_elements(case when jsonb_typeof(p->'sent') = 'array' then p->'sent' else '[]'::jsonb end) loop
      continue when x->>'symbol' is null or x->>'side' not in ('buy', 'sell');
      insert into kaibot.notify_order as o (strategy, session, symbol, side, purpose, ordered, coids, state, reason)
        values (rule, d, x->>'symbol', x->>'side', x->>'side', (x->>'qty')::numeric,
                array_remove(array[x->>'coid'], null), x->>'state', x->>'reason')
        on conflict (strategy, session, symbol, side) do update set
          ordered = greatest(o.ordered, excluded.ordered),
          coids = case when excluded.coids[1] is null or excluded.coids[1] = any (o.coids) then o.coids
                       else o.coids || excluded.coids end,
          state = excluded.state, reason = coalesce(excluded.reason, o.reason), held_back = null;
    end loop;
    -- held back before sending ([[symbol, why]]): withheld buys and skipped targets; a sale is never withheld
    for x in select * from jsonb_array_elements(
               (case when jsonb_typeof(p->'withheld') = 'array' then p->'withheld' else '[]'::jsonb end)
               || (case when jsonb_typeof(p->'skipped') = 'array' then p->'skipped' else '[]'::jsonb end)) loop
      continue when jsonb_typeof(x) <> 'array' or x->>0 is null;
      sym := x->>0;
      sd := case when sym = any (coalesce(sells, '{}')) then 'sell' else 'buy' end;
      insert into kaibot.notify_order as o (strategy, session, symbol, side, purpose, held_back)
        values (rule, d, sym, sd, sd, coalesce(nullif(x->>1, ''), 'held back'))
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
    insert into kaibot.notify_order as o (strategy, session, symbol, side, purpose, ordered, coids, state, unfilled_seen)
      values (rule, d, p->>'symbol', p->>'side', coalesce(p->>'purpose', p->>'side'), (p->>'qty')::numeric,
              array_remove(array[p->>'coid'], null), coalesce(p->>'status', 'expired'), true)
      on conflict (strategy, session, symbol, side) do update set
        ordered = greatest(o.ordered, excluded.ordered), state = excluded.state, unfilled_seen = true;
    return 'unfilled';

  elsif e.type in ('multi_day_data_late', 'daily_fetch_failed', 'multi_day_decision_lost', 'mac_alarms_off',
                   'daily_job_failed') then  -- 0112: once per cause and day
    return kaibot.notify_owner_alarm(e.id, e.type, p, t, tz);

  else  -- the critical events: one safety notification each
    select s.title, s.body into title, body from kaibot.notify_safety_text(e.type, p) s;
    perform kaibot.notify_emit('safety:' || e.id, 'safety', title, body, '/safety', 'safety-' || e.id, e.id,
                               t + interval '1 day', t);
    return 'safety';
  end if;
end $$;

-- ---------- 3) 0074's words, `watchdog_flatten` made true ----------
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
    when 'reconcile_blocked' then 'Books differ from the broker: new buys stopped'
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

-- ---------- 4) the trigger ----------
create or replace trigger event_notify_outbox after insert on kaibot.event for each row
  when (new.type in ('multi_day_decision', 'multi_day_orders', 'multi_day_fill', 'multi_day_unfilled', 'halt',
                     'multi_day_error', 'multi_day_sale_refused', 'watchdog_flatten', 'ledger_mismatch',
                     'reconcile_blocked', 'account_not_clean', 'account_restricted', 'engine_degraded_start',
                     'multi_day_book_ended', 'daily_bars_off_session',
                     -- 0112: a held store, a lost decision, a failed fetch, and the Mac's own two
                     'multi_day_data_late', 'daily_fetch_failed', 'multi_day_decision_lost', 'mac_alarms_off',
                     'daily_job_failed'))
  execute function kaibot.notify_enqueue();

-- ---------- 5) the Health log: 0088's kb_health with the two events of the Mac ----------
create or replace function public.kb_health() returns jsonb
language plpgsql stable security definer set search_path = '' as $$
begin
  if not kaibot.is_owner() then raise exception 'not authorised' using errcode = '42501'; end if;
  return jsonb_build_object(
    'now', now(),
    'heartbeat', coalesce((select jsonb_agg(to_jsonb(h) order by h.process) from kaibot.heartbeat h), '[]'::jsonb),
    'halts', coalesce((select jsonb_agg(jsonb_build_object('run_id', h.run_id, 'kind', h.kind, 'reason', h.reason,
        'ts', h.ts, 'session', h.session) order by h.ts desc)
      from (select * from kaibot.halt order by ts desc limit 50) h), '[]'::jsonb),
    'events', coalesce((select jsonb_agg(jsonb_build_object('type', e.type, 'ts', e.ts, 'run_id', e.run_id,
        'payload', e.payload) order by e.ts desc)
      from (select * from kaibot.event where type in (
          'engine_start', 'engine_stop', 'halt', 'halt_cleared', 'account_not_clean', 'calendar_stale', 'run_paused',
          'moc_refused', 'watchdog_flatten', 'watchdog_recovered', 'engine_error', 'shadow_error', 'session_start',
          'session_end', 'shadow_session_end', 'command_pause', 'command_resume', 'command_flatten_and_stop',
          'command_set_level', 'command_new_run', 'multi_day_book_ended', 'multi_day_retired', 'multi_day_reenabled',
          'multi_day_reenable_refused', 'multi_day_no_decision', 'multi_day_waiting', 'multi_day_error',
          'multi_day_overnight_off', 'multi_day_ca_skip', 'multi_day_ca_unread', 'spin_off_adopted',
          'symbol_change_adopted', 'corporate_action_not_adopted', 'multi_day_unfilled', 'daily_note',
          'multi_day_review_shadow', 'news_feed_unhealthy', 'news_feed_ok', 'multi_day_carry',
          'corporate_actions_error', 'ledger_mismatch', 'reconcile_blocked', 'dividend_difference',
          'venue_fee_unread', 'replica_conflict', 'stop_state_fallback', 'engine_lease_takeover', 'journal_adopted',
          'order_adopted', 'session_finalized_late', 'watchdog_protect', 'multi_day_exit_recovered',
          'multi_day_shorting_on', 'multi_day_column_missing', 'multi_day_review', 'command_accept_reconcile',
          'replica_poison', 'replica_backlog', 'clock_skew', 'calendar_expiring', 'command_waiting',
          'command_rejected', 'multi_day_book_unchecked', 'multi_day_book_unconfirmed', 'multi_day_unbooked_aged',
          'unregistered_event', 'journal_snapshot_mismatch', 'journal_snapshot_unused', 'engine_degraded_start',
          'engine_lease_confirmed', 'daily_fetch_failed', 'multi_day_data_late', 'data_entry_block',
          'data_entry_unblocked', 'engine_gap', 'multi_day_close_unknown', 'multi_day_sale_refused',
          'multi_day_decision_lost', 'multi_day_no_daily_bar', 'calendar_local', 'watchdog_close_booked',
          'multi_day_not_tradable', 'multi_day_not_a_ticker', 'account_restricted', 'daily_bars_off_session',
          'buy_skipped_halted', 'sale_held_halted', 'halt_feed_unknown', 'halt_feed_ok', 'preopen_shadow_failing',
          'mac_alarms_off', 'daily_job_failed')
        order by ts desc limit 80) e), '[]'::jsonb),
    'deadman', jsonb_build_object(
      'armed', (select count(*) = 2 from vault.secrets
                where name in ('kaibot_alpaca_paper_key_id', 'kaibot_alpaca_paper_secret')),
      'jobs', coalesce((select jsonb_agg(jsonb_build_object('job', j.jobname, 'schedule', j.schedule, 'active', j.active))
        from cron.job j where j.jobname like 'kaibot_deadman%'), '[]'::jsonb),
      'runs', coalesce((select jsonb_agg(jsonb_build_object('status', d.status, 'message', left(d.return_message, 200),
          'start', d.start_time) order by d.start_time desc)
        from (select r.* from cron.job_run_details r join cron.job j on j.jobid = r.jobid
              where j.jobname like 'kaibot_deadman%' order by r.start_time desc limit 5) d), '[]'::jsonb)),
    'pending_commands', coalesce((select jsonb_agg(jsonb_build_object('kind', c.kind, 'ts', c.ts) order by c.ts)
      from kaibot.command c where c.applied_at is null), '[]'::jsonb)
  );
end $$;
revoke all on function public.kb_health() from public, anon;
grant execute on function public.kb_health() to authenticated;

commit;
