-- 0121 (backend-quant, 25 Dec 2026; audit loop, R1-DATABASE-1 to -5 and R2-OPS-2): level changes, late fills,
-- failed promotions, the order of two messages and the last-resort stop's state.
--
-- Status (applied or pending): docs/ops/migrations_pending.md.
-- After 0074, 0093, 0100, 0108 and 0111 (refused without them). Independent of 0120: it replaces nothing that 0120 replaces, so
-- the two may be applied in either order. Before the engine release that reads `after_new_run`, or after it.
--
-- What changes. Function bodies and one trigger condition; every signature and right stays.
-- 1) kb_profile_save. A level change for a new run that still waits carries `after_new_run`, that command's key, so that
--    the engine can refuse it when the new run is refused or fails (an older engine ignores it: today's behaviour). A save
--    queues the level whenever the profile's run is not at it and no such change waits, also when the settings are
--    unchanged: after a refused change, pressing again works. `level_change_queued` and `level_command` also speak of a
--    change that waits already, and of the one the same press queued before its answer was lost.
-- 2) kb_book_closed, kb_statement, kb_results, kb_results_orders, kb_tape and kb_multiday_plan take the day a fill was made
--    from the broker's own time (as kb_results_orders already did for its session), else from the event's time: a sale
--    filled at the close and booked later keeps its reason. The first three count it in the first session whose ledger row
--    was written at or after its event, so each fill is in exactly one month: the one whose cash it moved.
-- 3) command_promotion_refused. A side run whose promotion fails, or is refused for any reason, is active again, unless a
--    run of its profile was made since. Rows of the past are not touched.
-- 4) kb_notify_claim. The summary waits while the message naming the same trades (0120) is on its way to the same device,
--    and is not sent once that one arrived; if that one cannot be delivered, the summary goes. The same for an order's first
--    word and its update.
-- 5) kb_deadman_state. Each of the two cron jobs is judged by its own newest finished run (R2-OPS-2): a failing acting job is
--    no longer hidden by the alarm job's good run, and a run in progress is not "not ready".
-- No table, constraint or existing row changes. Outside 09:30-16:00 ET (it replaces the notifier's claim and a trigger on
-- kaibot.command). Changes no order, size, price or stop. Creates no trial.
--
-- Check after applying (read-only):
--   select prosrc like '%after_new_run%' from pg_proc where proname = 'kb_profile_save';                    -- true
--   select count(*) from pg_proc where prosrc like '%results_ts(%' and proname in ('kb_book_closed', 'kb_statement',
--     'kb_results', 'kb_results_orders', 'kb_tape', 'kb_multiday_plan');                                    -- 6
--   select count(*) from pg_proc where prosrc like '%l.ts >= e.ts%'
--     and proname in ('kb_book_closed', 'kb_statement', 'kb_results');                                       -- 3
--   select prosrc like '%act_status%' from pg_proc where proname = 'kb_deadman_state';                      -- true
--   select has_function_privilege('anon', 'public.kb_notify_claim(integer)', 'execute');                    -- false

begin;

-- #1519 (audit 6 B6-3): refuses to run over a database that already has a later migration, so re-running this
-- file can never put back older function bodies (docs/ops/migrations_pending.md, "Never").
do $kb_level$
declare lvl integer;
begin
  if to_regprocedure('public.kb_schema_level()') is not null then
    execute 'select public.kb_schema_level()' into lvl;
    if lvl > 121 then
      raise exception '0121 is older than this database (schema level %): an applied migration is never run again (#1519)', lvl;
    end if;
  end if;
end
$kb_level$;

set local lock_timeout = '5s';  -- the trigger locks kaibot.command: after 5 s the file fails, nothing changed; run it again

do $kb_need$
begin
  if to_regprocedure('kaibot.results_ts(text)') is null or to_regprocedure('kaibot.side_run_promotion_refused()') is null
     or to_regclass('kaibot.notify_delivery') is null or to_regprocedure('public.kb_deadman_state()') is null then
    raise exception '0121 needs 0074, 0093, 0100, 0108 and 0111: apply them first';
  end if;
end
$kb_need$;

-- ---------- R1-DATABASE-1 and -2: a level change is for one run, and is queued while the run is not at it ----------
-- 0111's kb_profile_save; the early answers and the queued level change differ
create or replace function public.kb_profile_save(p_id bigint, p_kind text, p_name text, p_settings jsonb, p_idem text,
                                                  p_base_version integer default null, p_confirm text default null)
returns jsonb
language plpgsql security definer set search_path = '' as $$
declare
  uid uuid := (select auth.uid());
  p kaibot.run_profile;
  prev kaibot.run_profile_version;
  nm text := btrim(coalesce(p_name, ''));
  s jsonb;
  off text[];
  prev_off text[];
  prev_eff jsonb;
  eff jsonb;
  ver int;
  changed boolean := false;
  renamed boolean := false;
  run_id bigint;
  nxt kaibot.command;   -- 0121: the newest new run that waits
  has text;             -- the level the run has, or gets from a change that waits
  want text;
  lvl_key text;         -- the key of the level change that is on its way for the run, null: none
  named jsonb;
  f record;
begin
  if not kaibot.is_owner() then raise exception 'not authorised' using errcode = '42501'; end if;
  if p_idem is null or length(p_idem) < 8 or length(p_idem) > 100 then
    perform kaibot.run_profile_bad('idem', 'idempotency key required');
  end if;
  -- the same click again: answer what it saved
  -- 0121: with the level change it queued, so that an answer that was lost is not read as "nothing was sent"
  select c.idempotency_key into lvl_key from kaibot.command c
   where c.idempotency_key = 'profile:' || p_idem and c.kind = 'set_level';
  select v.* into prev from kaibot.run_profile_version v join kaibot.run_profile rp on rp.id = v.profile_id
   where v.idem = p_idem and rp.owner = uid;
  if prev.profile_id is not null then
    return kaibot.run_profile_json(prev.profile_id)
      || jsonb_build_object('saved', false, 'level_change_queued', lvl_key is not null)
      || case when lvl_key is not null then jsonb_build_object('level_command', lvl_key) else '{}'::jsonb end;
  end if;
  if length(nm) < 1 or length(nm) > 40 then perform kaibot.run_profile_bad('name', 'a name of 1 to 40 characters'); end if;
  s := kaibot.run_profile_check(p_kind, p_settings, uid);
  off := kaibot.run_profile_nets_off(p_kind, s);
  if cardinality(off) > 0 and lower(btrim(coalesce(p_confirm, ''))) <> 'turn off' then
    raise exception 'type "turn off" to save with a safety net off' using errcode = 'KB428',
      hint = array_to_string(off, ',');
  end if;
  if exists (select 1 from kaibot.run_profile o where o.owner = uid and o.archived_at is null
              and lower(o.name) = lower(nm) and o.id is distinct from p_id) then
    raise exception 'another profile has this name' using errcode = '23505', hint = 'name';
  end if;

  if p_id is null then
    if (select count(*) from kaibot.run_profile o where o.owner = uid and o.archived_at is null) >= 20 then
      raise exception 'at most 20 profiles' using errcode = '54000';
    end if;
    insert into kaibot.run_profile (owner, kind, name) values (uid, p_kind, nm) returning * into p;
    prev_eff := kaibot.run_profile_effective(p_kind, '{}'::jsonb);
    ver := 1;
    changed := true;
  else
    select * into p from kaibot.run_profile where id = p_id and owner = uid and archived_at is null for update;
    if p.id is null then raise exception 'no such profile' using errcode = 'P0002'; end if;
    if p.kind <> p_kind then
      raise exception 'the kind of a profile never changes: save a new profile' using errcode = '55000';
    end if;
    prev := kaibot.run_profile_latest(p.id);
    if p_base_version is not null and p_base_version <> prev.version then
      raise exception 'the profile changed since you read it; read it again' using errcode = 'KB409',
        hint = prev.version::text;
    end if;
    prev_eff := kaibot.run_profile_effective(p.kind, prev.settings);
    ver := prev.version + 1;
    -- audit 8, E8-4: nor is the filter switched off under a run of this profile (or one waiting to start) before it
    if kaibot.run_profile_active_run(p.id) is not null or exists (select 1 from kaibot.command c
         where c.kind = 'new_run' and c.applied_at is null and c.payload->>'profile_id' = p.id::text) then
      perform kaibot.run_profile_filter_gate(p.kind, s);
    end if;
    changed := prev.settings <> s;
    if p.name <> nm then
      update kaibot.run_profile set name = nm, updated_at = now() where id = p.id returning * into p;
      renamed := true;
    end if;
  end if;

  eff := kaibot.run_profile_effective(p.kind, s);
  if changed then  -- 0121: unchanged settings make no version, but the run may still not be at their level
    insert into kaibot.run_profile_version (profile_id, version, settings, nets_off, idem)
      values (p.id, ver, s, off, p_idem);
    update kaibot.run_profile set updated_at = now() where id = p.id;
    insert into kaibot.run_profile_event (profile_id, version, type, detail)
      values (p.id, ver, 'profile_saved', jsonb_build_object('name', p.name, 'before', case when ver = 1 then null else prev.settings end,
                                                             'after', s));
    prev_off := case when ver = 1 then '{}'::text[] else prev.nets_off end;
    for f in select fl.key from kaibot.run_profile_field fl where fl.is_net order by fl.ord loop
      if f.key = any(off) and not (f.key = any(prev_off)) then
        insert into kaibot.run_profile_event (profile_id, version, type, detail)
          values (p.id, ver, 'safety_net_off', jsonb_build_object('key', f.key, 'before', prev_eff->f.key, 'after', eff->f.key));
      elsif f.key = any(prev_off) and not (f.key = any(off)) then
        insert into kaibot.run_profile_event (profile_id, version, type, detail)
          values (p.id, ver, 'safety_net_on', jsonb_build_object('key', f.key, 'before', prev_eff->f.key, 'after', eff->f.key));
      end if;
    end loop;
  end if;

  -- the profile's run changes level through the existing command (next session)
  run_id := kaibot.run_profile_active_run(p.id);
  want := eff->>'level';
  -- audit 8 round 4: while a new run waits (the old book is being sold), the engine keeps every later command behind it,
  -- so a level change queued now reaches THAT run. It is for that run when the newest waiting new run is this profile's
  -- own (its command froze the level before this save), and never when it is another's.
  select * into nxt from kaibot.command c where c.kind = 'new_run' and c.applied_at is null order by c.id desc limit 1;
  if nxt.id is not null and nxt.payload->>'profile_id' = p.id::text then
    -- 0121: it names that new run by its key: refused or failed, the engine refuses this change too, else it would land
    -- on the run that then goes on. An older engine ignores the key
    named := jsonb_build_object('after_new_run', nxt.idempotency_key);
    has := nxt.payload->>'level';
  elsif run_id is not null then
    -- 0111: otherwise the change is for the active run and names it, so that the engine refuses it when another run is
    -- current by then. Another profile's waiting new run may itself be refused: today's run then goes on, with the change.
    named := jsonb_build_object('expected_run', run_id);
    has := (select g.level from kaibot.segment g where g.run_id = kaibot.run_profile_active_run(p.id)
             order by g.from_session desc, g.id desc limit 1);
  end if;
  if named is not null and want is not null then
    -- 0121: the wanted level against the one the run has (or, unknown, the one saved before), not only against the
    -- version before: after a refused change the profile has the new level already and the run has not
    has := coalesce(has, prev_eff->>'level');
    select c.idempotency_key, c.payload->>'level' as level into f from kaibot.command c
     where c.kind = 'set_level' and c.applied_at is null
       and (c.payload @> named or (not c.payload ? 'expected_run' and not c.payload ? 'after_new_run'
                                   and (named ? 'after_new_run') = (c.id > coalesce(nxt.id, c.id))))
     order by c.id desc limit 1;
    if found then
      lvl_key := f.idempotency_key;
      has := f.level;
    end if;
    if has is distinct from want then
      lvl_key := 'profile:' || p_idem;
      insert into kaibot.command (idempotency_key, kind, payload)
        values (lvl_key, 'set_level', jsonb_build_object('level', want) || named)
        on conflict (idempotency_key) do nothing;
    end if;
  end if;
  return kaibot.run_profile_json(p.id)
    || jsonb_build_object('saved', changed or renamed, 'level_change_queued', lvl_key is not null)
    || case when lvl_key is not null then jsonb_build_object('level_command', lvl_key) else '{}'::jsonb end;
end $$;

-- ---------- R1-DATABASE-3: a fill belongs to the day it was made, not the day it was booked ----------
-- Each body is the newest one; only the day of a fill differs. The day it was made (shown, and what finds a sale's reason)
-- is the broker's own (0100's kaibot.results_ts, else the event's time). The day it counts in is the first session whose
-- ledger row was written at or after the fill's event: that close is the first whose cash and shares hold it, also when the
-- engine booked it after midnight, a session later, or after the session was closed without it. A fill no close holds yet is
-- in no month and no result; the closed list takes it for the session that is open.
create or replace function public.kb_book_closed(p_run bigint, p_limit int default 50) returns jsonb
language plpgsql stable security definer set search_path = '' as $$
declare v_open date := (select max(d.session) + 1 from kaibot.ledger_day d where d.run_id = p_run);  -- 0121: not closed yet
begin
  if not kaibot.is_owner() then raise exception 'not authorised' using errcode = '42501'; end if;
  return coalesce((select jsonb_agg(c.obj order by c.closed_session desc, c.rule, c.symbol) from (
    select h.rule, h.symbol, h.closed_session, jsonb_build_object(
        'rule', h.rule, 'symbol', h.symbol, 'opened_session', h.opened_session, 'closed_session', h.closed_session,
        'qty', coalesce(h.qty, x.sold_qty), 'avg_cost', h.avg_cost, 'exit_px', x.px,
        'pnl_usd', case when x.px is null or h.avg_cost is null or coalesce(h.qty, x.sold_qty) is null then null
                        else round((x.px - h.avg_cost) * coalesce(h.qty, x.sold_qty), 2) end,
        'dividends', h.dividends,
        'days_held', case when h.opened_session is null then null else h.closed_session - h.opened_session end,
        'reason', coalesce(
          x.fill_reason,
          (select e.payload->'sell'->>h.symbol from kaibot.event e where e.run_id = p_run
             and e.type = 'multi_day_decision' and e.payload->>'strategy' = h.rule
             and e.payload->>'fill_session' = coalesce(x.fill_day, h.closed_session)::text order by e.id desc limit 1),
          x.flatten)) as obj
    from (
      select last.strategy as rule, last.symbol, last.opened_session,
             case when last.qty > 0 then last.qty else held.qty end as qty,
             case when last.qty > 0 then last.avg_cost else coalesce(held.avg_cost, nullif(last.avg_cost, 0)) end as avg_cost,
             greatest(last.dividends, coalesce(held.dividends, 0)) as dividends,
             -- the last close at which the holding still had shares (null: bought and sold within one session)
             case when last.qty > 0 then last.session else held.session end as held_session,
             case when last.qty > 0
               then (select min(d.session) from kaibot.ledger_day d where d.run_id = p_run and d.session > last.session)
               else last.session end as closed_session
      from (select distinct on (p.strategy, p.symbol, p.opened_session) p.*
            from kaibot.ledger_position p where p.run_id = p_run
            order by p.strategy, p.symbol, p.opened_session, p.session desc) last
      left join lateral (
        select p.qty, p.avg_cost, p.dividends, p.session from kaibot.ledger_position p
        where p.run_id = p_run and p.strategy = last.strategy and p.symbol = last.symbol
          and p.opened_session is not distinct from last.opened_session and p.session < last.session and p.qty > 0
        order by p.session desc limit 1) held on not (last.qty > 0)
      where not exists (select 1 from kaibot.ledger_position n where n.run_id = p_run
                          and n.strategy = last.strategy and n.symbol = last.symbol
                          and n.opened_session is not distinct from last.opened_session
                          and n.session > last.session)
    ) h
    left join lateral (
      select sum(f.qty * f.px) / nullif(sum(f.qty), 0) as px, sum(f.qty) filter (where f.counted) as sold_qty,
             max(f.flatten) as flatten, max(f.day) as fill_day,
             (array_agg(f.reason order by f.ts) filter (where f.reason is not null))[1] as fill_reason
      from (
        select e.ts, b.day, (e.payload->>'qty')::numeric as qty, (e.payload->>'px')::numeric as px, null::text as flatten, true as counted,
          coalesce(nullif(coalesce(e.payload->>'exit_reason', e.payload->>'reason'), ''),
            case when e.payload->>'coid' like 'kbdm-%' or e.payload->>'coid' like 'kbwd-%' then 'failsafe_stop' end,
            case when coalesce(nullif(e.payload->>'purpose', ''),
                   (string_to_array(e.payload->>'coid', '-'))[cardinality(string_to_array(e.payload->>'coid', '-')) - 1])
                 in ('stop', 'flatten')
              then coalesce(nullif(e.payload->>'purpose', ''),
                   (string_to_array(e.payload->>'coid', '-'))[cardinality(string_to_array(e.payload->>'coid', '-')) - 1]) end) as reason
        from kaibot.event e
          cross join lateral (select (coalesce(kaibot.results_ts(e.payload->>'ts'), e.ts) at time zone 'America/New_York')::date as day) t
          cross join lateral (select t.day, coalesce((select min(l.session) from kaibot.ledger_day l where l.run_id = p_run and l.ts >= e.ts),
                                                     greatest(t.day, v_open)) as booked) b
        where e.run_id = p_run and e.type = 'multi_day_fill' and e.payload->>'side' = 'sell'
          and e.payload->>'strategy' = h.rule and e.payload->>'symbol' = h.symbol
          and jsonb_typeof(e.payload->'qty') = 'number' and jsonb_typeof(e.payload->'px') = 'number'
          and b.booked <= h.closed_session
          and b.booked > coalesce(h.held_session, h.opened_session - 1, h.closed_session - 1)
        union all
        -- 0067: a sale the watchdog (or a fail-safe) made, booked to this rule's sleeve (payload sleeves {rule: shares})
        select e.ts, b.day, (e.payload->'sleeves'->>h.rule)::numeric, (e.payload->>'px')::numeric, null::text, true, 'watchdog_close'
        from kaibot.event e
          cross join lateral (select (coalesce(kaibot.results_ts(e.payload->>'ts'), e.ts) at time zone 'America/New_York')::date as day) t
          cross join lateral (select t.day, coalesce((select min(l.session) from kaibot.ledger_day l where l.run_id = p_run and l.ts >= e.ts),
                                                     greatest(t.day, v_open)) as booked) b
        where e.run_id = p_run and e.type = 'watchdog_close_booked' and e.payload->>'symbol' = h.symbol
          and jsonb_typeof(e.payload->'sleeves') = 'object' and jsonb_typeof(e.payload->'sleeves'->h.rule) = 'number'
          and jsonb_typeof(e.payload->'px') = 'number'
          and b.booked <= h.closed_session
          and b.booked > coalesce(h.held_session, h.opened_session - 1, h.closed_session - 1)
          and not exists (select 1 from kaibot.event m where m.run_id = p_run and m.type = 'multi_day_fill'
                            and m.payload->>'coid' = e.payload->>'client_order_id')
        union all
        select e.ts, null::date, h.qty, (e.payload->>'px')::numeric, e.payload->>'reason', false, null::text
        from kaibot.event e where e.run_id = p_run and e.type = 'multi_day_sold'
          and e.payload->'keys' ? (h.rule || '|' || h.symbol)
          and (e.ts at time zone 'America/New_York')::date = h.closed_session) f
      where f.qty > 0 and f.px > 0
    ) x on true
    where h.closed_session is not null
    order by h.closed_session desc, h.rule, h.symbol
    limit greatest(coalesce(p_limit, 50), 0)
  ) c), '[]'::jsonb);
end $$;

create or replace function public.kb_statement(p_run bigint, p_month date default null) returns jsonb
language plpgsql stable security definer set search_path = '' as $$
declare
  v_amount numeric; v_today date := (now() at time zone 'America/New_York')::date;
  v_from date; v_to date; v_first date; v_last date; v_prev date;
  v_start numeric; v_end numeric; v_cash0 numeric; v_cash1 numeric; v_out jsonb;
begin
  if not kaibot.is_owner() then raise exception 'not authorised' using errcode = '42501'; end if;
  select r.amount_usd into v_amount from kaibot.run r where r.id = p_run;
  if v_amount is null then return null; end if;
  v_from := date_trunc('month', coalesce(p_month, v_today))::date;
  v_to := (v_from + interval '1 month' - interval '1 day')::date;
  select min(d.session), max(d.session) into v_first, v_last from kaibot.ledger_day d
   where d.run_id = p_run and d.session between v_from and v_to;
  v_out := jsonb_build_object('run_id', p_run, 'month', to_char(v_from, 'YYYY-MM'), 'from', v_from, 'to', v_to,
    'closed', v_to < v_today,
    'months', coalesce((select jsonb_agg(m.m order by m.m desc) from (
        select distinct to_char(d.session, 'YYYY-MM') as m from kaibot.ledger_day d where d.run_id = p_run) m), '[]'::jsonb));
  if v_first is null then
    return v_out || jsonb_build_object('sessions', 0, 'first', null, 'last', null, 'start_usd', null, 'end_usd', null,
      'fills', '[]'::jsonb, 'corporate_actions', '[]'::jsonb, 'breaks', '[]'::jsonb, 'check', null, 'cash_check', null);
  end if;
  select max(d.session) into v_prev from kaibot.ledger_day d where d.run_id = p_run and d.session < v_first;
  -- the value at the start of the month: the previous close of the run, else the first session's start (the pot)
  v_start := coalesce((select d.close_equity_venue from kaibot.ledger_day d where d.run_id = p_run and d.session = v_prev),
                      (select d.start_equity from kaibot.ledger_day d where d.run_id = p_run and d.session = v_first));
  v_cash0 := coalesce((select d.cash from kaibot.ledger_day d where d.run_id = p_run and d.session = v_prev), v_start);
  select d.close_equity_venue, d.cash into v_end, v_cash1 from kaibot.ledger_day d where d.run_id = p_run and d.session = v_last;

  with fills as (
    -- the multi-day rule's fills (engine events, one per fill; 0050 / 0056)
    select e.ts, (coalesce(kaibot.results_ts(e.payload->>'ts'), e.ts) at time zone 'America/New_York')::date as session, e.payload->>'strategy' as rule,
           e.payload->>'symbol' as symbol, e.payload->>'side' as side, (e.payload->>'qty')::numeric as qty,
           (e.payload->>'px')::numeric as px,
           case when jsonb_typeof(e.payload->'fees') = 'number' then (e.payload->>'fees')::numeric else 0 end as fees,
           left(e.payload->>'coid', 80) as order_id,
           case when jsonb_typeof(e.payload->'ts') = 'string' then left(e.payload->>'ts', 40) end as filled_at,
           nullif(coalesce(e.payload->>'exit_reason', e.payload->>'reason', e.payload->>'purpose'), '') as reason
      from kaibot.event e
     where e.run_id = p_run and e.type = 'multi_day_fill' and e.payload->>'side' in ('buy', 'sell')
       and jsonb_typeof(e.payload->'qty') = 'number' and jsonb_typeof(e.payload->'px') = 'number'
       and (e.payload->>'qty')::numeric > 0 and (e.payload->>'px')::numeric > 0
       and coalesce(e.payload->>'symbol', '') <> ''
       and (select min(l.session) from kaibot.ledger_day l where l.run_id = p_run and l.ts >= e.ts) between v_first and v_last
    union all
    -- a watchdog sale booked to the rule's sleeves that no fill event carries (0056 / 0067)
    select e.ts, (coalesce(kaibot.results_ts(e.payload->>'ts'), e.ts) at time zone 'America/New_York')::date, s.key, e.payload->>'symbol', 'sell', s.value::text::numeric,
           (e.payload->>'px')::numeric,
           case when jsonb_typeof(e.payload->'fees') = 'number' then (e.payload->>'fees')::numeric else 0 end,
           left(e.payload->>'client_order_id', 80),
           case when jsonb_typeof(e.payload->'ts') = 'string' then left(e.payload->>'ts', 40) end, 'watchdog_close'
      from kaibot.event e, jsonb_each(case when jsonb_typeof(e.payload->'sleeves') = 'object'
                                           then e.payload->'sleeves' else '{}'::jsonb end) s
     where e.run_id = p_run and e.type = 'watchdog_close_booked' and jsonb_typeof(s.value) = 'number'
       and s.value::text::numeric > 0 and jsonb_typeof(e.payload->'px') = 'number' and (e.payload->>'px')::numeric > 0
       and coalesce(e.payload->>'symbol', '') <> ''
       and (select min(l.session) from kaibot.ledger_day l where l.run_id = p_run and l.ts >= e.ts) between v_first and v_last
       and not exists (select 1 from kaibot.event m where m.run_id = p_run and m.type = 'multi_day_fill'
                         and m.payload->>'coid' = e.payload->>'client_order_id')
    union all
    -- the retired intraday path's fills (kaibot.fill), for runs that had them
    select f.ts, (f.ts at time zone 'America/New_York')::date, s.strategy, s.symbol, f.side, f.qty, f.venue_px,
           coalesce(f.fees, 0), left(o.client_order_id, 80), null, case when f.side = 'sell' then t.exit_reason end
      from kaibot.fill f join kaibot."order" o on o.id = f.order_id
      join kaibot.signal s on s.id = o.signal_id
      left join kaibot.trade t on t.signal_id = s.id
     where s.run_id = p_run and f.side in ('buy', 'sell') and f.qty > 0
       and (f.ts at time zone 'America/New_York')::date between v_from and v_last
  ), days as (
    select d.session, d.start_equity, d.close_equity_venue as close_eq, d.realized_venue, d.dividends,
           lag(d.close_equity_venue, 1, v_start) over w as prev_close,
           1 + coalesce(r.spy_ret, 0) as f_spy,
           1 + coalesce(lag(d.gross, 1, coalesce(pg.gross, 0)) over w, 0)::numeric * coalesce(r.spy_ret, 0) as f_same
      from kaibot.ledger_day d
      left join kaibot.daily_result r on r.run_id = d.run_id and r.session = d.session
      left join kaibot.ledger_day pg on pg.run_id = d.run_id and pg.session = v_prev
     where d.run_id = p_run and d.session between v_first and v_last
    window w as (order by d.session)
  ), tot as (
    select count(*) as n, sum(d.close_eq - d.start_equity) as pnl, sum(d.realized_venue) as realized,
           sum(d.dividends) as dividends, sum(d.start_equity - d.prev_close) as breaks,
           exp(sum(ln(d.f_spy)) filter (where d.f_spy > 0)) - 1 as spy, exp(sum(ln(d.f_same)) filter (where d.f_same > 0)) - 1 as same
      from days d
  ), ft as (
    select coalesce(sum(f.qty * f.px) filter (where f.side = 'buy'), 0) as buys,
           coalesce(sum(f.qty * f.px) filter (where f.side = 'sell'), 0) as sells,
           coalesce(sum(f.fees), 0) as fees, count(*) as n
      from fills f
  )
  select v_out || jsonb_build_object(
    'sessions', t.n, 'first', v_first, 'last', v_last,
    'start_usd', round(v_start, 2), 'end_usd', round(v_end, 2),
    'deposits_usd', 0, 'withdrawals_usd', 0,
    'flows_note', 'A paper pot has no deposits or withdrawals.',
    'pnl_usd', round(t.pnl, 2), 'realized_usd', round(t.realized, 2), 'dividends_usd', round(t.dividends, 2),
    'held_change_usd', round(t.pnl - t.realized - t.dividends, 2),
    'fees_usd', round(ft.fees, 2), 'bought_usd', round(ft.buys, 2), 'sold_usd', round(ft.sells, 2),
    'spy_ret', round(t.spy, 6), 'same_spy_ret', round(t.same, 6), 'same_spy_usd', round(v_start * t.same, 2),
    -- start + deposits - withdrawals + P&L = end; a difference is the sum of `breaks`
    'check', jsonb_build_object('reconciles', round(v_end - (v_start + t.pnl), 2) = 0,
                                'diff_usd', round(v_end - (v_start + t.pnl), 2)),
    'breaks', coalesce((select jsonb_agg(jsonb_build_object('session', d.session, 'start_usd', d.start_equity,
                          'previous_close_usd', round(d.prev_close, 2), 'diff_usd', round(d.start_equity - d.prev_close, 2))
                          order by d.session)
                        from days d where round(d.start_equity - d.prev_close, 2) <> 0), '[]'::jsonb),
    -- the cash moves by the fills and the dividends; the rest is the venue's own (fees it charges, rounding)
    'cash_check', jsonb_build_object('start_usd', round(v_cash0, 2), 'end_usd', round(v_cash1, 2),
                                     'expected_end_usd', round(v_cash0 + ft.sells - ft.buys - ft.fees + t.dividends, 2),
                                     'diff_usd', round(v_cash1 - (v_cash0 + ft.sells - ft.buys - ft.fees + t.dividends), 2)),
    'fills', coalesce((select jsonb_agg(jsonb_build_object('ts', f.ts, 'filled_at', f.filled_at, 'session', f.session,
                         'rule', f.rule, 'symbol', f.symbol, 'side', f.side, 'qty', f.qty, 'px', f.px,
                         'value_usd', round(f.qty * f.px, 2), 'fees_usd', round(f.fees, 2), 'order_id', f.order_id,
                         'reason', f.reason) order by f.ts, f.symbol)
                       from fills f), '[]'::jsonb),
    'corporate_actions', coalesce((select jsonb_agg(jsonb_build_object('ts', e.ts,
                         'session', (e.ts at time zone 'America/New_York')::date, 'type', e.type,
                         'symbol', left(coalesce(e.payload->>'symbol', e.payload->>'parent'), 12),
                         'detail', left(coalesce(e.payload->>'note', e.payload->>'kind', e.payload->>'ratio',
                                                 e.payload->>'amount', ''), 300)) order by e.ts)
                       from kaibot.event e
                      where e.run_id = p_run
                        and e.type in ('dividend_booked', 'split_booked', 'spin_off_adopted', 'symbol_change_adopted',
                                       'corporate_action_not_adopted', 'multi_day_ca_skip', 'multi_day_ca_unread')
                        and (e.ts at time zone 'America/New_York')::date between v_from and v_last), '[]'::jsonb))
  into v_out from tot t, ft;
  return v_out;
end $$;

create or replace function public.kb_results(p_run bigint, p_from date default null, p_to date default null)
returns jsonb
language plpgsql stable security definer set search_path = '' as $$
declare
  v_amount numeric; v_level text; v_first date; v_last date; v_prev date; v_run_last date;
  v_start numeric; v_end numeric; v_stocks jsonb; v_weeks jsonb; v_total jsonb; v_sum numeric;
begin
  if not kaibot.is_owner() then raise exception 'not authorised' using errcode = '42501'; end if;
  select r.amount_usd, r.level into v_amount, v_level from kaibot.run r where r.id = p_run;
  if v_amount is null then return null; end if;
  select max(d.session) into v_run_last from kaibot.ledger_day d where d.run_id = p_run;
  select min(d.session), max(d.session) into v_first, v_last from kaibot.ledger_day d
   where d.run_id = p_run and (p_from is null or d.session >= p_from) and (p_to is null or d.session <= p_to);
  if v_first is null then
    return jsonb_build_object('run_id', p_run, 'from', null, 'to', null, 'sessions', 0, 'level', v_level,
      'limits', (select l from jsonb_array_elements(kaibot.book_level_limits()) l where l->>'level' = v_level),
      'total', null, 'weeks', '[]'::jsonb, 'stocks', '[]'::jsonb);
  end if;
  -- the close before the range (null: the range starts with the run, whose start is the pot)
  select max(d.session) into v_prev from kaibot.ledger_day d where d.run_id = p_run and d.session < v_first;
  v_start := coalesce((select d.close_equity_venue from kaibot.ledger_day d where d.run_id = p_run and d.session = v_prev),
                      v_amount);
  v_end := (select d.close_equity_venue from kaibot.ledger_day d where d.run_id = p_run and d.session = v_last);

  -- every order of the run in the range: the multi-day fills grouped by order (client order id), and the watchdog's
  -- sales booked to a sleeve that no fill event carries (as 0067)
  with ord as (
    select coalesce(e.payload->>'coid', 'event-' || e.id) as oid, e.payload->>'strategy' as rule,
           e.payload->>'symbol' as symbol, e.payload->>'side' as side,
           (coalesce(kaibot.results_ts(e.payload->>'ts'), e.ts) at time zone 'America/New_York')::date as session,
           (select min(l.session) from kaibot.ledger_day l where l.run_id = p_run and l.ts >= e.ts) as booked,
           sum((e.payload->>'qty')::numeric) as qty,
           sum((e.payload->>'qty')::numeric * (e.payload->>'px')::numeric) / sum((e.payload->>'qty')::numeric) as px,
           (array_agg(coalesce(nullif(coalesce(e.payload->>'exit_reason', e.payload->>'reason'), ''),
              case when e.payload->>'coid' like 'kbdm-%' or e.payload->>'coid' like 'kbwd-%' then 'failsafe_stop' end,
              case when coalesce(nullif(e.payload->>'purpose', ''),
                     (string_to_array(e.payload->>'coid', '-'))[cardinality(string_to_array(e.payload->>'coid', '-')) - 1])
                   in ('stop', 'flatten')
                then coalesce(nullif(e.payload->>'purpose', ''),
                     (string_to_array(e.payload->>'coid', '-'))[cardinality(string_to_array(e.payload->>'coid', '-')) - 1]) end)
             order by e.ts))[1] as fill_reason
      from kaibot.event e
     where e.run_id = p_run and e.type = 'multi_day_fill' and e.payload->>'side' in ('buy', 'sell')
       and jsonb_typeof(e.payload->'qty') = 'number' and jsonb_typeof(e.payload->'px') = 'number'
       and (e.payload->>'qty')::numeric > 0 and (e.payload->>'px')::numeric > 0
       and coalesce(e.payload->>'strategy', '') <> '' and coalesce(e.payload->>'symbol', '') <> ''
       and (select min(l.session) from kaibot.ledger_day l where l.run_id = p_run and l.ts >= e.ts) between v_first and v_last
     group by 1, 2, 3, 4, 5, 6
    union all
    select (e.payload->>'client_order_id') || '|' || s.key, s.key, e.payload->>'symbol', 'sell',
           (coalesce(kaibot.results_ts(e.payload->>'ts'), e.ts) at time zone 'America/New_York')::date,
           (select min(l.session) from kaibot.ledger_day l where l.run_id = p_run and l.ts >= e.ts), s.value::text::numeric, (e.payload->>'px')::numeric,
           'watchdog_close'
      from kaibot.event e, jsonb_each(case when jsonb_typeof(e.payload->'sleeves') = 'object'
                                           then e.payload->'sleeves' else '{}'::jsonb end) s
     where e.run_id = p_run and e.type = 'watchdog_close_booked' and jsonb_typeof(s.value) = 'number'
       and s.value::text::numeric > 0 and jsonb_typeof(e.payload->'px') = 'number' and (e.payload->>'px')::numeric > 0
       and coalesce(e.payload->>'symbol', '') <> ''
       and (select min(l.session) from kaibot.ledger_day l where l.run_id = p_run and l.ts >= e.ts) between v_first and v_last
       and not exists (select 1 from kaibot.event m where m.run_id = p_run and m.type = 'multi_day_fill'
                         and m.payload->>'coid' = e.payload->>'client_order_id')
  ), ordx as (
    select o.*,
      held.avg_cost,
      case when o.side = 'sell' and held.avg_cost is not null then round((o.px - held.avg_cost) * o.qty, 2) end as pnl_usd,
      case when o.side = 'sell' then not exists (
        select 1 from kaibot.ledger_position p where p.run_id = p_run and p.strategy = o.rule and p.symbol = o.symbol
           and p.session = o.booked and p.qty > 0) end as closed,
      case when o.side = 'sell' then coalesce(o.fill_reason,
        (select d.payload->'sell'->>o.symbol from kaibot.event d where d.run_id = p_run
            and d.type = 'multi_day_decision' and d.payload->>'strategy' = o.rule
            and d.payload->>'fill_session' = o.session::text order by d.id desc limit 1)) end as reason
    from ord o
    left join lateral (
      select p.avg_cost from kaibot.ledger_position p
       where p.run_id = p_run and p.strategy = o.rule and p.symbol = o.symbol and p.session < o.booked and p.qty > 0
       order by p.session desc limit 1) held on o.side = 'sell'
  ), days as (
    select x.* from (
      select d.session, d.close_equity_venue as eq, d.close_equity as eq_rep,
        lag(d.close_equity_venue, 1, v_amount) over w as prev_eq,
        1 + coalesce(r.spy_ret, 0) as f_spy,
        1 + coalesce(lag(d.gross, 1, 0) over w, 0)::numeric * coalesce(r.spy_ret, 0) as f_same,
        greatest(v_amount, max(d.close_equity_venue) over (w rows between unbounded preceding and current row)) as peak
      from kaibot.ledger_day d
      left join kaibot.daily_result r on r.run_id = d.run_id and r.session = d.session
      where d.run_id = p_run
      window w as (order by d.session)) x
    where x.session between v_first and v_last
  ), wk as (
    select date_trunc('week', d.session)::date as week_of, min(d.session) as d_from, max(d.session) as d_to,
      count(*) as sessions,
      (array_agg(d.prev_eq order by d.session))[1] as start_eq,
      (array_agg(d.eq order by d.session desc))[1] as end_eq,
      (array_agg(d.eq_rep order by d.session desc))[1] as end_eq_rep,
      exp(sum(ln(d.f_spy))) - 1 as spy_ret, exp(sum(ln(d.f_same))) - 1 as same_ret,
      max(case when d.peak > 0 then (d.peak - d.eq) / d.peak * 100 else 0 end) as below
    from days d where d.f_spy > 0 and d.f_same > 0 group by 1
  )
  select
    coalesce(jsonb_agg(jsonb_build_object(
      'week_of', w.week_of, 'from', w.d_from, 'to', w.d_to, 'sessions', w.sessions,
      'so_far', w.d_to = v_run_last and extract(isodow from w.d_to) < 5,
      'start_equity', w.start_eq, 'end_equity', w.end_eq, 'end_equity_reported', w.end_eq_rep,
      'pot_usd', round(w.end_eq - w.start_eq, 2),
      'pot_ret', case when w.start_eq > 0 then round(w.end_eq / w.start_eq - 1, 6) end,
      'spy_ret', round(w.spy_ret, 6), 'same_spy_ret', round(w.same_ret, 6),
      'same_spy_usd', round(w.start_eq * w.same_ret, 2),
      'max_below_peak_pct', round(greatest(w.below, 0), 2),
      'sold', (select count(*) from ordx o where o.side = 'sell' and o.booked between w.week_of and w.week_of + 6),
      'bought', (select count(*) from ordx o where o.side = 'buy' and o.booked between w.week_of and w.week_of + 6),
      'sales', coalesce((select jsonb_agg(jsonb_build_object('rule', o.rule, 'symbol', o.symbol, 'session', o.session,
           'qty', o.qty, 'avg_px', round(o.px, 4), 'avg_cost', o.avg_cost, 'pnl_usd', o.pnl_usd, 'closed', o.closed,
           'reason', o.reason) order by o.session, o.symbol)
         from ordx o where o.side = 'sell' and o.booked between w.week_of and w.week_of + 6), '[]'::jsonb),
      'buys', coalesce((select jsonb_agg(jsonb_build_object('rule', o.rule, 'symbol', o.symbol, 'session', o.session,
           'qty', o.qty, 'avg_px', round(o.px, 4)) order by o.session, o.symbol)
         from ordx o where o.side = 'buy' and o.booked between w.week_of and w.week_of + 6), '[]'::jsonb))
      order by w.week_of desc), '[]'::jsonb),
    (select jsonb_build_object('spy_ret', round(exp(sum(ln(d.f_spy))) - 1, 6), 'same_spy_ret', round(exp(sum(ln(d.f_same))) - 1, 6),
       'max_below_peak_pct', round(greatest(max(case when d.peak > 0 then (d.peak - d.eq) / d.peak * 100 else 0 end), 0), 2),
       'sold', (select count(*) from ordx o where o.side = 'sell'), 'bought', (select count(*) from ordx o where o.side = 'buy'))
       from days d where d.f_spy > 0 and d.f_same > 0),
    -- per stock over the range: value at the range's end (0 if sold) + sales - value at the start - buys + dividends
    (select coalesce(jsonb_agg(jsonb_build_object(
        'symbol', s.symbol, 'state', case when s.end_qty > 0 then 'open' else 'sold' end,
        'contribution_usd', round(s.contrib, 2),
        'contribution_pct', case when s.start_val + s.buys > 0 then round(s.contrib / (s.start_val + s.buys) * 100, 2) end,
        'start_value', round(s.start_val, 2), 'end_value', round(s.end_val, 2), 'bought_usd', round(s.buys, 2),
        'sold_usd', round(s.sells, 2), 'dividends', round(s.div, 2),
        'qty', s.end_qty, 'realized_usd', s.realized,
        'open_gain_usd', case when s.end_qty > 0 then round(s.open_gain, 2) end)
        order by s.contrib desc, s.symbol), '[]'::jsonb)
     from (
       select k.symbol,
         coalesce(st.val, 0) as start_val, coalesce(en.val, 0) as end_val, coalesce(en.qty, 0) as end_qty,
         coalesce(en.gain, 0) as open_gain,
         coalesce((select sum(o.qty * o.px) from ordx o where o.symbol = k.symbol and o.side = 'buy'), 0) as buys,
         coalesce((select sum(o.qty * o.px) from ordx o where o.symbol = k.symbol and o.side = 'sell'), 0) as sells,
         (select sum(o.pnl_usd) from ordx o where o.symbol = k.symbol and o.side = 'sell') as realized,
         coalesce(dv.div, 0) as div,
         coalesce(en.val, 0)
           + coalesce((select sum(o.qty * o.px) from ordx o where o.symbol = k.symbol and o.side = 'sell'), 0)
           - coalesce(st.val, 0)
           - coalesce((select sum(o.qty * o.px) from ordx o where o.symbol = k.symbol and o.side = 'buy'), 0)
           + coalesce(dv.div, 0) as contrib
       from (select distinct o.symbol from ordx o
             union select p.symbol from kaibot.ledger_position p
              where p.run_id = p_run and p.qty > 0 and (p.session = v_prev or p.session = v_last)) k
       left join lateral (select sum(p.qty * p.mark) as val from kaibot.ledger_position p
                           where p.run_id = p_run and p.symbol = k.symbol and p.session = v_prev) st on true
       left join lateral (select sum(p.qty * p.mark) as val, sum(p.qty) as qty,
                                 sum(p.qty * (p.mark - p.avg_cost) + p.dividends) as gain
                            from kaibot.ledger_position p
                           where p.run_id = p_run and p.symbol = k.symbol and p.session = v_last) en on true
       -- dividends: each holding's running total at its last row in the range, less its total at the range's start
       left join lateral (
         select sum(h.last_div - coalesce(h.start_div, 0)) as div from (
           select p.strategy, p.opened_session,
             (array_agg(p.dividends order by p.session desc))[1] as last_div,
             (select q.dividends from kaibot.ledger_position q where q.run_id = p_run and q.symbol = k.symbol
                 and q.strategy = p.strategy and q.opened_session is not distinct from p.opened_session
                 and q.session = v_prev) as start_div
           from kaibot.ledger_position p
          where p.run_id = p_run and p.symbol = k.symbol and p.session <= v_last
            and (v_prev is null or p.session > v_prev)
          group by p.strategy, p.opened_session) h) dv on true
     ) s)
  into v_weeks, v_total, v_stocks
  from wk w;

  select coalesce(sum((x->>'contribution_usd')::numeric), 0) into v_sum from jsonb_array_elements(v_stocks) x;
  return jsonb_build_object(
    'run_id', p_run, 'from', v_first, 'to', v_last,
    'sessions', (select count(*) from kaibot.ledger_day d where d.run_id = p_run and d.session between v_first and v_last),
    'so_far', v_last = v_run_last and extract(isodow from v_last) < 5,
    'level', v_level,
    'limits', (select l from jsonb_array_elements(kaibot.book_level_limits()) l where l->>'level' = v_level),
    'total', v_total || jsonb_build_object('start_equity', v_start, 'end_equity', v_end,
      'pot_usd', round(v_end - v_start, 2), 'pot_ret', case when v_start > 0 then round(v_end / v_start - 1, 6) end,
      'same_spy_usd', round(v_start * (v_total->>'same_spy_ret')::numeric, 2),
      -- what the stocks do not explain: cash interest, fees, cash paid for fractional shares
      'other_usd', round(v_end - v_start - v_sum, 2)),
    'weeks', v_weeks, 'stocks', v_stocks);
end $$;

create or replace function public.kb_results_orders(p_run_id bigint)
returns jsonb
language plpgsql stable security definer set search_path = '' as $$
begin
  if not kaibot.is_owner() then raise exception 'not authorised' using errcode = '42501'; end if;
  return coalesce((
    with fills as (
      -- kb_tape's (0056) fill rows of the run, the fields ordersFrom reads
      select f.ts, f.id as n, 1 as src, null::text as filled_at, f.side, s.symbol, f.qty, f.venue_px, null::text as coid,
          case when f.side = 'sell' then t.exit_reason end as exit_reason,
          case when f.side = 'sell' then t.pnl_usd end as pnl_usd
      from kaibot.fill f join kaibot."order" o on o.id = f.order_id
        join kaibot.signal s on s.id = o.signal_id
        left join kaibot.trade t on t.signal_id = s.id
      where s.run_id = p_run_id
      union all
      -- the multi-day rule's fills (0050, 0056)
      select m.ts, m.n, 2, m.filled_at, m.side, m.symbol, m.qty, m.px, m.coid,
          case when m.side = 'sell' then coalesce(m.reason,
              case when m.coid like 'kbdm-%' or m.coid like 'kbwd-%' then 'failsafe_stop' end,
              case when m.purpose in ('stop', 'flatten') then m.purpose end,
              (select d.payload->'sell'->>m.symbol from kaibot.event d where d.run_id = p_run_id
                 and d.type = 'multi_day_decision' and d.payload->>'strategy' = m.strategy
                 and d.payload->>'fill_session' = (coalesce(kaibot.results_ts(m.filled_at), m.ts) at time zone 'America/New_York')::date::text
               order by d.id desc limit 1)) end,
          null::numeric
      from (
        select e.ts, e.id as n, e.payload->>'side' as side, e.payload->>'symbol' as symbol,
          e.payload->>'strategy' as strategy, e.payload->>'coid' as coid,
          case when jsonb_typeof(e.payload->'qty') = 'number' then (e.payload->>'qty')::numeric end as qty,
          case when jsonb_typeof(e.payload->'px') = 'number' then (e.payload->>'px')::numeric end as px,
          nullif(coalesce(e.payload->>'exit_reason', e.payload->>'reason'), '') as reason,
          coalesce(nullif(e.payload->>'purpose', ''),
            (string_to_array(e.payload->>'coid', '-'))[cardinality(string_to_array(e.payload->>'coid', '-')) - 1]) as purpose,
          case when jsonb_typeof(e.payload->'ts') = 'string' then left(e.payload->>'ts', 40) end as filled_at
        from kaibot.event e
        where e.run_id = p_run_id and e.type = 'multi_day_fill'
      ) m
      where m.side in ('buy', 'sell') and m.qty > 0 and m.px > 0 and coalesce(m.symbol, '') <> ''
        and not exists (select 1 from kaibot.fill f2 join kaibot."order" o2 on o2.id = f2.order_id
                          join kaibot.signal s2 on s2.id = o2.signal_id
                        where s2.run_id = p_run_id and o2.client_order_id = m.coid)
      union all
      -- the watchdog's sales booked by the engine (0056)
      select e.ts, e.id, 3, case when jsonb_typeof(e.payload->'ts') = 'string' then left(e.payload->>'ts', 40) end,
          'sell', e.payload->>'symbol', (e.payload->>'qty')::numeric, (e.payload->>'px')::numeric, null::text,
          'watchdog_close', null::numeric
      from kaibot.event e
      where e.run_id = p_run_id and e.type = 'watchdog_close_booked'
        and jsonb_typeof(e.payload->'qty') = 'number' and jsonb_typeof(e.payload->'px') = 'number'
        and (e.payload->>'qty')::numeric > 0 and (e.payload->>'px')::numeric > 0
        and coalesce(e.payload->>'symbol', '') <> ''
    ),
    keyed as (
      select k.*, case when coalesce(k.coid, '') <> '' then 'c:' || k.coid
                       else k.session || '|' || k.symbol || '|' || k.side end as key
      from (
        select f.*, to_char(coalesce(kaibot.results_ts(f.filled_at), f.ts) at time zone 'America/New_York',
                            'YYYY-MM-DD') as session
        from fills f
        where f.qty > 0 and f.venue_px is not null
      ) k
    ),
    orders as (
      select g.key,
        (array_agg(g.session order by g.ts desc, g.src, g.n desc))[1] as session,
        (array_agg(g.side order by g.ts desc, g.src, g.n desc))[1] as side,
        (array_agg(g.symbol order by g.ts desc, g.src, g.n desc))[1] as symbol,
        sum(g.qty) as qty,
        round(sum(g.qty * g.venue_px) / sum(g.qty), 6) as avg_px,
        count(g.pnl_usd) = count(*) as all_pnl, sum(g.pnl_usd) as pnl_sum,
        (array_agg(g.exit_reason order by g.ts desc, g.src, g.n desc) filter (where g.exit_reason is not null))[1]
          as reason
      from keyed g
      group by g.key
    )
    select jsonb_agg(jsonb_build_object('key', o.key, 'session', o.session, 'side', o.side, 'symbol', o.symbol,
             'qty', o.qty, 'avg_px', o.avg_px,
             'pnl_usd', case when o.side = 'sell' and o.all_pnl then o.pnl_sum end,
             'reason', o.reason)
           order by o.session, (o.side = 'buy'), o.symbol, o.key)
    from orders o), '[]'::jsonb);
end $$;

create or replace function public.kb_tape(p_run bigint, p_limit int default 100, p_before timestamptz default null)
returns jsonb
language plpgsql stable security definer set search_path = '' as $$
declare lim int := least(greatest(coalesce(p_limit, 100), 1), 500);
begin
  if not kaibot.is_owner() then raise exception 'not authorised' using errcode = '42501'; end if;
  return coalesce((select jsonb_agg(x.item order by x.ts desc) from (
    select * from (
      select s.ts, jsonb_build_object('kind', 'signal', 'ts', s.ts, 'signal_id', s.id, 'mode', s.mode, 'strategy', s.strategy,
          'symbol', s.symbol, 'entry', s.entry, 'stop', s.stop, 'target', s.target, 'reasons', to_jsonb(s.reasons),
          'veto', s.rules_veto, 'approved', g.approved, 'qty', g.qty, 'binding', g.binding,
          'trade_id', (select t.id from kaibot.trade t where t.signal_id = s.id limit 1),
          'counterfactual', s.features->'counterfactual',
          'room', (select jsonb_build_object('status', rs.status, 'verdict', rs.verdict, 'cause', rs.judge->>'cause',
              'confidence', rs.judge->>'confidence', 'counterfactual', rs.counterfactual)
            from kaibot.room_session rs where rs.signal_id = s.id)) as item
      from kaibot.signal s left join kaibot.gate_run g on g.signal_id = s.id
      where s.run_id = p_run and (p_before is null or s.ts < p_before)
      union all
      select f.ts, jsonb_build_object('kind', 'fill', 'ts', f.ts, 'side', f.side, 'qty', f.qty,
          'venue_px', f.venue_px, 'shadow_px', f.shadow_px, 'fees', f.fees, 'tag', f.tag,
          'symbol', s.symbol, 'strategy', s.strategy, 'trade_id', t.id,
          'exit_reason', case when f.side = 'sell' then t.exit_reason end,
          'pnl_usd', case when f.side = 'sell' then t.pnl_usd end) as item
      from kaibot.fill f join kaibot."order" o on o.id = f.order_id
        join kaibot.signal s on s.id = o.signal_id
        left join kaibot.trade t on t.signal_id = s.id
      where s.run_id = p_run and (p_before is null or f.ts < p_before)
      union all
      -- 0050: the multi-day rule's fills (engine events; payload {strategy, symbol, side, qty, px, coid})
      select m.ts, jsonb_build_object('kind', 'fill', 'source', 'multi_day', 'ts', m.ts, 'side', m.side, 'qty', m.qty,
          'venue_px', m.px, 'shadow_px', m.shadow_px, 'fees', m.fees, 'tag', null,
          'symbol', m.symbol, 'strategy', m.strategy, 'coid', m.coid, 'trade_id', null,
          'filled_at', m.filled_at,
          'exit_reason', case when m.side = 'sell' then coalesce(m.reason,
              -- 0056: a fail-safe stop (the watchdog's or the dead-man's, kbdm- / kbwd-) that filled, adopted by the engine
              case when m.coid like 'kbdm-%' or m.coid like 'kbwd-%' then 'failsafe_stop' end,
              case when m.purpose in ('stop', 'flatten') then m.purpose end,
              (select d.payload->'sell'->>m.symbol from kaibot.event d where d.run_id = p_run
                 and d.type = 'multi_day_decision' and d.payload->>'strategy' = m.strategy
                 and d.payload->>'fill_session' = (coalesce(kaibot.results_ts(m.filled_at), m.ts) at time zone 'America/New_York')::date::text
               order by d.id desc limit 1)) end,
          'pnl_usd', null) as item
      from (
        select e.ts, e.payload->>'side' as side, e.payload->>'symbol' as symbol, e.payload->>'strategy' as strategy,
          e.payload->>'coid' as coid,
          case when jsonb_typeof(e.payload->'qty') = 'number' then (e.payload->>'qty')::numeric end as qty,
          case when jsonb_typeof(e.payload->'px') = 'number' then (e.payload->>'px')::numeric end as px,
          case when jsonb_typeof(e.payload->'shadow_px') = 'number' then (e.payload->>'shadow_px')::numeric end as shadow_px,
          case when jsonb_typeof(e.payload->'fees') = 'number' then (e.payload->>'fees')::numeric end as fees,
          nullif(coalesce(e.payload->>'exit_reason', e.payload->>'reason'), '') as reason,
          -- 0056: the engine's own word for the order's purpose first; the client order id's spelling for older events
          coalesce(nullif(e.payload->>'purpose', ''),
            (string_to_array(e.payload->>'coid', '-'))[cardinality(string_to_array(e.payload->>'coid', '-')) - 1]) as purpose,
          -- 0056: the broker's own fill time (the activity's transaction_time), as the engine sent it; text, read by the
          -- page (a value that is no time is ignored there, never cast here: a bad one cannot break the tape)
          case when jsonb_typeof(e.payload->'ts') = 'string' then left(e.payload->>'ts', 40) end as filled_at
        from kaibot.event e
        where e.run_id = p_run and e.type = 'multi_day_fill' and (p_before is null or e.ts < p_before)
      ) m
      where m.side in ('buy', 'sell') and m.qty > 0 and m.px > 0 and coalesce(m.symbol, '') <> ''
        and not exists (select 1 from kaibot.fill f2 join kaibot."order" o2 on o2.id = f2.order_id
                          join kaibot.signal s2 on s2.id = o2.signal_id
                        where s2.run_id = p_run and o2.client_order_id = m.coid)
      union all
      -- 0056: a sale the watchdog made while the engine was down, booked by the engine to the sleeves it sold
      -- (engine/live_daily.py _book_failsafe_closes; payload {symbol, qty, px, order_id, activity, sleeves, fees, ts})
      select w.ts, jsonb_build_object('kind', 'fill', 'source', 'multi_day', 'ts', w.ts, 'side', 'sell', 'qty', w.qty,
          'venue_px', w.px, 'shadow_px', null, 'fees', w.fees, 'tag', null,
          'symbol', w.symbol, 'strategy', w.strategy, 'coid', null, 'trade_id', null,
          'filled_at', w.filled_at, 'activity', w.activity, 'exit_reason', 'watchdog_close', 'pnl_usd', null) as item
      from (
        select e.ts, e.payload->>'symbol' as symbol, left(e.payload->>'activity', 80) as activity,
          case when jsonb_typeof(e.payload->'qty') = 'number' then (e.payload->>'qty')::numeric end as qty,
          case when jsonb_typeof(e.payload->'px') = 'number' then (e.payload->>'px')::numeric end as px,
          case when jsonb_typeof(e.payload->'fees') = 'number' then (e.payload->>'fees')::numeric end as fees,
          case when jsonb_typeof(e.payload->'ts') = 'string' then left(e.payload->>'ts', 40) end as filled_at,
          case when jsonb_typeof(e.payload->'sleeves') = 'object'
            then (select k from jsonb_object_keys(e.payload->'sleeves') k order by k limit 1) end as strategy
        from kaibot.event e
        where e.run_id = p_run and e.type = 'watchdog_close_booked' and (p_before is null or e.ts < p_before)
      ) w
      where w.qty > 0 and w.px > 0 and coalesce(w.symbol, '') <> ''
      union all
      -- 0056: the engine events Activity lists beside the fills (orders the venue let expire at the close, corporate
      -- actions), paged with them instead of read from kb_health's newest 80 events. The page reads each payload
      -- defensively (lib/engineevents.ts, lib/corpactions.ts); an event with no run is the account's, shown on every run.
      select e.ts, jsonb_build_object('kind', 'event', 'ts', e.ts, 'type', e.type, 'run_id', e.run_id,
          'payload', coalesce(e.payload, '{}'::jsonb)) as item
      from kaibot.event e
      where (e.run_id = p_run or e.run_id is null) and (p_before is null or e.ts < p_before)
        and e.type in ('multi_day_unfilled', 'multi_day_ca_skip', 'multi_day_ca_unread', 'spin_off_adopted',
                       'symbol_change_adopted', 'corporate_action_not_adopted')
    ) u order by u.ts desc limit lim
  ) x), '[]'::jsonb);
end $$;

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
        'skipped', coalesce((plan.p->>'skipped')::int, 0),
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

-- ---------- R1-DATABASE-4: a side run whose promotion did not happen goes on ----------
-- 0111's trigger function; it now also runs when the command failed or was refused for another reason. The side run's
-- book, days and last session were never touched, and it kept its place (side_run_place) while the promotion waited.
-- An error in the engine can also come after the new run was made: a run of this profile since the command keeps the
-- side run as it is. An error in here never keeps the engine from marking its command.
create or replace function kaibot.side_run_promotion_refused() returns trigger
language plpgsql security definer set search_path = '' as $$
begin
  begin
    update kaibot.side_run s set status = 'active', finished_at = null, end_reason = null, note_at = now(),
        note = case new.payload->>'refused' when 'too_old' then 'not made the main run: the request had waited too long'
               when 'run_changed' then 'not made the main run: the main run had changed'
               when 'run_unreadable' then 'not made the main run: the main run had changed'
               else 'not made the main run: the request failed' end
     where s.id = (old.payload->>'side_run_id')::bigint and s.status = 'promoted'
       and not exists (select 1 from kaibot.run r where r.profile_id = s.profile_id and r.created_at >= old.ts);
  exception when others then
    raise warning 'side run % could not be given back: %', old.payload->>'side_run_id', sqlerrm;
  end;
  return null;
end $$;
create or replace trigger command_promotion_refused after update of applied_at on kaibot.command
  for each row when (old.kind = 'new_run' and old.applied_at is null and new.applied_at is not null
                     and old.payload ? 'side_run_id' and (new.payload ? 'refused' or new.payload ? 'error'))
  execute function kaibot.side_run_promotion_refused();

-- ---------- R1-DATABASE-5: the message that names the trades stays on the phone ----------
-- 0081's kb_notify_claim plus the messages that wait
create or replace function public.kb_notify_claim(p_limit integer default 100) returns jsonb
language plpgsql security definer set search_path = '' as $$
declare
  t timestamptz := now();
  held bigint[];  -- 0121
  out jsonb;
begin
  update kaibot.notify_config set last_claim_at = t where true;
  update kaibot.notify_delivery dl set status = 'expired', done_at = t
    from kaibot.notify_message m
   where m.id = dl.message_id and dl.status in ('pending', 'sending') and m.expires_at < t;
  update kaibot.notify_delivery set status = 'pending'
   where status = 'sending' and claimed_at < t - interval '5 minutes' and attempts < 5;
  -- 0121: a message that takes another's place on the phone is written after it, and the sender sends a batch side by
  -- side, so the older one could arrive last and stay: the summary when the message that names the trades of the same send
  -- (0120) goes to the same device, an order's word when its update does. While the newer one is on its way (it has tries
  -- left, or is being sent) the older one is held back; once it has arrived the older one is given up; and when it cannot be
  -- delivered (failed, expired, gone, its sender died at the last try) the older one goes out
  with older as (
    select dl.id, bool_or(nd.status = 'sent') as told
      from kaibot.notify_delivery dl
      join kaibot.notify_message m on m.id = dl.message_id
      join kaibot.notify_delivery nd on nd.device_id = dl.device_id and nd.id > dl.id
      join kaibot.notify_message nm on nm.id = nd.message_id
     where dl.status = 'pending'
       and (nd.status = 'sent' or (nd.status in ('pending', 'sending') and nd.attempts < 5)
            or (nd.status = 'sending' and nd.claimed_at >= t - interval '5 minutes'))
       and ((m.key like 'summary:%' and nm.key like 'trades:run:%'
             and right(nm.key, length(m.key) - 7) = substr(m.key, 8))
         or (nm.key like 'order-update:%' and regexp_replace(nm.key, '^order-update:(.*):[^:]*$', '\1')
             = case when m.key like 'order:%' then substr(m.key, 7)
                    when m.key like 'order-update:%' then regexp_replace(m.key, '^order-update:(.*):[^:]*$', '\1') end))
     group by dl.id),
  given_up as (
    update kaibot.notify_delivery dl set status = 'expired', done_at = t from older o where o.id = dl.id and o.told)
  select coalesce(array_agg(o.id), '{}') into held from older o;
  with picked as (
    select dl.id from kaibot.notify_delivery dl
     where dl.status = 'pending' and dl.not_before <= t and dl.attempts < 5 and dl.id <> all (held)
     order by dl.not_before, dl.id limit greatest(1, least(coalesce(p_limit, 100), 500))
     for update skip locked),
  upd as (
    update kaibot.notify_delivery dl set status = 'sending', attempts = dl.attempts + 1, claimed_at = t
      from picked where dl.id = picked.id returning dl.id, dl.message_id, dl.device_id)
  select coalesce(jsonb_agg(jsonb_build_object(
           'id', u.id, 'channel', d.channel, 'endpoint', d.endpoint, 'p256dh', d.p256dh, 'auth', d.auth,
           'title', m.title, 'body', m.body, 'url', m.url, 'tag', m.tag, 'category', m.category,
           'ttl', greatest(60, least(86400, coalesce(extract(epoch from (m.expires_at - t))::int, 86400))),
           'urgency', case when m.category in ('safety', 'test', 'reminder') then 'high' else 'normal' end)
           order by u.id), '[]'::jsonb) into out
    from upd u join kaibot.notify_message m on m.id = u.message_id join kaibot.notify_device d on d.id = u.device_id;
  return out;
end $$;

-- ---------- R2-OPS-2: the last-resort stop is ready when each of its jobs is ----------
-- 0093's kb_deadman_state; only which runs it judges differs
create or replace function public.kb_deadman_state() returns jsonb
language plpgsql stable security definer set search_path = '' as $$
declare
  kp jsonb;
  jobs jsonb;
  runs jsonb;
  n_active int;
  have_act boolean;
  have_watch boolean;
  act_status text;       -- 0121: each job's own newest finished run
  watch_status text;
  watch_start timestamptz;
  problems text[] := '{}';
begin
  if not kaibot.is_owner() then raise exception 'not authorised' using errcode = '42501'; end if;
  kp := kaibot.deadman_key_state(now());
  select coalesce(jsonb_agg(jsonb_build_object('job', j.jobname, 'schedule', j.schedule, 'active', j.active)
                            order by j.jobname), '[]'::jsonb),
         count(*) filter (where j.active),
         coalesce(bool_or(j.jobname = 'kaibot_deadman' and j.active), false),
         coalesce(bool_or(j.jobname = 'kaibot_deadman_watch' and j.active), false)
    into jobs, n_active, have_act, have_watch
    from cron.job j where j.jobname in ('kaibot_deadman', 'kaibot_deadman_watch');
  select coalesce(jsonb_agg(jsonb_build_object('job', d.jobname, 'status', d.status,
                                               'message', left(d.return_message, 200), 'start', d.start_time)
                            order by d.start_time desc), '[]'::jsonb)
    into runs
    from (select j.jobname, r.status, r.return_message, r.start_time from cron.job_run_details r
            join cron.job j on j.jobid = r.jobid
           where j.jobname in ('kaibot_deadman', 'kaibot_deadman_watch')
           order by r.start_time desc limit 5) d;
  -- 0121: both jobs start in the same minute, so the newest run of the two said nothing about the other; and a run that is
  -- starting or running has no result yet
  select r.status into act_status from cron.job_run_details r join cron.job j on j.jobid = r.jobid
   where j.jobname = 'kaibot_deadman' and r.status in ('succeeded', 'failed') order by r.start_time desc limit 1;
  select r.status, r.start_time into watch_status, watch_start from cron.job_run_details r
    join cron.job j on j.jobid = r.jobid
   where j.jobname = 'kaibot_deadman_watch' and r.status in ('succeeded', 'failed') order by r.start_time desc limit 1;
  if kp->>'verdict' <> 'ok' then
    problems := problems || (case kp->>'verdict'
      when 'no keys' then 'no paper keys in Vault'
      when 'refused' then 'the broker refused its paper keys'
      when 'unproven' then 'the broker has not confirmed its paper keys'
      else 'its paper keys are not checked yet' end);
  end if;
  if not have_act then problems := problems || 'its acting schedule is off or missing'::text; end if;
  if not have_watch then
    problems := problems || 'its alarm schedule is off or missing'::text;
  end if;
  if 'failed' in (act_status, watch_status) then
    problems := problems || 'its last run failed'::text;
  elsif watch_start is null then  -- the alarm job runs every minute of the week, the acting one only in US hours
    problems := problems || 'it has not run yet'::text;
  elsif watch_start < now() - interval '10 minutes' then
    problems := problems || 'it has not run in the last 10 minutes'::text;
  end if;
  return jsonb_build_object('ready', cardinality(problems) = 0, 'problems', to_jsonb(problems), 'keys', kp,
                            'jobs', jobs, 'active_jobs', n_active, 'expected_jobs', 2, 'runs', runs,
                            'now', now());
end;
$$;

commit;
