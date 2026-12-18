-- 0064: an alarm for a silent watchdog (v1 platforms audit G2, #1147).
--
-- Status (applied or pending): docs/ops/migrations_pending.md.
-- Production migrations are the stakeholder's. After 0057 (it replaces 0057's kaibot.deadman_tick). Any time, best
-- outside 09:30-16:00 ET (it replaces the dead-man's tick). Changes no trading behaviour: it only decides which
-- Healthchecks ping is sent. kaibot.deadman_check, kaibot.deadman_act, kaibot.engine_liveness, kaibot.deadman_watch
-- and both pg_cron jobs are not changed by a byte.
--
-- The watchdog (src/kaibot/engine/watchdog.py) beats `kaibot.heartbeat` row `watchdog` every 15 s at all hours
-- (state `waiting` while the market is closed). Until now no off-Mac alarm read that row: a watchdog that died stayed
-- dead until the next engine start, and the fast layer (90 s entry cancel, stop re-creation) was silently gone.
--
-- 1. `kaibot.watchdog_liveness(now)`: alive (the `watchdog` heartbeat is at most 180 s old), stale (older), missing
--    (no row).
-- 2. The acting tick (`kaibot_deadman`, 13:00-21:59 UTC weekdays) reads it only where it would have pinged success
--    with "engine alive" (the market is open and the engine passes 0057's liveness rule). A stale or missing watchdog
--    is then /fail: "kaibot watchdog silent: heartbeat N s old while the engine is alive in a session". Outside a
--    session, or while the engine itself is down, nothing changes (the engine's own alarm comes first).
--
-- Check after applying (read-only):
--   select kaibot.watchdog_liveness()->>'verdict';                                   -- alive
--   select has_function_privilege('anon', 'kaibot.watchdog_liveness(timestamptz)', 'execute');  -- false

-- #1519 (audit 6 B6-3): refuses to run over a database that already has a later migration, so re-running this
-- file can never put back older function bodies (docs/ops/migrations_pending.md, "Never").
do $kb_level$
declare lvl integer;
begin
  if to_regprocedure('public.kb_schema_level()') is not null then
    execute 'select public.kb_schema_level()' into lvl;
    if lvl > 64 then
      raise exception '0064 is older than this database (schema level %): an applied migration is never run again (#1519)', lvl;
    end if;
  end if;
end
$kb_level$;

create or replace function kaibot.watchdog_liveness(p_now timestamptz default null)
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
begin
  select h.ts, coalesce(h.detail->>'state', '') as state into hb from kaibot.heartbeat h where h.process = 'watchdog';
  if not found then
    return jsonb_build_object('verdict', 'missing',
                              'msg', 'kaibot watchdog silent: no heartbeat row while the engine is alive in a session');
  end if;
  age := round(extract(epoch from (t - hb.ts)));
  if age <= 180 then
    return jsonb_build_object('verdict', 'alive', 'ts', hb.ts, 'age_s', age, 'state', nullif(hb.state, ''),
                              'msg', format('kaibot watchdog alive: heartbeat %s s old', age));
  end if;
  return jsonb_build_object('verdict', 'stale', 'ts', hb.ts, 'age_s', age, 'state', nullif(hb.state, ''),
                            'msg', format('kaibot watchdog silent: heartbeat %s s old (%s) while the engine is alive '
                                          'in a session; the service starts it again, else restart the engine '
                                          'outside 09:00-16:15 ET (docs/ops/failsafe.md)', age, hb.ts));
end;
$$;

-- 0057's tick, with one change: where it pinged success with "engine alive", a silent watchdog is now /fail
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
  wd jsonb := null;    -- 0064: the watchdog's heartbeat, read only while the engine is alive in a session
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
  if said = 'engine alive' and live->>'verdict' = 'alive' then
    begin  -- 0064: a failure of this read never stops the dead-man (the ping is then 0057's)
      wd := kaibot.watchdog_liveness(p_now);
    exception when others then
      wd := null;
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
  elsif wd->>'verdict' in ('stale', 'missing') then
    perform kaibot.deadman_ping('fail', 'kaibot dead-man (engine alive): ' || (wd->>'msg'));  -- 0064
  elsif said in ('engine alive', 'market closed', 'weekend', 'market holiday') then
    perform kaibot.deadman_ping('success', 'kaibot dead-man: ' || said);
  else
    perform kaibot.deadman_ping('fail', 'kaibot dead-man acting, the engine heartbeat is stale: ' || said
                                        || coalesce('; ' || unreg, ''));
  end if;
  return said || case when keys < 2 and said <> 'no keys' then '; no paper keys in Vault' else '' end
              || case when live->>'verdict' in ('stale', 'error', 'missing') then '; ' || (live->>'verdict')
                      else '' end
              || case when wd->>'verdict' in ('stale', 'missing') then '; watchdog ' || (wd->>'verdict')
                      else '' end;
end;
$$;

revoke all on function kaibot.watchdog_liveness(timestamptz) from public, anon, authenticated;
revoke all on function kaibot.deadman_tick(timestamptz) from public, anon, authenticated;
