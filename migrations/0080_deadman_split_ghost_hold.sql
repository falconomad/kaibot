-- 0080: the dead-man never sells a paper reverse split's ghost shares at the flatten (#1450; the SQL twin of #1448).
-- After 0019, 0022, 0030 and 0044.
--
-- Status (applied or pending): docs/ops/migrations_pending.md.
-- Production migrations are the stakeholder's: the owner applies this one (it changes the dead-man).
--
-- Why. Soak seed 772049902: the paper venue left a 1-for-2 reverse split of a held stock unapplied (#1179/#1180: the
-- venue kept the old share count, the ledger booked the new one). The engine sold its ledger shares; the venue still
-- showed shares that do not exist in post-split terms. With the engine silent, the close-minus-4 flatten sells every
-- share no multi-day sleeve explains: it sold those ghost shares (a wrong order). #1448 fixed the watchdog
-- (src/kaibot/engine/failsafe.py, `split_reverse_like`); this file gives the dead-man the same rule.
--
-- The rule (failsafe.plan, the same constants). At the flatten only, a symbol is NOT sold (it is reported in
-- `split_held`, with an alarm) when its venue count differs from the book's multi-day count AND it had a REVERSE split
-- in the last 10 days (failsafe.SPLIT_HOLD_DAYS):
--   - booked by the ledger: a `split_booked` event of the active run (the engine writes one per split it books,
--     engine/corporate.py) with an ex-date in the last 10 days; the smallest ratio decides: below 1 is reverse; a
--     row without a usable ratio counts as 0 (held);
--   - only posted by the venue (a SPLIT account activity in the last 10 days; it carries no ratio): the position's
--     avg_entry_price / current_price below 0.75 (failsafe.SPLIT_REVERSE_PRICE) is reverse-like; no usable price:
--     held.
-- A forward split, or no recent split, sells as before (seed 2797244405: an unapplied forward split shows fewer
-- shares than exist, all real). With no multi-day shares anywhere and a held symbol, the other symbols are closed
-- one by one instead of the blanket DELETE /v2/positions (which would sell the held one too).
--
-- The change:
--   - kaibot.deadman_pass gets a nullable column req_splits (the pg_net id of the SPLIT activities read);
--   - kaibot.deadman_check (0019's body) also reads GET /v2/account/activities?activity_types=SPLIT for the last 10
--     days with every pass (one more GET; the dead-man reads only while the engine is silent), so the first pass
--     that acts in the flatten window has it, and waits for that answer as for the other two; an unread or refused
--     answer is no venue split (the ledger's booked splits still count; the flatten runs), as the watchdog;
--   - kaibot.deadman_act (0044's body) applies the rule above; new helpers kaibot.deadman_recent_splits and
--     kaibot.deadman_split_reverse_like.
-- Unchanged: everything else the dead-man does (entries cancelled, stops, #291's split_like and rename, #585's ids,
-- the 3-minute look-back), deadman_flatten, deadman_tick, deadman_watch and pg_cron's job.
-- No delete, drop or truncate; one `add column if not exists`.
--
-- Guard. One transaction; it refuses (raises, nothing changed) unless kaibot.deadman_act's body is exactly 0044's and
-- kaibot.deadman_check's exactly 0019's (md5 below). Apply outside 09:30-16:00 ET.
--
-- Check after applying (read-only):
--   select column_name from information_schema.columns
--     where table_schema = 'kaibot' and table_name = 'deadman_pass' and column_name = 'req_splits';   -- req_splits
--   select prosrc like '%split_held%' and prosrc like '%deadman_split_reverse_like%' and prosrc like '%.g%'
--     from pg_proc where proname = 'deadman_act';                                                       -- true
--   select prosrc like '%activity_types%' from pg_proc where proname = 'deadman_check';               -- true
--   select kaibot.deadman_split_reverse_like('D', '{"avg_entry_price": "149", "current_price": "298"}', '{}',
--                                            array['D']),
--          kaibot.deadman_split_reverse_like('D', '{"avg_entry_price": "150", "current_price": "75"}', '{}',
--                                            array['D']),
--          kaibot.deadman_split_reverse_like('D', '{}', '{"D": 2}', '{}');                        -- true | false | false
--   select has_function_privilege('authenticated', 'kaibot.deadman_act(bigint, jsonb, boolean, timestamptz)',
--                                 'execute');                                                            -- false
--   select count(*) from cron.job where jobname = 'kaibot_deadman';                                     -- 1

begin;

-- #1519 (audit 6 B6-3): refuses to run over a database that already has a later migration, so re-running this
-- file can never put back older function bodies (docs/ops/migrations_pending.md, "Never").
do $kb_level$
declare lvl integer;
begin
  if to_regprocedure('public.kb_schema_level()') is not null then
    execute 'select public.kb_schema_level()' into lvl;
    if lvl > 80 then
      raise exception '0080 is older than this database (schema level %): an applied migration is never run again (#1519)', lvl;
    end if;
  end if;
end
$kb_level$;

-- refuse unless the database has exactly 0044's deadman_act and 0019's deadman_check (applied twice, or over a hand
-- edit: nothing changes)
do $guard$
declare
  a text;
  c text;
begin
  select md5(prosrc) into a from pg_proc
    where oid = to_regprocedure('kaibot.deadman_act(bigint, jsonb, boolean, timestamptz)');
  select md5(prosrc) into c from pg_proc
    where oid = to_regprocedure('kaibot.deadman_check(boolean, boolean, timestamptz)');
  if a is distinct from 'f36b412f1573133187d8449699bc2a83' then
    raise exception '0080: kaibot.deadman_act is not 0044''s (md5 %, expected f36b412f1573133187d8449699bc2a83): nothing changed', a;
  end if;
  -- d228ec1a...: 0019's body as written; 250dd828...: the same body with its comments stripped, as production holds it
  -- (applied through a path that drops comments; checked 14 Dec 2026: md5 of the body without whitespace is equal)
  if c is null or c not in ('d228ec1a812b3be694a9fd9f1e514c57', '250dd82822bcd3cb5d6e424dc4f016ba') then
    raise exception '0080: kaibot.deadman_check is not 0019''s (md5 %, expected d228ec1a812b3be694a9fd9f1e514c57 or its comment-free 250dd82822bcd3cb5d6e424dc4f016ba): nothing changed', c;
  end if;
end
$guard$;

-- the pg_net id of the pass's SPLIT activities read (null outside the flatten window, and for passes before 0080)
alter table kaibot.deadman_pass add column if not exists req_splits bigint;

-- failsafe.recent_splits: symbol -> the smallest ratio (new shares per old) of the splits run `rid`'s ledger booked
-- with an ex-date in the last `days` days (its `split_booked` events; the ex-date from the payload or its
-- `split:<symbol>:<ex date>:<ratio>` ref). A row without a usable ratio counts as 0 (reverse: held).
create or replace function kaibot.deadman_recent_splits(rid bigint, today date, days integer default 10)
returns jsonb
language plpgsql stable
set search_path = ''
as $$
declare
  out jsonb;
begin
  select coalesce(jsonb_object_agg(z.symbol, z.ratio), '{}'::jsonb) into out from (
    select y.symbol, min(y.ratio) as ratio from (
      select e.payload->>'symbol' as symbol,
             coalesce(nullif(left(coalesce(e.payload->>'ex_date', ''), 10), ''),
                      case when coalesce(e.payload->>'ref', '') like 'split:%:%:%'
                           then split_part(e.payload->>'ref', ':', 3) end) as on_day,
             case when coalesce(e.payload->>'ratio', '') ~ '^\s*[+]?([0-9]+\.?[0-9]*|\.[0-9]+)([eE][-+]?[0-9]+)?\s*$'
                  then greatest((e.payload->>'ratio')::numeric, 0) else 0 end as ratio
        from kaibot.event e
        where e.type = 'split_booked' and e.run_id = rid
          and e.ts >= (today - days - 1)::timestamptz) y   -- booked on or after its ex-date
    where coalesce(y.symbol, '') <> '' and coalesce(y.on_day, '') <> '' and y.on_day >= (today - days)::text
    group by y.symbol) z;
  return out;
exception when others then
  -- as failsafe.recent_splits: never raises; unreadable is none (the venue's SPLIT rows still count)
  return '{}'::jsonb;
end;
$$;

-- failsafe.split_reverse_like: `sym` had a split in the last 10 days that may leave the venue showing shares that do
-- not exist (a reverse split the paper venue has not applied). The booked ratio decides (below 1); for a split only
-- the venue posted, its prices (avg_entry_price / current_price below 0.75, failsafe.SPLIT_REVERSE_PRICE); no usable
-- price: true (held, never sold wrongly). No recent split, or a forward one: false (the flatten as before).
create or replace function kaibot.deadman_split_reverse_like(sym text, pos_row jsonb, booked jsonb, venue text[])
returns boolean
language plpgsql immutable
set search_path = ''
as $$
declare
  num constant text := '^\s*[-+]?([0-9]+\.?[0-9]*|\.[0-9]+)([eE][-+]?[0-9]+)?\s*$';
  e text := pos_row->>'avg_entry_price';
  c text := pos_row->>'current_price';
begin
  if coalesce(booked, '{}'::jsonb) ? sym then
    return coalesce(case when (booked->>sym) ~ num then (booked->>sym)::numeric end, 0) < 1 - 0.000000001;
  end if;
  if not (sym = any(coalesce(venue, '{}'::text[]))) then
    return false;
  end if;
  if coalesce(e, '') !~ num or coalesce(c, '') !~ num or e::numeric <= 0 or c::numeric <= 0 then
    return true;
  end if;
  return e::numeric / c::numeric < 0.75;
end;
$$;

create or replace function kaibot.deadman_check(force boolean default false, p_flatten boolean default null,
                                                p_now timestamptz default null)
returns text
language plpgsql
security definer
set search_path = kaibot, pg_temp
as $$
declare
  base constant text := 'https://paper-api.alpaca.markets';
  t timestamptz := coalesce(p_now, now());
  ny timestamp := t at time zone 'America/New_York';
  ex kaibot.market_calendar_exception%rowtype;
  close_ts timestamp;
  win boolean;
  hb timestamptz;
  key_id text;
  secret text;
  hdr jsonb;
  p kaibot.deadman_pass%rowtype;
  res jsonb;
  said text := null;
begin
  select * into ex from kaibot.market_calendar_exception where day = ny::date;
  close_ts := ny::date + coalesce(ex.close_et, time '16:00');
  if not force then
    if extract(isodow from ny) not between 1 and 5 then
      return 'weekend';
    end if;
    if ex.day is not null and ex.close_et is null then
      return 'market holiday';
    end if;
    if ny < ny::date + time '09:30' or ny >= close_ts then
      return 'market closed';
    end if;
  end if;
  -- the flatten window: from the close minus 4 minutes (watchdog.DEADMAN_BEFORE_CLOSE) to the close
  win := coalesce(p_flatten, ny >= close_ts - interval '4 minutes' and ny < close_ts);
  select h.ts into hb from kaibot.heartbeat h where h.process = 'engine';
  if hb is not null and hb > t - interval '3 minutes' then
    -- a read made while the engine was briefly stale is never acted on later (review of #180)
    update kaibot.deadman_pass set state = 'expired', result = '{"error": "the engine beat again"}'::jsonb
      where state = 'reading';
    return 'engine alive';
  end if;
  select decrypted_secret into key_id from vault.decrypted_secrets where name = 'kaibot_alpaca_paper_key_id';
  select decrypted_secret into secret from vault.decrypted_secrets where name = 'kaibot_alpaca_paper_secret';
  if key_id is null or secret is null then
    if not exists (select 1 from kaibot.halt h where h.kind = 'deadman' and h.session = ny::date
                   and h.reason like '%no paper keys%') then
      insert into kaibot.halt (kind, reason, session)
      values ('deadman', 'engine heartbeat stale but no paper keys in Vault: nothing checked', ny::date);
    end if;
    return 'no keys';
  end if;
  hdr := jsonb_build_object('APCA-API-KEY-ID', key_id, 'APCA-API-SECRET-KEY', secret);

  -- act on the newest pass whose answers are in
  -- only a read of the last 3 minutes is acted on; anything older expires (an old view of the account could put a
  -- stop on a position that is flat by now, or sell shares that are gone)
  update kaibot.deadman_pass set state = 'expired', result = '{"error": "read more than 3 minutes ago"}'::jsonb
    where state = 'reading' and (ts < t - interval '3 minutes' or ts > t);
  select * into p from kaibot.deadman_pass dp where dp.state = 'reading' order by dp.id desc limit 1;
  if p.id is not null then
    if exists (select 1 from net._http_response r where r.id = p.req_positions)
       and exists (select 1 from net._http_response r where r.id = p.req_orders)
       -- #1450: and the SPLIT activities read (a pass made before 0080 has none)
       and (p.req_splits is null or exists (select 1 from net._http_response r where r.id = p.req_splits)) then
      res := kaibot.deadman_act(p.id, hdr, win, t);
      if res is not null and not exists (select 1 from kaibot.halt h where h.kind = 'deadman'
                                         and h.session = ny::date and h.reason like 'engine silent%') then
        insert into kaibot.halt (kind, reason, session)
        values ('deadman', format('engine silent (heartbeat %s): entry orders canceled, protective stops checked, '
                                  'multi-day positions kept (pass %s)',
                                  coalesce(to_char(hb, 'YYYY-MM-DD HH24:MI:SS TZ'), 'missing'), p.id), ny::date);
      end if;
      said := coalesce(format('acted: %s entries canceled, %s stops, %s closed, %s sold',
                              jsonb_array_length(res->'canceled'), jsonb_array_length(res->'stops'),
                              jsonb_array_length(res->'closed'), jsonb_array_length(res->'sold')),
                       'pass expired: the broker did not answer');
    else
      return 'waiting for the broker''s answers';
    end if;
  end if;

  -- read the account again: every minute in the flatten window, else every 5 minutes
  if win or force or not exists (select 1 from kaibot.deadman_pass dp where dp.ts > t - interval '5 minutes'
                                 and dp.ts <= t) then
    insert into kaibot.deadman_pass (ts, session, req_positions, req_orders, req_splits)
    values (t, ny::date,
            net.http_get(url := base || '/v2/positions', headers := hdr, timeout_milliseconds := 10000),
            net.http_get(url := base || '/v2/orders', params := '{"status": "open", "nested": "true", "limit": "500"}'::jsonb,
                         headers := hdr, timeout_milliseconds := 10000),
            -- #1450: the venue's SPLIT rows of the last 10 days (failsafe.SPLIT_HOLD_DAYS), read with every pass so
            -- the first pass that acts in the flatten window has them (the watchdog reads them at its flatten)
            net.http_get(url := base || '/v2/account/activities',
                         params := jsonb_build_object('activity_types', 'SPLIT', 'direction', 'desc', 'page_size', '100',
                                                      'after', to_char((t - interval '10 days') at time zone 'UTC',
                                                                       'YYYY-MM-DD"T"HH24:MI:SS"Z"')),
                         headers := hdr, timeout_milliseconds := 10000));
    return coalesce(said || '; ', '') || 'reading the account';
  end if;
  return coalesce(said, 'nothing due');
end;
$$;

create or replace function kaibot.deadman_act(pass_id bigint, hdr jsonb, flatten boolean, t timestamptz)
returns jsonb
language plpgsql
security definer
set search_path = kaibot, pg_temp
as $$
declare
  base constant text := 'https://paper-api.alpaca.markets';
  ny timestamp := t at time zone 'America/New_York';
  p kaibot.deadman_pass%rowtype;
  pos jsonb;
  ord jsonb;
  rid bigint;
  sess date;
  o jsonb;
  x record;
  s record;
  sym text;
  have numeric;
  last numeric;
  book_md numeric;
  covered numeric;
  md numeric;
  free numeric;
  want integer;
  q integer;
  px numeric;
  why text;
  intraday integer;
  other numeric;    -- #291: shares held by sell orders that are not multi-day stops (intraday legs, manual)
  ratio numeric;    -- #291: the broker's count over the book's, when it is a split's ratio
  cap integer;      -- #291: after a reverse split, the most shares a stop may cover
  renamed jsonb := '{}'::jsonb;  -- #291: unexplained position -> the gone multi-day symbol it holds the shares of
  sp numeric;       -- #291: the sleeve's stop price, null when the book is on yesterday's basis (split, renamed)
  any_md boolean := false;
  others text[];
  -- #585: a deterministic client id per decision: <root>.g<n>, root = kbdm-...-<session yyyymmdd>-<purpose>
  root text;
  gen integer;
  cid text;
  again boolean;    -- this id was sent before today: a re-send (the venue refuses it as a duplicate if it exists)
  req bigint;
  lk record;
  lkb jsonb;
  epoch bigint;
  booked jsonb := '{}'::jsonb;  -- #1450: symbol -> the smallest ratio the ledger booked in the last 10 days
  venue text[] := '{}'::text[];  -- #1450: symbols the venue posted a SPLIT for in the last 10 days
  acts jsonb;
  res jsonb := jsonb_build_object('canceled', '[]'::jsonb, 'stops', '[]'::jsonb, 'cancel', '[]'::jsonb,
                                  'closed', '[]'::jsonb, 'sold', '[]'::jsonb, 'multi_day', '{}'::jsonb,
                                  'unprotected', '{}'::jsonb, 'alarms', '[]'::jsonb, 'flatten', flatten,
                                  'sales', '[]'::jsonb, 'lookups', '[]'::jsonb, 'already_sent', '[]'::jsonb,
                                  'split_held', '{}'::jsonb);
begin
  select * into p from kaibot.deadman_pass where id = pass_id;
  select r.content::jsonb into pos from net._http_response r where r.id = p.req_positions and r.status_code = 200;
  select r.content::jsonb into ord from net._http_response r where r.id = p.req_orders and r.status_code = 200;
  if pos is null or ord is null then
    update kaibot.deadman_pass set state = 'expired', result = jsonb_build_object('error', 'the broker did not answer')
      where id = pass_id;
    return null;
  end if;

  -- #585: the lease epoch this pass saw (#584), for the record only: the dead-man acts only while the engine is silent
  begin
    execute 'select epoch from kaibot.engine_lease limit 1' into epoch;
    res := res || jsonb_build_object('epoch', epoch);
  exception when others then
    null;  -- no lease table or no epoch column: nothing to record
  end;
  -- #585: an earlier order of today the venue refused because its client id is in use is present, not an alarm
  res := jsonb_set(res, '{already_sent}', coalesce((
    select jsonb_agg(distinct st->>'coid') from kaibot.deadman_pass dp,
      jsonb_array_elements(coalesce(dp.result->'stops', '[]'::jsonb) || coalesce(dp.result->'sales', '[]'::jsonb)) st,
      net._http_response r
    where dp.session = p.session and dp.id <> pass_id and st ? 'req' and r.id = (st->>'req')::bigint
      and r.status_code = 422 and coalesce(r.content, '') like '%client_order_id%'), '[]'::jsonb));

  -- 1. entry orders
  for o in select * from jsonb_array_elements(ord) loop
    if o->>'side' = 'buy' and coalesce(o->>'client_order_id', '') like 'kb%'
       and o->>'status' in ('new', 'accepted', 'pending_new', 'partially_filled', 'held', 'accepted_for_bidding',
                            'pending_replace')
       and o->>'filled_at' is null then  -- a partly filled entry too: its rest is cancelled, what filled keeps its legs
      perform net.http_delete(url := base || '/v2/orders/' || (o->>'id'), headers := hdr,
                              timeout_milliseconds := 10000);
      res := jsonb_set(res, '{canceled}', (res->'canceled') || to_jsonb(o->>'symbol'));
    end if;
  end loop;

  -- 2. the book: the active run's multi-day sleeves at its last close
  select r.id into rid from kaibot.run r where r.status in ('running', 'paused') and coalesce(r.kind, 'paper') = 'paper'
    order by r.id desc limit 1;
  select max(lp.session) into sess from kaibot.ledger_position lp where lp.run_id = rid;
  if sess is null then
    res := jsonb_set(res, '{alarms}', (res->'alarms')
             || to_jsonb('book unknown: multi-day shares taken from the resting multi-day stops only'::text));
  end if;

  -- #1450 (seed 772049902): the recent splits, read for the flatten only. The ledger's (its split_booked events) and
  -- the venue's SPLIT rows; an unread or unreadable answer is no venue split (the ledger's still count), as the
  -- watchdog's _venue_splits
  if flatten then
    booked := kaibot.deadman_recent_splits(rid, ny::date);
    begin
      select r.content::jsonb into acts from net._http_response r where r.id = p.req_splits and r.status_code = 200;
      if jsonb_typeof(acts) = 'array' then
        select coalesce(array_agg(distinct a->>'symbol'), '{}'::text[]) into venue from jsonb_array_elements(acts) a
          where coalesce(a->>'activity_type', 'SPLIT') = 'SPLIT' and coalesce(a->>'symbol', '') <> '';
      end if;
    exception when others then
      venue := '{}'::text[];
    end;
    if p.req_splits is null or acts is null then
      res := res || '{"split_activities": "unread"}'::jsonb;
    end if;
  end if;

  -- #291: a multi-day symbol gone at the broker while an unexplained position (no book row, no sell order) holds
  -- exactly its shares: taken as the renamed holding (a symbol change while the engine was down) and kept
  for x in select e.key as symbol, (e.value->>'qty')::numeric as qty from jsonb_each(
             coalesce((select jsonb_object_agg(a->>'symbol', a) from jsonb_array_elements(pos) a), '{}'::jsonb)) e
           order by e.key loop
    continue when coalesce(x.qty, 0) <= 0;
    continue when exists (select 1 from kaibot.ledger_position lp where lp.run_id = rid and lp.session = sess
                          and lp.symbol = x.symbol and kaibot.deadman_md(lp.strategy) and lp.qty > 0);
    continue when exists (select 1 from kaibot.deadman_sells(ord, x.symbol));
    sym := null;
    select g.symbol into sym from (
        select lp.symbol, sum(lp.qty) as q from kaibot.ledger_position lp
        where lp.run_id = rid and lp.session = sess and kaibot.deadman_md(lp.strategy) and lp.qty > 0
          and (lp.opened_session is null or lp.opened_session < lp.session)  -- #344: held over a close only
        group by lp.symbol) g
      where abs(g.q - x.qty) <= 0.000000001
        and not exists (select 1 from jsonb_array_elements(pos) a
                        where a->>'symbol' = g.symbol and coalesce((a->>'qty')::numeric, 0) > 0)
        and not exists (select 1 from jsonb_each_text(renamed) rr where rr.value = g.symbol)
      order by g.symbol limit 1;
    if sym is not null then
      renamed := renamed || jsonb_build_object(x.symbol, sym);
    end if;
  end loop;

  for x in select e.key as symbol, e.value as v from jsonb_each(
             coalesce((select jsonb_object_agg(a->>'symbol', a) from jsonb_array_elements(pos) a), '{}'::jsonb)) e
           order by e.key loop
    sym := x.symbol;
    have := coalesce((x.v->>'qty')::numeric, 0);
    last := nullif((x.v->>'current_price')::numeric, 0);
    continue when have <= 0;
    select coalesce(sum(lp.qty), 0) into book_md from kaibot.ledger_position lp
      where lp.run_id = rid and lp.session = sess and lp.symbol = sym and kaibot.deadman_md(lp.strategy);
    select coalesce(sum(z.qty), 0) into covered from kaibot.deadman_sells(ord, sym) z
      where z.type in ('stop', 'stop_limit') and kaibot.deadman_md((kaibot.deadman_coid(z.coid))[1]);
    md := least(greatest(book_md, covered), have);
    if renamed ? sym then
      md := have;
      res := jsonb_set(res, '{alarms}', (res->'alarms') || to_jsonb(format(
               '%s: %s shares, no book row, and %s with the same shares is gone at the broker (a symbol change?): '
               'kept as multi-day, not sold', sym, have, renamed->>sym)));
    end if;
    -- #291: the broker's count is the book's times a split's ratio (the book is yesterday's): the shares no
    -- intraday leg explains are kept as multi-day; after a reverse split stops cover at most the broker's shares
    select coalesce(sum(z.qty), 0) into other from kaibot.deadman_sells(ord, sym) z
      where not (z.type in ('stop', 'stop_limit') and kaibot.deadman_md((kaibot.deadman_coid(z.coid))[1]));
    ratio := kaibot.deadman_split_like(have, book_md);
    cap := 2147483647;
    if renamed ? sym then
      cap := floor(md)::integer;
    end if;
    if ratio is not null then
      md := case when ratio > 1 then have - other else least(md, have) end;
      cap := floor(md)::integer;  -- #291: a stop covers at most the shares kept
      res := jsonb_set(res, '{alarms}', (res->'alarms') || to_jsonb(format(
               '%s: the broker holds %s shares, the book %s (a split today?): %s kept as multi-day, nothing of them sold',
               sym, have, book_md, md)));
    end if;
    select greatest(have - coalesce(sum(z.qty), 0), 0) into free from kaibot.deadman_sells(ord, sym) z;
    for s in select lp.strategy, sum(lp.qty) as qty, max(lp.stop_px) as stop_px from kaibot.ledger_position lp
             where lp.run_id = rid and lp.session = sess and lp.symbol = coalesce(renamed->>sym, sym)  -- #291
               and kaibot.deadman_md(lp.strategy)
             group by lp.strategy order by lp.strategy loop
      -- #291: on a split the sleeve's shares times the ratio; the book's stop price is on the old basis (or, for a
      -- renamed holding, another symbol's): not used, the emergency stop below the last price is
      sp := case when ratio is not null or renamed ? sym then null else s.stop_px end;
      select floor(s.qty * coalesce(ratio, 1) + 0.000000001)::integer - floor(coalesce(sum(z.qty), 0))::integer into want
        from kaibot.deadman_sells(ord, sym) z
        where z.type in ('stop', 'stop_limit')
          and (kaibot.deadman_coid(z.coid))[1] = kaibot.deadman_clean(s.strategy);
      want := least(want, cap - floor(covered)::integer);  -- #291
      continue when want < 1;
      -- a stop the dead-man itself sent in the last 3 minutes may not be listed yet: never send it twice
      continue when exists (select 1 from kaibot.deadman_pass dp, jsonb_array_elements(dp.result->'stops') st
                            where dp.id <> pass_id and dp.ts > t - interval '3 minutes'
                              and st->>'symbol' = sym and st->>'strategy' = s.strategy
                              and (st->>'qty')::integer >= want);
      q := least(want, floor(free)::integer);
      if sp is not null and sp > 0 and (last is null or sp < last) then
        px := round(sp, 2); why := 'known stop';
      elsif last is null then
        px := case when sp > 0 then round(sp, 2) end; why := 'known stop (no last price)';
      else
        px := floor(last * 0.90 * 100) / 100;
        why := 'emergency: 10% below the last price ' || case when sp is null then '(no stop known)'
               else format('(stop %s not below the last price %s)', sp, last) end;
      end if;
      if q >= 1 and px is not null then
        -- #585: one id per sleeve and session; its generation rises only on the venue's word that the order ended
        root := 'kbdm-' || left(kaibot.deadman_clean(s.strategy), 40) || '-' || left(kaibot.deadman_clean(sym), 12)
                || '-' || to_char(p.session, 'YYYYMMDD') || '-dmstop';
        select max((st->>'gen')::integer) into gen from kaibot.deadman_pass dp,
          jsonb_array_elements(coalesce(dp.result->'stops', '[]'::jsonb)) st
          where dp.session = p.session and dp.id <> pass_id and st->>'root' = root;
        again := gen is not null;
        gen := coalesce(gen, 0);
        if again and exists (select 1 from jsonb_array_elements(ord) oo
                             where oo->>'client_order_id' = root || '.g' || gen
                                or left(oo->>'client_order_id', length(root || '.g' || gen) + 2) = root || '.g' || gen || '.r') then
          -- listed in this read (itself, or the engine's replacement of it, `<id>.r<k>`, #197), so already counted
          -- in `want`: the shares left need a new stop
          gen := gen + 1;
          again := false;
        end if;
        if again then
          for lk in select r.content from kaibot.deadman_pass dp,
                      jsonb_array_elements(coalesce(dp.result->'lookups', '[]'::jsonb)) l, net._http_response r
                    where dp.session = p.session and dp.id <> pass_id and l->>'coid' = root || '.g' || gen
                      and r.id = (l->>'req')::bigint and r.status_code = 200 loop
            begin
              lkb := lk.content::jsonb;
            exception when others then
              lkb := null;  -- an unreadable answer is no evidence
            end;
            -- QA on #615: any status that is not live counts as ended, `replaced` included: the engine's
            -- replacement (`replaced_by`, `<id>.r<k>`) is followed in this read, and a stop that is not listed
            -- here under the id, a replacement's id or the replacement's order id needs a new one (a missing stop
            -- is the worse failure; a second one on a late read is bounded by the venue's share reservation)
            if lkb->>'client_order_id' = root || '.g' || gen
               and coalesce(lkb->>'status', '') not in ('new', 'accepted', 'pending_new', 'partially_filled', 'held',
                                                        'accepted_for_bidding', 'pending_replace', 'pending_cancel',
                                                        'calculated', 'stopped', 'suspended')
               and not exists (select 1 from jsonb_array_elements(ord) oo
                               where oo->>'client_order_id' = root || '.g' || gen
                                  or left(oo->>'client_order_id', length(root || '.g' || gen) + 2)
                                     = root || '.g' || gen || '.r'
                                  or oo->>'id' = lkb->>'replaced_by') then
              gen := gen + 1;  -- the id was used by an order that has ended: a new stop is needed
              again := false;
              exit;
            end if;
          end loop;
        end if;
        cid := root || '.g' || gen;
        req := net.http_post(
          url := base || '/v2/orders',
          body := jsonb_build_object('symbol', sym, 'qty', q::text, 'side', 'sell', 'type', 'stop',
                                     'time_in_force', 'gtc', 'stop_price', to_char(px, 'FM999999990.00'),
                                     'client_order_id', cid),
          headers := hdr || '{"Content-Type": "application/json"}'::jsonb, timeout_milliseconds := 10000);
        if again then  -- the next pass asks the venue what became of it (GET /v2/orders:by_client_order_id)
          res := jsonb_set(res, '{lookups}', (res->'lookups') || jsonb_build_object('coid', cid, 'req',
                   net.http_get(url := base || '/v2/orders:by_client_order_id',
                                params := jsonb_build_object('client_order_id', cid), headers := hdr,
                                timeout_milliseconds := 10000)));
        end if;
        res := jsonb_set(res, '{stops}', (res->'stops') || jsonb_build_object('strategy', s.strategy, 'symbol', sym,
                                                                              'qty', q, 'stop', px, 'why', why,
                                                                              'root', root, 'gen', gen,
                                                                              'coid', cid, 'req', req));
        free := free - q;
        cap := cap - q;
      end if;
      if q < want or px is null then
        res := jsonb_set(res, '{unprotected}', (res->'unprotected') || jsonb_build_object(sym,
                 coalesce((res->'unprotected'->>sym)::numeric, 0) + want - case when px is null then 0 else q end));
        res := jsonb_set(res, '{alarms}', (res->'alarms') || to_jsonb(format(
                 '%s (%s): multi-day shares without a protective stop', sym, s.strategy)));
      end if;
    end loop;
    if md > 0 then
      any_md := true;
      res := jsonb_set(res, '{multi_day}', (res->'multi_day') || jsonb_build_object(sym, md));
    end if;
    intraday := floor(have - md)::integer;
    continue when not flatten or intraday < 1;
    -- #1450 (seed 772049902): a reverse split in the last 10 days and the venue's count is not the book's: the excess
    -- may be a paper split support has not corrected (shares that do not exist): never sold by the dead-man
    if abs(have - book_md) > 0.000000001 and kaibot.deadman_split_reverse_like(sym, x.v, booked, venue) then
      res := jsonb_set(res, '{split_held}', (res->'split_held') || jsonb_build_object(sym, have));
      res := jsonb_set(res, '{alarms}', (res->'alarms') || to_jsonb(format(
               '%s: the broker holds %s shares, the book %s, and %s split in the last 10 days (a paper split not '
               'applied yet?): nothing sold at the flatten; the owner checks the position', sym, have, book_md, sym)));
      continue;
    end if;
    if md <= 0 then
      res := jsonb_set(res, '{closed}', (res->'closed') || to_jsonb(sym));
    else
      res := jsonb_set(res, '{sold}', (res->'sold') || jsonb_build_object('symbol', sym, 'qty', intraday));
    end if;
  end loop;

  -- 4. the flatten window: intraday shares only
  if flatten and jsonb_array_length(res->'closed') + jsonb_array_length(res->'sold') > 0 then
    -- #1450: with a held symbol the blanket close would sell it too: the others are closed one by one
    if not any_md and res->'split_held' = '{}'::jsonb then
      if not exists (select 1 from kaibot.deadman_pass dp where dp.session = p.session and dp.id <> pass_id
                     and coalesce((dp.result->>'flattened_all')::boolean, false)) then
        perform net.http_delete(url := base || '/v2/positions', params := '{"cancel_orders": "true"}'::jsonb,
                                headers := hdr, timeout_milliseconds := 10000);
        res := res || '{"flattened_all": true}'::jsonb;
      end if;
    else
      for sym in select jsonb_array_elements_text(res->'closed') loop
        -- every order on the symbol goes first (it holds the shares); the close is sent once none is left
        select array_agg(z.id) into others from kaibot.deadman_sells(ord, sym) z;
        if coalesce(array_length(others, 1), 0) > 0 then
          perform net.http_delete(url := base || '/v2/orders/' || i, headers := hdr, timeout_milliseconds := 10000)
            from unnest(others) i;
          res := jsonb_set(res, '{cancel}', (res->'cancel') || to_jsonb(others));
        else
          perform net.http_delete(url := base || '/v2/positions/' || sym, headers := hdr,
                                  timeout_milliseconds := 10000);
        end if;
      end loop;
      for o in select jsonb_array_elements(res->'sold') loop
        sym := o->>'symbol';
        -- #585: one id per symbol and session for the sale, as for the stop; a filled sale is never evidence (a
        -- second sale on a late positions read would sell short)
        root := 'kbdm-intraday-' || left(kaibot.deadman_clean(sym), 12) || '-' || to_char(p.session, 'YYYYMMDD')
                || '-x';
        select max((st->>'gen')::integer) into gen from kaibot.deadman_pass dp,
          jsonb_array_elements(coalesce(dp.result->'sales', '[]'::jsonb)) st
          where dp.session = p.session and dp.id <> pass_id and st->>'root' = root;
        again := gen is not null;
        gen := coalesce(gen, 0);
        if again then
          for lk in select r.content from kaibot.deadman_pass dp,
                      jsonb_array_elements(coalesce(dp.result->'lookups', '[]'::jsonb)) l, net._http_response r
                    where dp.session = p.session and dp.id <> pass_id and l->>'coid' = root || '.g' || gen
                      and r.id = (l->>'req')::bigint and r.status_code = 200 loop
            begin
              lkb := lk.content::jsonb;
            exception when others then
              lkb := null;
            end;
            if lkb->>'client_order_id' = root || '.g' || gen
               and lkb->>'status' in ('canceled', 'expired', 'rejected', 'done_for_day')
               and not exists (select 1 from jsonb_array_elements(ord) oo
                               where oo->>'client_order_id' = root || '.g' || gen) then
              gen := gen + 1;
              again := false;
              exit;
            end if;
          end loop;
        end if;
        cid := root || '.g' || gen;
        -- our own sale still working is left to work: neither cancelled nor sent again
        continue when exists (select 1 from kaibot.deadman_sells(ord, sym) z where z.coid = cid);
        select array_agg(z.id) into others from kaibot.deadman_sells(ord, sym) z
          where not ((z.type in ('stop', 'stop_limit')) and kaibot.deadman_md((kaibot.deadman_coid(z.coid))[1]));
        if coalesce(array_length(others, 1), 0) > 0 then
          perform net.http_delete(url := base || '/v2/orders/' || i, headers := hdr, timeout_milliseconds := 10000)
            from unnest(others) i;
          res := jsonb_set(res, '{cancel}', (res->'cancel') || to_jsonb(others));
        else
          req := net.http_post(
            url := base || '/v2/orders',
            body := jsonb_build_object('symbol', sym, 'qty', (o->>'qty'), 'side', 'sell', 'type', 'market',
                                       'time_in_force', 'day', 'client_order_id', cid),
            headers := hdr || '{"Content-Type": "application/json"}'::jsonb, timeout_milliseconds := 10000);
          if again then
            res := jsonb_set(res, '{lookups}', (res->'lookups') || jsonb_build_object('coid', cid, 'req',
                     net.http_get(url := base || '/v2/orders:by_client_order_id',
                                  params := jsonb_build_object('client_order_id', cid), headers := hdr,
                                  timeout_milliseconds := 10000)));
          end if;
          res := jsonb_set(res, '{sales}', (res->'sales') || jsonb_build_object('symbol', sym, 'qty', (o->>'qty'),
                                                                                'root', root, 'gen', gen,
                                                                                'coid', cid, 'req', req));
        end if;
      end loop;
    end if;
  end if;
  update kaibot.deadman_pass set state = 'done', result = res where id = pass_id;
  return res;
end;
$$;

-- as 0019, 0022 and 0044: only the dead-man itself (pg_cron, as the owner) runs these
revoke all on function kaibot.deadman_check(boolean, boolean, timestamptz) from public;
revoke all on function kaibot.deadman_check(boolean, boolean, timestamptz) from anon, authenticated;
revoke all on function kaibot.deadman_act(bigint, jsonb, boolean, timestamptz) from public;
revoke all on function kaibot.deadman_act(bigint, jsonb, boolean, timestamptz) from anon, authenticated;
revoke all on function kaibot.deadman_recent_splits(bigint, date, integer) from public;
revoke all on function kaibot.deadman_recent_splits(bigint, date, integer) from anon, authenticated;
revoke all on function kaibot.deadman_split_reverse_like(text, jsonb, jsonb, text[]) from public;
revoke all on function kaibot.deadman_split_reverse_like(text, jsonb, jsonb, text[]) from anon, authenticated;

commit;
