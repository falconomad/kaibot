-- 0057: alarms that do not need the Mac (third audit, ticket 10D.1, #852; findings O-17 and O-18, second halves).
--
-- Status (applied or pending): docs/ops/migrations_pending.md.
-- Production migrations are the stakeholder's. After 0051 and 0055 (it replaces 0055's kaibot.deadman_tick).
-- Additive: kaibot.deadman_check and kaibot.deadman_act are not changed by a byte, and the acting job
-- `kaibot_deadman` keeps its schedule. Any time, best outside 09:30-16:00 ET (it replaces the dead-man's tick).
-- Changes no trading behaviour: everything here only decides which Healthchecks ping is sent.
--
-- 1. "Alive" means a clean pass, not only a fresh timestamp (O-18). `kaibot.engine_liveness()` is the one rule,
--    read by both host-independent channels (this database's ticks and the outside watcher):
--      alive         the engine's heartbeat is at most 180 s old and the engine is not failing every pass;
--      error         the heartbeat is fresh but its state has been `error` (the loop's "loop error (will retry)")
--                    for 180 s or more: the engine is up and failing every pass. Counts as down;
--      stale         the heartbeat is older than 180 s. Down;
--      planned_stop  stale, but a planned stop was recorded (`public.kb_planned_stop`, called by
--                    `scripts/service.sh stop|hold`) within 10 minutes of the last beat and it has not run out. Not
--                    down: a planned stop does not page;
--      missing       no heartbeat row. Down.
--    How long the state has been `error` is kept in kaibot.deadman_mark's row `engine_error` (new column `since`),
--    written once a minute by the alert-only tick below.
--
-- 2. An alert-only tick of the dead-man at all hours (O-17). A second pg_cron job `kaibot_deadman_watch`
--    (`* * * * *`) runs `kaibot.deadman_watch()`: it keeps the error mark, and outside the acting job's hours
--    (13:00-21:59 UTC on weekdays) it pings the dead-man's own Healthchecks check (0051's Vault URL): success while
--    the engine is alive or stopped as planned, /fail with the reason while it is down. Inside those hours it sends
--    nothing (the acting job pings then, so the check never gets two answers in one minute). It never acts.
--    The acting tick (0055's body) now sends /fail instead of success when it would have said "engine alive",
--    "market closed", "weekend" or "market holiday" while the liveness rule says down: before, a stale engine at
--    13:00-14:29 UTC or after the close was a green check, and an engine failing every pass was "engine alive".
--
-- 3. A narrow read-only credential for the outside watcher (O-11 for the watcher). `public.kb_monitor_engine(key)` is
--    the only thing it can call: callable with the project's publishable key (anon), it answers the liveness verdict
--    and the heartbeat's age and state, nothing else (no host, no build, no account), and only for a key whose
--    sha256 is in `kaibot.monitor_key`. The key itself is never stored; Product adds its sha256 with
--    `select kaibot.monitor_key_add('<64 hex>');` (postgres only). A lost key reads one heartbeat verdict.
--
-- 4. Planned stops are recorded: `public.kb_planned_stop(action, until, note)` (service_role only, the key the
--    engine's Mac already holds) writes `kaibot.planned_stop`; 'clear' ends every open one (service.sh start).
--
-- Check after applying (read-only):
--   select jobname, schedule, command from cron.job where jobname like 'kaibot_deadman%' order by jobname;
--     -- kaibot_deadman | * 13-21 * * 1-5 | select kaibot.deadman_tick()
--     -- kaibot_deadman_watch | * * * * * | select kaibot.deadman_watch()
--   select kaibot.engine_liveness()->>'verdict';
--   select has_function_privilege('anon', 'public.kb_monitor_engine(text)', 'execute');              -- true
--   select has_function_privilege('anon', 'public.kb_planned_stop(text, timestamptz, text)', 'execute'); -- false
--   select has_table_privilege('anon', 'kaibot.monitor_key', 'select');                               -- false

-- #1519 (audit 6 B6-3): refuses to run over a database that already has a later migration, so re-running this
-- file can never put back older function bodies (docs/ops/migrations_pending.md, "Never").
do $kb_level$
declare lvl integer;
begin
  if to_regprocedure('public.kb_schema_level()') is not null then
    execute 'select public.kb_schema_level()' into lvl;
    if lvl > 57 then
      raise exception '0057 is older than this database (schema level %): an applied migration is never run again (#1519)', lvl;
    end if;
  end if;
end
$kb_level$;

-- the dead-man's marks get a time (0055's table): the row `engine_error` says since when the state is `error`
alter table kaibot.deadman_mark add column if not exists since timestamptz;
insert into kaibot.deadman_mark (name, last_id) values ('engine_error', 0) on conflict (name) do nothing;

create table if not exists kaibot.planned_stop (
  id bigint generated always as identity primary key,
  ts timestamptz not null default now(),
  until timestamptz,          -- null: until it is cleared (service.sh hold)
  note text not null default ''
);
alter table kaibot.planned_stop enable row level security;
revoke all on table kaibot.planned_stop from public, anon, authenticated;

create table if not exists kaibot.monitor_key (
  sha256 text primary key check (sha256 ~ '^[0-9a-f]{64}$'),
  added_at timestamptz not null default now()
);
alter table kaibot.monitor_key enable row level security;
revoke all on table kaibot.monitor_key from public, anon, authenticated;

create or replace function kaibot.engine_liveness(p_now timestamptz default null)
returns jsonb
language plpgsql
stable
security definer
set search_path = kaibot, pg_temp
as $$
declare
  t timestamptz := coalesce(p_now, now());
  hb record;
  age numeric;
  since timestamptz;
  p record;
  verdict text;
  msg text;
begin
  select h.ts, coalesce(h.detail->>'state', '') as state into hb from kaibot.heartbeat h where h.process = 'engine';
  if not found then
    return jsonb_build_object('verdict', 'missing', 'msg', 'kaibot engine: no heartbeat row');
  end if;
  age := round(extract(epoch from (t - hb.ts)));
  select m.since into since from kaibot.deadman_mark m where m.name = 'engine_error';
  if age <= 180 then
    if hb.state = 'error' and since is not null and t - since >= interval '180 seconds' then
      verdict := 'error';
      msg := format('kaibot engine failing every pass: state error for %s s (heartbeat %s s old)',
                    round(extract(epoch from (t - since))), age);
    else
      verdict := 'alive';
      msg := format('kaibot engine alive: heartbeat %s s old, state %s', age, nullif(hb.state, ''));
    end if;
  else
    select s.ts, s.until into p from kaibot.planned_stop s
     where s.ts >= hb.ts - interval '10 minutes' and (s.until is null or s.until > t)
     order by s.id desc limit 1;
    if found then
      verdict := 'planned_stop';
      msg := format('kaibot engine stopped as planned at %s (until %s)', p.ts, coalesce(p.until::text, 'cleared'));
    else
      verdict := 'stale';
      msg := format('kaibot engine silent: heartbeat %s s old (%s), state %s', age, hb.ts, nullif(hb.state, ''));
    end if;
  end if;
  return jsonb_build_object('verdict', verdict, 'ts', hb.ts, 'age_s', age, 'state', nullif(hb.state, ''),
                            'error_since', case when hb.state = 'error' then since end, 'msg', msg);
end;
$$;

create or replace function kaibot.deadman_watch(p_now timestamptz default null)
returns text
language plpgsql
security definer
set search_path = kaibot, pg_temp
as $$
declare
  t timestamptz := coalesce(p_now, now());
  utc timestamp := t at time zone 'UTC';
  st text;
  fresh boolean;
  l jsonb;
begin
  begin  -- the error mark: since when the fresh heartbeat says `error`; never stops the tick
    select coalesce(h.detail->>'state', ''), h.ts > t - interval '180 seconds' into st, fresh
      from kaibot.heartbeat h where h.process = 'engine';
    if coalesce(fresh, false) and st = 'error' then
      insert into kaibot.deadman_mark (name, last_id, since) values ('engine_error', 0, t)
        on conflict (name) do update set since = coalesce(kaibot.deadman_mark.since, excluded.since);
    else
      insert into kaibot.deadman_mark (name, last_id, since) values ('engine_error', 0, null)
        on conflict (name) do update set since = null;
    end if;
  exception when others then
    null;
  end;
  if extract(isodow from utc) between 1 and 5 and extract(hour from utc) between 13 and 21 then
    return 'the acting tick pings this minute';
  end if;
  l := kaibot.engine_liveness(t);
  if l->>'verdict' in ('alive', 'planned_stop') then
    perform kaibot.deadman_ping('success', 'kaibot dead-man (alert-only tick): ' || (l->>'msg'));
  else
    perform kaibot.deadman_ping('fail', 'kaibot dead-man (alert-only tick): ' || (l->>'msg'));
  end if;
  return l->>'verdict';
exception when others then
  perform kaibot.deadman_ping('fail', 'kaibot dead-man alert-only tick FAILED: ' || sqlerrm);
  return 'failed: ' || sqlerrm;
end;
$$;

-- 0055's tick, with one change: where it pinged success, the liveness rule may now say down (/fail instead)
create or replace function kaibot.deadman_tick(p_now timestamptz default null)
returns text
language plpgsql
security definer
set search_path = kaibot, pg_temp
as $$
declare
  before_id bigint;
  said text;
  err text;
  h record;
  halts text := null;
  keys int;
  unreg text := null;  -- 0055: unregistered event names written since the last alert
  mark bigint;
  top bigint;
  live jsonb := null;  -- 0057: the liveness rule, read only where 0055 pinged success
begin
  begin  -- 0055: never stops the dead-man; skipped for this minute on any error
    select last_id into mark from kaibot.deadman_mark where name = 'unregistered_event' for update;
    select max(e.id), string_agg(distinct coalesce(e.payload->>'name', '?'), ', ') into top, unreg
      from kaibot.event e where e.type = 'unregistered_event' and e.id > coalesce(mark, 0);
    if top is not null then
      insert into kaibot.deadman_mark (name, last_id) values ('unregistered_event', top)
        on conflict (name) do update set last_id = excluded.last_id;
      unreg := 'kaibot: the engine wrote an event its registry does not know: ' || left(unreg, 500)
               || ' (unregistered_event; add it to src/kaibot/engine/event_names.py)';
    else
      unreg := null;
    end if;
  exception when others then
    unreg := null;
  end;
  select coalesce(max(id), 0) into before_id from kaibot.halt where kind = 'deadman';
  begin
    said := kaibot.deadman_check(false, null, p_now);
  exception when others then
    get stacked diagnostics err = message_text;
    perform kaibot.deadman_ping('fail', format('kaibot dead-man FAILED: kaibot.deadman_check raised "%s"; it did '
                                               'nothing this minute (docs/ops/failsafe.md)', err)
                                        || coalesce('; ' || unreg, ''));
    return 'failed: ' || err;
  end;
  for h in select reason from kaibot.halt where kind = 'deadman' and id > before_id order by id loop
    halts := coalesce(halts || '; ', '') || h.reason;
  end loop;
  select count(*) into keys from vault.decrypted_secrets
   where name in ('kaibot_alpaca_paper_key_id', 'kaibot_alpaca_paper_secret')
     and coalesce(btrim(decrypted_secret), '') <> '';
  if said in ('engine alive', 'market closed', 'weekend', 'market holiday') then
    begin  -- 0057: a failure of this read never stops the dead-man (the ping is then 0055's)
      live := kaibot.engine_liveness(p_now);
    exception when others then
      live := null;
    end;
  end if;
  if halts is not null then
    perform kaibot.deadman_ping('fail', 'kaibot dead-man halt: ' || halts || coalesce('; ' || unreg, ''));
  elsif keys < 2 then
    perform kaibot.deadman_ping('fail', 'kaibot dead-man: no Alpaca paper keys in Vault (kaibot_alpaca_paper_key_id, '
                                        'kaibot_alpaca_paper_secret): it cannot act if the engine goes silent'
                                        || coalesce('; ' || unreg, ''));
  elsif said in ('engine alive', 'market closed', 'weekend', 'market holiday') and unreg is not null then
    perform kaibot.deadman_ping('fail', unreg);  -- 0055: one alert; the next run's success ping clears it
  elsif said in ('engine alive', 'market closed', 'weekend', 'market holiday')
        and live->>'verdict' in ('stale', 'error', 'missing') then
    perform kaibot.deadman_ping('fail', 'kaibot dead-man (' || said || '): ' || (live->>'msg'));  -- 0057
  elsif said in ('engine alive', 'market closed', 'weekend', 'market holiday') then
    perform kaibot.deadman_ping('success', 'kaibot dead-man: ' || said);
  else
    perform kaibot.deadman_ping('fail', 'kaibot dead-man acting, the engine heartbeat is stale: ' || said
                                        || coalesce('; ' || unreg, ''));
  end if;
  return said || case when keys < 2 and said <> 'no keys' then '; no paper keys in Vault' else '' end
              || case when live->>'verdict' in ('stale', 'error', 'missing') then '; ' || (live->>'verdict')
                      else '' end;
end;
$$;

-- the outside watcher's one call: the verdict for a registered key, nothing else
create or replace function public.kb_monitor_engine(p_key text)
returns jsonb
language plpgsql
stable
security definer
set search_path = ''
as $$
declare
  l jsonb;
begin
  if p_key is null or length(p_key) < 32 or not exists (
       select 1 from kaibot.monitor_key k where k.sha256 = encode(sha256(convert_to(p_key, 'UTF8')), 'hex')) then
    return jsonb_build_object('ok', false, 'error', 'unknown key');
  end if;
  l := kaibot.engine_liveness(null);
  return jsonb_build_object('ok', true, 'verdict', l->'verdict', 'age_s', l->'age_s', 'state', l->'state',
                            'error_since', l->'error_since', 'msg', l->'msg');
end;
$$;

create or replace function kaibot.monitor_key_add(p_sha256 text)
returns text
language sql
security definer
set search_path = kaibot, pg_temp
as $$
  insert into kaibot.monitor_key (sha256) values (lower(btrim(p_sha256))) on conflict (sha256) do nothing;
  select 'monitor keys: ' || count(*) from kaibot.monitor_key;
$$;

-- a planned stop, recorded from the engine's machine (scripts/service.sh stop|hold|start|unhold)
create or replace function public.kb_planned_stop(p_action text, p_until timestamptz default null,
                                                  p_note text default '')
returns jsonb
language plpgsql
security definer
set search_path = ''
as $$
declare
  n bigint;
begin
  if p_action = 'stop' then
    insert into kaibot.planned_stop (until, note) values (p_until, left(coalesce(p_note, ''), 200)) returning id into n;
    return jsonb_build_object('ok', true, 'id', n);
  elsif p_action = 'clear' then
    update kaibot.planned_stop set until = now() where until is null or until > now();
    get diagnostics n = row_count;
    return jsonb_build_object('ok', true, 'cleared', n);
  end if;
  raise exception 'kb_planned_stop: action must be stop or clear' using errcode = '22023';
end;
$$;

revoke all on function kaibot.engine_liveness(timestamptz) from public, anon, authenticated;
revoke all on function kaibot.deadman_watch(timestamptz) from public, anon, authenticated;
revoke all on function kaibot.deadman_tick(timestamptz) from public, anon, authenticated;
revoke all on function kaibot.monitor_key_add(text) from public, anon, authenticated, service_role;
revoke all on function public.kb_monitor_engine(text) from public;
grant execute on function public.kb_monitor_engine(text) to anon;
revoke all on function public.kb_planned_stop(text, timestamptz, text) from public, anon, authenticated;
grant execute on function public.kb_planned_stop(text, timestamptz, text) to service_role;

-- the alert-only tick, every minute at all hours (the acting job `kaibot_deadman` is unchanged)
select cron.schedule('kaibot_deadman_watch', '* * * * *', 'select kaibot.deadman_watch()');
