-- 0139 (frontend, 28 Dec 2026; audit loop, R52-PHONE-1, R52-PHONE-2, R53-WEB-1, R54-PHONE-1, R54-WEB-2 and the check of round 55): a trim that was held back is called a sale, the sale of a
-- part is not promised for the next session, and the evening plan names no buy that the rule's own limit has paused.
--
-- Status (applied or pending): docs/ops/migrations_pending.md.
-- After 0138 (refused without it). Any time, also while the engine runs (it calls none of this), and in any order with the website, the apps
-- and the engine.
--
-- What changes.
-- 1) `kaibot.notify_handle` (0138's body): an order that the engine held back (its stock is halted during the send window, or the window ended)
--    counted as a sale only when the decision's list of sales names it. A trim and the sale of a part are worked out later, so they were
--    called "Buy of AMZN not sent", and a day whose orders were all filled "1 not filled". The side comes from the day's plan too.
-- 2) `kaibot.notify_order_text` (0136's body): the sale of a half or a third of a holding (a Custom rule) that was not filled is not sent
--    again as it is: the stock is judged again after the close, and what is left of a sale filled in part stays (docs/prereg/addenda/
--    sell_parts_limits.md). One that the broker refused is sent again, and keeps its words.
-- 3) `kaibot.plan_known` and `kaibot.limit_words` (0137's bodies): while a Custom rule's own limit (a week's or month's loss, losing sales) has
--    paused its buys, the evening plan and Activity named buys that could not happen. The reason is said instead, in the words of 0126:
--    {"why": "rule", "symbols": [], "text": "Your rule paused buying: the pot fell 2% or more this month"}. An older website
--    leaves the unknown reason out and names the buys as before; an older engine reports no such pause.
--    Not when the owner has changed these limits since the last close: the new ones are in force at the next open.
-- 4) `kaibot.plan_limits` (0137's body): with every place taken and nothing to sell, Activity offered buys that the notification rightly does
--    not name. The evening says the reason too, in the form of 3) with "All places for stocks are taken" (an older website or app leaves it out).
--    Not when the owner has raised the number of stocks since: the new one is in force at the next open.
-- 5) `kaibot.notify_places` (0127's body): a Custom rule may hold up to 50 stocks; the notifications counted at most 30 places.
-- 6) `public.kb_multiday_plan` (0133's body): what the rule's own stop loss, take profit or longest hold sells at that close is among the sales of
--    the evening plan, as the notification says since 0127. Activity said "Sell none".
-- The reminder at 15:40 New York names the pause of 3) in the same words. Every other text is the same to the byte. Seven functions; their signatures and rights stay. No table, index or column.
--
-- On a database with rows of today: nothing is said again.
-- Changes no order, size, price or stop. Creates no trial.
--
-- Check after applying (read-only; the fingerprints of scripts/migration_body_check.py say the same):
--   select prosrc like '%half_profit%' from pg_proc where proname = 'notify_order_text';                                       -- true
--   select has_function_privilege('authenticated', 'kaibot.notify_handle(bigint, timestamptz)', 'execute');                  -- false

begin;

do $kb_level$
declare lvl integer;
begin
  if to_regprocedure('public.kb_schema_level()') is not null then
    execute 'select public.kb_schema_level()' into lvl;
    if lvl > 139 then
      raise exception '0139 is older than this database (schema level %): an applied migration is never run again (#1519)', lvl;
    end if;
  end if;
end
$kb_level$;

do $kb_need$
begin
  if not exists (select 1 from pg_proc p join pg_namespace n on n.oid = p.pronamespace
                  where n.nspname = 'kaibot' and p.proname = 'notify_handle' and p.prosrc like '%It may still adjust the sizes of its stocks%') then
    raise exception '0139 needs 0138: apply it first';
  end if;
end
$kb_need$;

set local lock_timeout = '5s';  -- as every file: behind a long reader it fails instead, nothing changed

-- ---------- 1) an order that was held back: 0138's body ----------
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
  st text;      -- 0131: running, paused, or over
  late_ date;   -- 0133: the day on which a decision taken after its own send window goes out
  words_ text;  -- 0133: the limit that holds buys back
  room_ text;   -- 0133: or that the size changes of this week may make room for them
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
    -- 0133 (R30-APP-1): no buy is promised that a limit holds back at this close already (`notify_send` keeps them: the reminder looks again)
    select k.open, l.words, l.room into more, words_, room_ from kaibot.plan_known(e.id) k cross join lateral (
      select string_agg(kaibot.limit_words(y.v, true), ' ') filter (where not y.v ? 'resize') as words, string_agg(kaibot.limit_words(y.v, true), '') filter (where y.v ? 'resize') as room
        from jsonb_array_elements(k.waits) y(v)) l;
    if words_ is not null then buys := more; end if;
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
      if e.ts >= c_at - interval '3 minutes' then  -- 0133 (R37-APP-2): caught up after its own window: the engine sends it once, at the next close
        late_ := d;
        while late_ < d + 14 and coalesce(kaibot.notify_close_at(late_) - interval '3 minutes' <= e.ts, true) loop late_ := late_ + 1; end loop;
      end if;
      title := case when late_ is null then 'Plan for ' || coalesce(kaibot.notify_when(s_at, tz), kaibot.notify_day(d))
                    else 'Late plan of ' || kaibot.notify_day(d) || coalesce(', for ' || kaibot.notify_when(kaibot.notify_close_at(late_) - interval '10 minutes', tz), '') end;
      body := concat_ws(', ',
                case when cardinality(sells) > 0 then 'sell ' || cardinality(sells) || ' (' || kaibot.notify_names(sells) || ')' end,
                case when cardinality(buys) > 0 then 'buy up to ' || cardinality(buys) || ' (' || kaibot.notify_names(buys) || ')' end);
      body := upper(left(body, 1)) || substr(body, 2) || coalesce(room_, '') || '.'
              || case when run_st = 'paused' and cardinality(buys) > 0 then ' Buying is paused: no buy goes out until you resume.' else '' end;
    end if;
    if words_ is not null and cardinality(sells) + cardinality(buys) = 0 then
      title := 'Plan for ' || kaibot.notify_day(d) || ': no buys as it stands';
      body := words_;
      if p->>'risk_off' = 'true' or words_ like 'Your rule paused buying%' then  -- 0138 (R51-WEB-1), 0139: a weak market and the rule's own pause hold back the buys, not the sizes of what it keeps (R16-ENGINE-1)
        body := body || case (select n.held from kaibot.notify_send n where n.strategy = rule and n.session = d)
                  when 0 then '' when 1 then ' It may still adjust the size of its stock at the close.'
                  else ' It may still adjust the sizes of its stocks at the close.' end;
      end if;
    elsif words_ is not null then
      body := body || ' ' || words_;
    end if;
    -- 0131 (R23-APP-1): told to sell everything (a new run begins with that too), or over: no buy of this plan goes out as it stands.
    -- What was asked and what holds while it waits, not what will be: a command can still be refused, and then the reminder names
    -- the orders (`notify_send` keeps them)
    select g.state into st from kaibot.notify_run_state(e.id) g;
    if st = 'over' and run_st in ('stopped', 'ended') then
      title := 'No orders on ' || kaibot.notify_day(d) || ': the run has ended';
      body := 'What its rule decided for that day is not sent.';
    elsif st = 'over' then
      title := 'Plan for ' || kaibot.notify_day(d) || ': no buys as it stands';
      body := case (select c.kind from kaibot.command c where c.applied_at is null and c.kind in ('flatten_and_stop', 'new_run') order by c.id limit 1)
                when 'new_run' then 'You asked for a new run: kaibo is to sell everything first.' else 'You asked kaibo to sell everything.' end
              || ' While that waits, this run buys nothing.';
    end if;
    if not kaibot.notify_said('plan', rule, d, e.id) then  -- 0124
      perform kaibot.notify_emit('plan:' || rule || ':' || d, 'plan', title, body, kaibot.notify_run_url('/activity', e.run_id),
                                 'plan-' || d, e.id, greatest(coalesce(c_at, t), e.ts) + interval '1 day', t);  -- 0133: of a late one, a day from then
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
    -- held back before sending ([[symbol, why]]): withheld buys and skipped targets; a sale only while its stock is halted
    for x in select * from jsonb_array_elements(
               (case when jsonb_typeof(p->'withheld') = 'array' then p->'withheld' else '[]'::jsonb end)
               || (case when jsonb_typeof(p->'skipped') = 'array' then p->'skipped' else '[]'::jsonb end)) loop
      continue when jsonb_typeof(x) <> 'array' or x->>0 is null;
      sym := x->>0;
      -- 0139 (R52-PHONE-1): a trim and the sale of a part are not in the decision's list of sales: the day's plan knows the side ([symbol, shares, target])
      sd := case when sym = any (coalesce(sells, '{}')) or x->>1 like 'held: %' or exists (
                select 1 from kaibot.event pe, jsonb_array_elements(case when jsonb_typeof(pe.payload->'targets') = 'array' then pe.payload->'targets' else '[]'::jsonb end) g
                 where pe.type = 'multi_day_plan' and pe.run_id = e.run_id and pe.payload->>'strategy' = p->>'strategy' and pe.payload->>'session' = p->>'session'
                   and pe.ts > e.ts - interval '1 day' and jsonb_typeof(g) = 'array' and g->>0 = sym and kaibot.notify_num(g->2) < kaibot.notify_num(g->1))
              then 'sell' else 'buy' end;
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

-- ---------- 2) an order's own text: 0136's body ----------
create or replace function kaibot.notify_order_text(o kaibot.notify_order, p_tz text, out title text, out body text)
language plpgsql stable security definer set search_path = '' as $$
declare
  avg_px numeric := case when o.filled > 0 then o.value / o.filled end;
  cost numeric;
  pnl numeric;
  got numeric; paid numeric; had numeric; was numeric;  -- 0135
  missing numeric := greatest(coalesce(o.ordered, o.filled) - o.filled, 0);
  why text;
  part boolean := o.side = 'sell' and coalesce(o.coids[1], '') ~ '-(half_stop|half_profit|third_profit)-'  -- 0139: the sale of a part of a holding
    and not exists (select 1 from kaibot.command c where c.applied_at is null and c.kind in ('flatten_and_stop', 'new_run'));  -- told to sell everything: the rest goes too
  verb text := case o.side when 'buy' then 'Bought' else 'Sold' end;
  noun text := case o.side when 'buy' then 'Buy' else 'Sale' end;
  at_ text := case when o.last_fill_ts is not null then kaibot.notify_when(o.last_fill_ts, p_tz) end;
begin
  if o.side = 'sell' and o.filled > 0 then  -- the book's average cost at the last close it held the shares
    select lp.avg_cost into cost from kaibot.ledger_position lp
     where lp.strategy = split_part(o.strategy, '#', 1) and lp.symbol = o.symbol and lp.session < o.session and lp.qty > 0
       and (o.run_id is null or lp.run_id = o.run_id)
     order by lp.session desc limit 1;
    -- 0135: shares bought earlier in this session count at what they cost, with those held at the last close; a holding of the same stock that
    -- ended before that close does not count then
    select sum(b.filled), sum(b.value) into got, paid from kaibot.notify_order b
     where b.strategy = o.strategy and b.session = o.session and b.symbol = o.symbol and b.side = 'buy' and b.filled > 0
       and b.last_fill_ts <= o.last_fill_ts;
    if got > 0 then
      select h.qty, h.avg_cost into had, was from kaibot.ledger_position h
       where (o.run_id is null or h.run_id = o.run_id) and h.strategy = split_part(o.strategy, '#', 1) and h.symbol = o.symbol and h.qty > 0
         and h.session = (select max(l.session) from kaibot.ledger_day l where (o.run_id is null or l.run_id = o.run_id) and l.session < o.session)
       order by h.run_id desc limit 1;  -- 0136: also for a fill that names no run
      cost := (coalesce(had * was, 0) + paid) / (coalesce(had, 0) + got);
    end if;
    pnl := case when cost is not null then round((avg_px - cost) * o.filled, 2) end;
  end if;
  why := case
    when o.held_back is not null and o.filled = 0 and o.coids = '{}' then 'held back before sending: ' || o.held_back
    when o.state = 'rejected' then 'the broker refused it' || coalesce(': ' || kaibot.notify_clip(regexp_replace(o.reason, '<[^>]*>', ' ', 'g'), 120), '')
    when o.state in ('expired', 'canceled', 'cancelled') or o.unfilled_seen then 'the order ' || o.state || ' at the close'
    else 'no fill was reported by the close' end;

  if o.purpose = 'stop' then
    title := 'Last-resort stop sold ' || kaibot.notify_qty(o.filled) || ' ' || o.symbol || ' at '
             || kaibot.notify_money(avg_px) || coalesce(' · ' || kaibot.notify_change(pnl), '');
    body := concat_ws(' · ', at_, kaibot.notify_money(o.value) || ' in total',
                      case when cost is not null then 'bought at ' || kaibot.notify_money(cost) || ' on average' end);
  elsif o.filled > 0 and missing = 0 then
    title := verb || ' ' || kaibot.notify_qty(o.filled) || ' ' || o.symbol || ' at ' || kaibot.notify_money(avg_px)
             || coalesce(' · ' || kaibot.notify_change(pnl), '');
    body := concat_ws(' · ', at_, kaibot.notify_money(o.value) || ' in total',
                      case when cost is not null then 'bought at ' || kaibot.notify_money(cost) || ' on average' end);
  elsif o.filled > 0 then
    title := verb || ' ' || kaibot.notify_qty(o.filled) || ' of ' || kaibot.notify_qty(o.ordered) || ' ' || o.symbol
             || ' at ' || kaibot.notify_money(avg_px) || coalesce(' · ' || kaibot.notify_change(pnl), '');
    body := kaibot.notify_qty(missing) || ' not filled: ' || why || '.'
            || case when part then ' The rest stays in the holding.' when o.side = 'sell' then ' The rest is sold at the next session.' else '' end
            || coalesce(' ' || at_, '');
  else
    title := noun || ' of ' || coalesce(kaibot.notify_qty(o.ordered) || ' ', '') || o.symbol || ' not '
             || case when o.held_back is not null and o.coids = '{}' then 'sent' else 'filled' end;
    body := upper(left(why, 1)) || substr(why, 2) || '.'
            || case when part and o.state is distinct from 'rejected' then ' kaibo judges the stock again after the close.' when o.side = 'sell' then ' kaibo tries again at the next session.' else '' end;
  end if;
end $$;

-- ---------- 3) what already holds a buy back in the evening: 0137's body ----------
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

-- ---------- 4) the sentence for it: 0137's body ----------
create or replace function kaibot.limit_words(x jsonb, p_now boolean) returns text
language sql immutable set search_path = '' as $$
  select case when x->>'why' = 'weak' then case when p_now then 'The market is weak: the rule buys nothing new.' else 'The market was weak: the rule bought nothing new.' end  -- 0137
    when x->>'why' = 'rule' then (x->>'text') || '.'  -- 0139
    when p_now and x ? 'resize' then ' as far as the size changes make room' when p_now then s.names || case when s.n = 1 then ' is' else ' are' end || ' not bought while ' || case x->>'why'
      when 'stocks' then 'stocks are ' || (x->>'pct') || '% of the pot and the limit is ' || (x->>'max') || '%.'
      when 'cash' then 'the cash is used up, apart from the reserve the rule keeps.'
      else case when s.n = 1 then 'its sector is' else 'their sector is' end || ' over the limit of ' || (x->>'max') || '%.' end
    else 'Not bought: ' || s.names || '. ' || case x->>'why'
      when 'stocks' then case when x ? 'pct' then 'Stocks were ' || (x->>'pct') || '% of the pot, the limit is ' || (x->>'max') || '%.' else 'The limit for money in stocks was reached.' end
      when 'cash' then 'The cash was used up, apart from the reserve the rule keeps.'
      when 'sector' then 'The limit for one sector was reached.'
      when 'places' then 'All places for stocks were taken.'
      when 'market' then 'The rule buys nothing while the market is weak.'
      when 'loss' then 'The limit for a loss overnight was reached.'
      when 'one' then 'The limit for one stock was reached.'
      when 'trade' then 'Too little is traded for an order of this size.'
      when 'data' then 'The price data was not complete.'
      else 'A limit of the rule left no room.' end end
    from (select kaibot.notify_names(array(select u.s from jsonb_array_elements_text(x->'symbols') with ordinality u(s, o) order by u.o)) as names, jsonb_array_length(x->'symbols') as n) s
$$;

-- ---------- 5) how many stocks a run may hold: 0127's body ----------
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
  return coalesce(case when own > 0 then own end, (select c.max_names from kaibot.notify_config c));  -- 0139: a Custom rule may hold more than the levels' 30
end $$;

-- ---------- 6) all places taken, said in the evening too: 0137's body ----------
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
    when p is null then coalesce(e.waits, (  -- 0139 (R54-WEB-2): nothing is sold and every place is taken, also by the version in force at the open of the orders' day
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

-- ---------- 7) the plan on Activity: 0133's body ----------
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
                          from jsonb_each_text(coalesce(dec.p->'sell', '{}'::jsonb)
                            -- 0139: what the rule's own lines (stop loss, take profit, longest hold) sell at that close, as the push says since 0127
                            || coalesce((select jsonb_object_agg(k.key, k.value) from kaibot.event pe
                                 cross join lateral jsonb_each_text(case when jsonb_typeof(pe.payload->'sell') = 'object' then pe.payload->'sell' else '{}'::jsonb end) k
                                where pe.run_id = p_run and pe.type = 'multi_day_price_exit' and pe.payload->>'strategy' = dec.rule
                                  and pe.payload->>'fill_session' = dec.p->>'fill_session' and pe.payload->>'session' is not distinct from dec.p->>'session'), '{}'::jsonb)) s), '[]'::jsonb),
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
        -- 0133: the buys that a limit left no room for; before the plan, what is known in the evening
        'limits', coalesce(kaibot.plan_limits(dec.id, plan.p, true), '[]'::jsonb),
        'note', case when plan.p is null then 'sized at 09:00 ET on the fill session' else plan.p->>'note' end
      ) as obj
      from (select distinct on (e.payload->>'strategy') e.payload->>'strategy' as rule, e.payload as p, e.id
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
