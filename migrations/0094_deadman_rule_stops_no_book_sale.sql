-- 0094: the dead-man's protection matches the rule, and it never sells the multi-day book at the flatten
-- (audit 6: B6-5 #1521, the SQL half of E36-2 #1539 and E36-7 #1544). After 0080.
--
-- Status (applied or pending): docs/ops/migrations_pending.md.
-- Production migrations are the stakeholder's: the owner applies this one (it changes the dead-man).
--
-- Why.
--   - E36-2: the live rule (trend_momentum, also mom_12_1_band and its no-filter neighbour) is pre-registered with
--     no protective stop (engine/failsafe.PREREG_STOP_ATR; the engine writes stop_state 'none_by_design', 0028), yet
--     with the engine silent the dead-man put a GTC stop 10% below the last price on every holding of it, which then
--     rested after the engine was back. The watchdog stopped doing so in the same change (failsafe.wants_stop); the
--     engine now cancels such a stop at its first sync after it ticks again, at any time of day.
--   - B6-5: config/profiles.yaml has `intraday.enabled: false`, so the live engine holds no intraday shares. In the
--     close-minus-4 flatten the only shares above the book's multi-day count are multi-day shares the Supabase copy
--     of the book does not show yet (the replica lags), a run whose rows are missing, or a manual trade. Selling them
--     at market is never right; with no book rows at all it sold the whole account (DELETE /v2/positions).
--
-- The change: kaibot.deadman_act is 0080's body with three edits, and two new helpers:
--   - kaibot.deadman_wants_stop(strategy): false for a rule whose pre-registration has no stop (the same list as
--     engine/failsafe.PREREG_STOP_ATR; tests/test_audit6_deadman_0094_sql.py keeps the two equal). No stop is placed
--     for such a sleeve; its shares still count as multi-day (never sold).
--   - kaibot.deadman_intraday_on(): false (the intraday path is retired, M10 1.19). Re-enabling it needs a migration
--     that makes this true (the test above fails until then). While false, and whenever the book is unknown (no
--     ledger_position session of the active run), the flatten sells nothing: the shares no sleeve explains are listed
--     in the pass's result under `unexplained` and in an alarm.
-- Unchanged: entries are still cancelled, stops of rules that have them are still re-created, #291, #585 and #1450 as
-- before; deadman_check, deadman_flatten, deadman_tick, deadman_watch and pg_cron's job.
-- No delete, drop or truncate; no table change.
--
-- Guard. One transaction; it refuses (raises, nothing changed) unless kaibot.deadman_act is 0080's (it has 0080's
-- split hold and not yet this file's helpers). Any time is fine, also while the engine runs; outside 09:30-16:00 ET
-- is preferred (as every dead-man change).
--
-- Check after applying (read-only):
--   select kaibot.deadman_wants_stop('trend_momentum'), kaibot.deadman_wants_stop('trend_momentum~reg60'),
--          kaibot.deadman_wants_stop('some_rule_with_a_stop'), kaibot.deadman_intraday_on();   -- false | false | true | false
--   select prosrc like '%deadman_wants_stop%' and prosrc like '%deadman_intraday_on%' and prosrc like '%split_held%'
--     from pg_proc where proname = 'deadman_act';                                                       -- true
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
    if lvl > 94 then
      raise exception '0094 is older than this database (schema level %): an applied migration is never run again (#1519)', lvl;
    end if;
  end if;
end
$kb_level$;

do $guard$
declare
  a text;
begin
  select prosrc into a from pg_proc
    where oid = to_regprocedure('kaibot.deadman_act(bigint, jsonb, boolean, timestamptz)');
  if a is null or a not like '%deadman_split_reverse_like%' or a like '%deadman_wants_stop%' then
    raise exception '0094: kaibot.deadman_act is not 0080''s (missing, without the split hold, or already 0094): nothing changed';
  end if;
end
$guard$;

-- engine/failsafe.wants_stop: a rule pre-registered without a protective stop (PREREG_STOP_ATR value None) gets none
-- from a fail-safe; neighbours (`trend_momentum~reg60`) count as the rule. Anything else (an unknown rule too): true
create or replace function kaibot.deadman_wants_stop(strategy text) returns boolean
language sql immutable set search_path = '' as $$
  select split_part(coalesce(strategy, ''), '~', 1) not in ('trend_momentum', 'mom_12_1_band', 'mom_12_1_band_nofilter')
$$;

-- config/profiles.yaml `intraday.enabled` (M10 1.19: false). The dead-man's flatten sells shares no multi-day sleeve
-- explains only while this is true
create or replace function kaibot.deadman_intraday_on() returns boolean
language sql immutable set search_path = '' as $$
  select false
$$;

-- 0080's deadman_act, with 0094's three edits (marked "0094")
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
                                  'split_held', '{}'::jsonb, 'unexplained', '{}'::jsonb);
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
      -- 0094 (E36-2, #1539): a rule pre-registered without a protective stop gets none from the dead-man either
      continue when not kaibot.deadman_wants_stop(s.strategy);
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
    -- 0094 (B6-5 #1521, E36-7 #1544): with the intraday path off nothing legitimate is intraday (shares no sleeve
    -- explains are multi-day shares the book copy does not show yet, a run without rows, or the owner's), and with
    -- the book unknown every position looks intraday: nothing is sold, the shares are listed with an alarm
    if not kaibot.deadman_intraday_on() or sess is null then
      res := jsonb_set(res, '{unexplained}', (res->'unexplained') || jsonb_build_object(sym, intraday));
      continue;
    end if;
    if md <= 0 then
      res := jsonb_set(res, '{closed}', (res->'closed') || to_jsonb(sym));
    else
      res := jsonb_set(res, '{sold}', (res->'sold') || jsonb_build_object('symbol', sym, 'qty', intraday));
    end if;
  end loop;

  if res->'unexplained' <> '{}'::jsonb then
    res := jsonb_set(res, '{alarms}', (res->'alarms') || to_jsonb(format(
             'close minus 4 min: shares no multi-day sleeve explains NOT sold (%s): %s; the owner checks them',
             case when sess is null then 'the book is unknown' else 'the intraday path is off' end,
             res->'unexplained')));
  end if;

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

revoke all on function kaibot.deadman_act(bigint, jsonb, boolean, timestamptz) from public;
revoke all on function kaibot.deadman_act(bigint, jsonb, boolean, timestamptz) from anon, authenticated;
revoke all on function kaibot.deadman_wants_stop(text) from public;
revoke all on function kaibot.deadman_wants_stop(text) from anon, authenticated;
revoke all on function kaibot.deadman_intraday_on() from public;
revoke all on function kaibot.deadman_intraday_on() from anon, authenticated;

commit;
