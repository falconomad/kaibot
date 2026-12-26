-- 0128 (frontend, 26 Dec 2026; audit loop, R17-APP-2, R17-APP-4 and R17-QA-3): said once, and never empty.
--
-- Status (applied or pending): docs/ops/migrations_pending.md.
-- After 0127 (refused without it). Before or after the website, the apps and the engine: it needs nothing that the engine does not write today.
--
-- What changes. The notifier, and four names in `kb_health`'s list; every signature and right stays. No table, index or row changes.
-- 1) A run whose rule is retired (decisions 15 and 17: only the line in the Mac's `.env` brings it back) gets one notification
--    (category safety) at its first `multi_day_no_decision` with `reenable`. The engine writes that event each morning; the
--    trigger on `kaibot.event` now queues it. No other cause of "no decision" is queued.
-- 2) `ledger_mismatch` (the comparison at the close, which names shares and cash and no cause) says nothing when
--    `reconcile_blocked` said the same difference and it goes on: a split the paper account has not applied, or the same shares
--    and cash at most 35 minutes earlier. What the owner accepted is not said again while it goes on
--    (the engine lets an accept end once the difference has healed: a new one of the same amount is said). Anything else at the close is said, with
--    the stocks, the shares and the cash (it had an empty body), and only that.
--    `public.kb_health` lists `reconcile_expired` too (the engine from 28 Dec 2026 on: an accept has ended): 0112's body with four more
--    names, see 5.
-- 3) No safety notification has an empty body: an event that carries no words of its own points to Safety.
-- 4) A value of an event that cannot be read (a text where a number belongs, a list, a day that does not exist) no longer costs its
--    notification: `notify_tick` marks an event as done when its handling fails, so nothing was said. What cannot be read is never
--    taken as explained or accepted.
-- 5) (R17-QA-3) Two critical events of the engine reached neither the pages nor the phone: `stop_not_judged` (the stop loss or take
--    profit of a stock could not be judged two evenings in a row) and `run_ended_unchecked` (a run ended before a merger or a spin-off
--    could be checked). Each is one notification (category safety) that names the stocks and what the owner can do, and `kb_health` lists
--    both. It lists `dividend_unpaid` too (information: no notification).
--
-- On a database with rows of today: nothing old is said, and what was said under 0127's keys counts as said. Only events written after applying are queued; a run that is on a
-- retired rule already is told at its next morning.
-- Any time; it takes a short lock on `kaibot.event` for the trigger (an engine's insert waits for it, or it gives up after
-- 5 seconds with nothing changed). Changes no order, size, price or stop. Creates no trial.
--
-- Check after applying (read-only):
--   select count(*) from pg_proc where prosrc like '%0128%' and proname in ('notify_handle', 'notify_safety_text');  -- 2
--   select has_function_privilege('authenticated', 'kaibot.notify_close_left(bigint)', 'execute');  -- false
--   select prosrc like '%''run_ended_unchecked'', ''stop_not_judged'', ''dividend_unpaid''%''reconcile_expired''%' from pg_proc where oid = 'public.kb_health()'::regprocedure;  -- true
--   select pg_get_triggerdef(oid) like '%stop_not_judged%multi_day_no_decision%' from pg_trigger where tgname = 'event_notify_outbox';  -- true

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

-- 0128: a number of an event, or null when it is none
create or replace function kaibot.notify_num(v jsonb) returns numeric
language sql immutable set search_path = '' as $$
  select case when jsonb_typeof(v) = 'number' then (v #>> '{}')::numeric end
$$;
-- 0128: the day a text of an event names (2026-12-30, 20261230 or a time); null when it is none
create or replace function kaibot.notify_day_in(s text) returns date
language sql immutable set search_path = '' as $$
  select case when s ~ '^\d{4}-?\d{2}-?\d{2}(T|\s|$)' then kaibot.notify_date(left(s, case when s like '____-%' then 10 else 8 end)) end
$$;
-- 0128: the time an event names, else the time it was written
create or replace function kaibot.notify_time_in(s text, p_else timestamptz) returns timestamptz
language plpgsql stable set search_path = '' as $$
begin
  return case when kaibot.notify_day_in(s) is null then p_else else s::timestamptz end;
exception when others then
  return p_else;
end $$;
-- 0128: the session of an order's event: the one it names, else notify_session_of (an id whose day does not exist names none)
create or replace function kaibot.notify_session_in(p_session text, p_coid text, p_at timestamptz) returns date
language sql stable set search_path = '' as $$
  select coalesce(kaibot.notify_day_in(p_session), kaibot.notify_session_of(
    case when kaibot.notify_day_in(substring(p_coid from '-(\d{8})-(?:buy|sell)-\d+$')) is not null then p_coid end, p_at))
$$;
revoke all on function kaibot.notify_num(jsonb) from public, anon, authenticated, service_role;
revoke all on function kaibot.notify_day_in(text) from public, anon, authenticated, service_role;
revoke all on function kaibot.notify_time_in(text, timestamptz) from public, anon, authenticated, service_role;
revoke all on function kaibot.notify_session_in(text, text, timestamptz) from public, anon, authenticated, service_role;

-- 0127's body: an entry of `diffs` that is no object counts as it is (taking a key from it failed)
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
                 when jsonb_typeof(x) = 'object' then (x - 'action' - 'error' - 'tolerance')::text
                 else x::text end as k
                from jsonb_array_elements(case when jsonb_typeof(p->'diffs') = 'array' then p->'diffs' else '[]'::jsonb end) x
               where x->>'kind' is distinct from 'unavailable') y), '')) end
$$;

-- 0126's body: the shares and the cash of the close; never an empty body
create or replace function kaibot.notify_safety_text(p_type text, p jsonb, out title text, out body text)
language plpgsql immutable set search_path = '' as $$
declare
  step text := p->>'step';
  -- 0128 (R17-QA-3): the stocks of a stop that could not be judged, or what a run that ended still has in its books (shares and stock)
  names text := case
    when p_type = 'stop_not_judged' and jsonb_typeof(p->'stocks') = 'object' then
      (select kaibot.notify_names(array_agg(k order by k), 5) from jsonb_object_keys(p->'stocks') k where k ~ '\w')
    when p_type = 'run_ended_unchecked' and jsonb_typeof(p->'ledger_shares') = 'object' then
      (select kaibot.notify_names(array_agg(concat_ws(' ', trim_scale(kaibot.notify_num(k.value))::text, k.key) order by k.key), 5)
         from jsonb_each(p->'ledger_shares') k where k.key ~ '\w') end;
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
    when 'stop_not_judged' then coalesce(names || ': ', '') || 'the stop loss or take profit could not be checked'  -- 0128 (R17-QA-3)
    when 'run_ended_unchecked' then 'The run ended before a merger or spin-off could be checked'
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
    -- 0128 (R17-QA-3): which stocks, what was not done, what the owner can do (Safety has the rest: apps/web/src/lib/alarmfacts.ts)
    when 'stop_not_judged' then 'The prices could not be used two evenings in a row. Look at ' || coalesce(names, 'the stocks of this run')
      || ' yourself. kaibo sold nothing on a guess and tries again every evening.'
    when 'run_ended_unchecked' then concat_ws(' ', 'Nothing was booked on a guess.', 'Still in its books: ' || names || '.',
      'Compare the shares and the cash in the Alpaca paper account with this run, and sell there what is left of it.')
    when 'multi_day_sale_refused' then
      coalesce((select string_agg(s->>1, ', ') from jsonb_array_elements(case when jsonb_typeof(p->'sales') = 'array'
                then p->'sales' else '[]'::jsonb end) s), '') || '. ' || coalesce(p->>'action', '')
    when 'multi_day_error' then case step
      when 'sale_unsent' then coalesce((select string_agg(s->>1, ', ') from jsonb_array_elements(
                case when jsonb_typeof(p->'sales') = 'array' then p->'sales' else '[]'::jsonb end) s) || '. ', '')
                || 'They are sent at the next session''s window.'
      else coalesce(p->>'error', '') || coalesce('. ' || (p->>'action'), '') end
    else coalesce(p->>'action', p->>'reason', p->>'error', p->>'why', '') end;
  if p_type = 'ledger_mismatch' and btrim(body) = '' then  -- 0128 (R17-APP-4): the comparison at the close: which stocks, and how much cash
    select concat_ws('; ', string_agg(y.s || ': ' || y.l || ' in the books, ' || y.b || ' at the broker', '; ' order by y.s) filter (where y.o <= 3),
                     case when count(*) > 3 then (count(*) - 3) || ' more' end,
                     case when abs(kaibot.notify_num(p->'cash_diff')) > coalesce(kaibot.notify_num(p->'tolerance'), 0)
                       then 'cash differs by $' || to_char(abs(kaibot.notify_num(p->'cash_diff')), 'FM999,999,990.00') end)
      into body
      from (select k.key as s, coalesce(trim_scale(kaibot.notify_num(k.value->'ledger'))::text, '?') as l, coalesce(trim_scale(kaibot.notify_num(k.value->'broker'))::text, '?') as b, row_number() over (order by k.key) as o
              from jsonb_each(case when jsonb_typeof(p->'positions') = 'object' then p->'positions' else '{}'::jsonb end) k) y;
    body := 'At the close: ' || nullif(body, '') || '. kaibo compares again at the next start of a session.';
  end if;
  body := regexp_replace(body, '<[^>]*>', ' ', 'g');  -- a broker's HTML error page says nothing on a lock screen
  if body is null or body !~ '[[:alnum:]]' or btrim(body, ' .') in ('true', 'false') then  -- 0128: never an empty notification
    body := 'Safety has what is known of it.';
  end if;
end $$;

-- 0128 (R17-APP-4): what the owner accepted of one difference (`command_accept_reconcile`, the newest) and what still counts at the
-- comparison of a close: broker minus books; null when there is none, when it ended or when it cannot be read. The engine lets an accept
-- expire at the next session start once the difference has healed; from 28 Dec 2026 on it writes an event of that
-- (`reconcile_expired`), before it wrote none. So an accept counts only when it was made after the close of the session before, or when every close since then found the same difference (a close that
-- found none writes no `ledger_mismatch`). It ended too when the engine says so (`reconcile_expired`), or names the difference as open
-- again (`reconcile_blocked`). The pages have the same rule: apps/web/src/lib/accountread.ts acceptedAt
create or replace function kaibot.notify_took(p_event bigint, p_kind text, p_symbol text) returns numeric
language plpgsql stable security definer set search_path = '' as $$
declare
  ny constant text := 'America/New_York';
  e kaibot.event;
  a record;
  day date;     -- the session that is asked
  later date;   -- the one after it
  held boolean;
begin
  select * into e from kaibot.event ev where ev.id = p_event;
  select c.id, c.ts, kaibot.notify_num(d->'offset') as gap into a
    from kaibot.event c cross join lateral jsonb_array_elements(case when jsonb_typeof(c.payload->'shown') = 'array' then c.payload->'shown' else '[]'::jsonb end) d
   where c.run_id is not distinct from e.run_id and c.type = 'command_accept_reconcile' and c.id < e.id
     and d->>'kind' = p_kind and coalesce(d->>'symbol', '') = p_symbol
   order by c.id desc limit 1;
  if a.gap is null or exists (
       select 1 from kaibot.event x
         cross join lateral (select case when x.type = 'reconcile_blocked' then x.payload->'diffs' when jsonb_typeof(x.payload->'offsets') = 'array' then x.payload->'offsets'
                                         when jsonb_typeof(x.payload->'diffs') = 'array' then x.payload->'diffs' else x.payload->'shown' end as v) y
        where x.run_id is not distinct from e.run_id and x.type in ('reconcile_expired', 'reconcile_blocked') and x.id > a.id and x.id < e.id
          -- an entry that does not say what it is about may be about this one
          and case when jsonb_typeof(y.v) = 'array' then exists (
                       select 1 from jsonb_array_elements(y.v) d
                        where jsonb_typeof(d->'kind') is distinct from 'string'
                           or (d->>'kind' = p_kind and (coalesce(d->>'symbol', '') = p_symbol or jsonb_typeof(d->'symbol') not in ('string', 'null'))))
                   else x.type = 'reconcile_expired' or coalesce(jsonb_typeof(y.v), 'null') <> 'null' end) then
    return null;
  end if;
  -- an event stands in the last session that had opened: before 09:30 it is still the one before
  day := (e.ts at time zone ny - interval '9 hours 30 minutes')::date;
  while kaibot.notify_close_at(day) is null loop day := day - 1; end loop;
  loop
    later := day;
    day := day - 1;
    while kaibot.notify_close_at(day) is null loop day := day - 1; end loop;
    exit when kaibot.notify_close_at(day) <= a.ts;
    select bool_and(coalesce(abs(m.gap - a.gap) <= case when p_kind = 'cash' then m.tol else 0.000001 end
                             and (p_kind <> 'cash' or abs(m.gap) > m.tol), false)) into held
      from (select coalesce(kaibot.notify_num(b.payload->'tolerance'), 1) as tol,
                   case when p_kind = 'cash' then kaibot.notify_num(b.payload->'cash_diff')
                        else kaibot.notify_num(b.payload->'positions'->p_symbol->'broker') - kaibot.notify_num(b.payload->'positions'->p_symbol->'ledger') end as gap
              from kaibot.event b
             where b.run_id is not distinct from e.run_id and b.type = 'ledger_mismatch' and b.payload->>'during' is null and b.id < e.id
               and b.ts >= (day + time '09:30') at time zone ny and b.ts < (later + time '09:30') at time zone ny) m;
    if held is distinct from true then
      return null;
    end if;
  end loop;
  return a.gap;
end $$;
revoke all on function kaibot.notify_took(bigint, text, text) from public, anon, authenticated, service_role;

-- 0128 (R17-APP-4): what a `ledger_mismatch` of the close holds that nobody has explained. Explained: what the owner accepted
-- and what still counts (notify_took), and what the run's newest `reconcile_blocked` found: a split that the
-- paper account has not applied (the engine writes it once; its test is engine/reconcile.py split_not_applied), or the same shares and
-- cash at most 35 minutes before (it writes those every 15 minutes while they last, 0127). `left_`: the event with the rest only;
-- null when nothing is left. `by_`: that `reconcile_blocked`, when it explains some of it
create or replace function kaibot.notify_close_left(p_event bigint, out left_ jsonb, out by_ bigint)
language plpgsql stable security definer set search_path = '' as $$
declare
  e kaibot.event;
  prev kaibot.event;
  k record;
  took numeric;
  x jsonb;
  gap numeric;
  b numeric;       -- the broker's side, and the books'; null when it cannot be read
  l numeric;
  tol numeric;
  pos jsonb := '{}';
  known int := 0;
  recent boolean;
  cash boolean := true;   -- the cash of the event is not explained (or within the tolerance)
  more boolean := false;  -- a cash difference is left, or a part of the event that cannot be read
begin
  select * into e from kaibot.event ev where ev.id = p_event;
  select * into prev from kaibot.event b
   where b.run_id is not distinct from e.run_id and b.type = 'reconcile_blocked' and b.id < e.id and b.ts <= e.ts
     and b.payload->>'when' is distinct from 'accept_refused' and not kaibot.notify_unread(b.payload)
   order by b.ts desc, b.id desc limit 1;
  recent := coalesce(prev.ts > e.ts - interval '35 minutes', false);
  tol := kaibot.notify_num(e.payload->'tolerance');
  -- what cannot be read is not explained (the engine writes null for a cash it does not know)
  more := coalesce(jsonb_typeof(e.payload->'cash_diff'), 'null') not in ('number', 'null') or coalesce(jsonb_typeof(e.payload->'positions'), 'null') not in ('object', 'null');
  for k in select j.key, j.value from jsonb_each(case when jsonb_typeof(e.payload->'positions') = 'object' then e.payload->'positions' else '{}'::jsonb end) j
           union all select '', jsonb_build_object('ledger', 0, 'broker', e.payload->'cash_diff')
            where abs(kaibot.notify_num(e.payload->'cash_diff')) > coalesce(tol, 0) loop
    b := kaibot.notify_num(k.value->'broker');
    l := kaibot.notify_num(k.value->'ledger');
    gap := b - l;
    took := kaibot.notify_took(e.id, case when k.key = '' then 'cash' else 'quantity' end, k.key);
    select d into x
      from jsonb_array_elements(case when jsonb_typeof(prev.payload->'diffs') = 'array' then prev.payload->'diffs' else '[]'::jsonb end) d
     where case d->>'kind'
             when 'split_not_applied_at_venue' then d->>'symbol' = k.key and b > 0
               and (abs(b * kaibot.notify_num(d->'ratio') - l) <= 0.000001 or floor(b * kaibot.notify_num(d->'ratio') + 0.000000001) = l)
             when 'quantity' then recent and d->>'symbol' = k.key and abs(kaibot.notify_num(d->'broker') - kaibot.notify_num(d->'ledger') - gap) <= 0.000001
             when 'cash' then recent and k.key = '' and abs(kaibot.notify_num(d->'broker_change') - kaibot.notify_num(d->'ledger_change') - gap) <= 1
             else false end
     limit 1;
    if coalesce(abs(gap - took) <= case when k.key = '' then coalesce(tol, 1) else 0.000001 end, false) then  -- accepted
      known := known + 1;
      cash := cash and k.key <> '';
    elsif x is not null then
      known := known + 1;
      by_ := prev.id;
      cash := cash and k.key <> '';
    elsif k.key <> '' then
      pos := pos || jsonb_build_object(k.key, k.value);
    else
      more := true;
    end if;
  end loop;
  left_ := case when known = 0 then e.payload when pos = '{}' and not more then null
                else case when cash or jsonb_typeof(e.payload->'cash_diff') <> 'number' then e.payload else e.payload - 'cash_diff' end || jsonb_build_object('positions', pos) end;
end $$;
revoke all on function kaibot.notify_close_left(bigint) from public, anon, authenticated, service_role;

-- 0127's body: a retired rule, once a run; the close says only what is new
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

-- 0112's body: four more events (R17-QA-3), among them an accepted difference that ended (lib/accountread.ts acceptedAt)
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
          'mac_alarms_off', 'daily_job_failed', 'run_ended_unchecked', 'stop_not_judged', 'dividend_unpaid',
          'reconcile_expired')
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

-- 0112's list, the two critical events that no list had (R17-QA-3), and a retired rule
create or replace trigger event_notify_outbox after insert on kaibot.event for each row
  when (new.type in ('multi_day_decision', 'multi_day_orders', 'multi_day_fill', 'multi_day_unfilled', 'halt',
                     'multi_day_error', 'multi_day_sale_refused', 'watchdog_flatten', 'ledger_mismatch',
                     'reconcile_blocked', 'account_not_clean', 'account_restricted', 'engine_degraded_start',
                     'multi_day_book_ended', 'daily_bars_off_session', 'stop_not_judged', 'run_ended_unchecked',
                     -- 0112: a held store, a lost decision, a failed fetch, and the Mac's own two
                     'multi_day_data_late', 'daily_fetch_failed', 'multi_day_decision_lost', 'mac_alarms_off',
                     'daily_job_failed')
        -- 0128: a retired rule (the other causes of "no decision" are on the pages only)
        or (new.type = 'multi_day_no_decision' and new.payload ? 'reenable'))
  execute function kaibot.notify_enqueue();

commit;
