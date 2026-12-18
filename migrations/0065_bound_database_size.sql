-- 0065: bound the database size (v1 platforms audit G4, #1148).
--
-- Status (applied or pending): docs/ops/migrations_pending.md.
-- Production migrations are the stakeholder's. After 0019 and 0057 (it replaces 0057's kaibot.deadman_watch). Any
-- time, also while the engine runs. The free Supabase plan caps the database at about 500 MB; over the cap writes
-- stop (no heartbeat, no lease renewal, so no buys, and the dead-man acting on a live engine). Nothing deleted the
-- pg_cron run log: two jobs every minute add about 2,000 `cron.job_run_details` rows a weekday.
--
-- 1. `kaibot.trim_operational_logs()`, nightly by a new pg_cron job `kaibot_trim_logs` at 07:17 UTC (02:17 or
--    03:17 ET, never in a session): deletes `cron.job_run_details` rows that ended more than 7 days ago and
--    `kaibot.deadman_pass` rows older than 30 days (the dead-man reads only the current session's passes). Only
--    those two operational logs: the event chain, halts, gate runs and reports, trials, the ledger, fills, trades,
--    LLM calls and replays are research or audit records and are not touched. `kaibot.headline` keeps 0043's own
--    trim; `kaibot.heartbeat` is one row per process; pg_net trims `net._http_response` itself.
-- 2. `kaibot.db_size()`: `pg_database_size(current_database())` against `kaibot.db_size_limit_bytes()` (350 MB,
--    70% of the cap). The alert-only tick `kaibot.deadman_watch()` (0057; it pings outside 13:00-21:59 UTC on
--    weekdays) sends /fail with the size while it is above the limit, so the alarm rings every evening and weekend
--    until it is fixed. The acting tick is not changed.
--
-- Check after applying (read-only):
--   select jobname, schedule, command from cron.job where jobname = 'kaibot_trim_logs';
--     -- kaibot_trim_logs | 17 7 * * * | select kaibot.trim_operational_logs()
--   select kaibot.db_size();                       -- {"bytes": ..., "limit": 367001600, "over": false, ...}
--   select pg_size_pretty(pg_total_relation_size('cron.job_run_details'));

-- #1519 (audit 6 B6-3): refuses to run over a database that already has a later migration, so re-running this
-- file can never put back older function bodies (docs/ops/migrations_pending.md, "Never").
do $kb_level$
declare lvl integer;
begin
  if to_regprocedure('public.kb_schema_level()') is not null then
    execute 'select public.kb_schema_level()' into lvl;
    if lvl > 65 then
      raise exception '0065 is older than this database (schema level %): an applied migration is never run again (#1519)', lvl;
    end if;
  end if;
end
$kb_level$;

create or replace function kaibot.db_size_limit_bytes()
returns bigint
language sql
immutable
as $$ select 350::bigint * 1024 * 1024 $$;

create or replace function kaibot.db_size()
returns jsonb
language plpgsql
stable
security definer
set search_path = kaibot, pg_temp
as $$
declare
  b bigint := pg_database_size(current_database());
  lim bigint := kaibot.db_size_limit_bytes();
begin
  return jsonb_build_object('bytes', b, 'limit', lim, 'over', b > lim,
                            'msg', format('kaibot database is %s MB, above the %s MB alarm (free plan cap about 500 MB; '
                                          'docs/ops/always_on.md)', round(b / 1048576.0), round(lim / 1048576.0)));
end;
$$;

create or replace function kaibot.trim_operational_logs(p_now timestamptz default null)
returns text
language plpgsql
security definer
set search_path = kaibot, pg_temp
as $$
declare
  t timestamptz := coalesce(p_now, now());
  runs bigint;
  passes bigint;
begin
  delete from cron.job_run_details where end_time < t - interval '7 days';
  get diagnostics runs = row_count;
  delete from kaibot.deadman_pass where ts < t - interval '30 days';
  get diagnostics passes = row_count;
  return format('trimmed: %s cron runs, %s dead-man passes', runs, passes);
end;
$$;

-- 0057's alert-only tick, with one change: above the size limit it sends /fail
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
  sz jsonb := null;  -- 0065: the database size, read only where this tick pings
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
  begin  -- 0065: a failure of this read never stops the tick (the ping is then 0057's)
    sz := kaibot.db_size();
  exception when others then
    sz := null;
  end;
  if (sz->>'over')::boolean is true then
    perform kaibot.deadman_ping('fail', 'kaibot dead-man (alert-only tick): ' || (sz->>'msg') || '; ' || (l->>'msg'));
  elsif l->>'verdict' in ('alive', 'planned_stop') then
    perform kaibot.deadman_ping('success', 'kaibot dead-man (alert-only tick): ' || (l->>'msg'));
  else
    perform kaibot.deadman_ping('fail', 'kaibot dead-man (alert-only tick): ' || (l->>'msg'));
  end if;
  return (l->>'verdict') || case when (sz->>'over')::boolean is true then '; database size' else '' end;
exception when others then
  perform kaibot.deadman_ping('fail', 'kaibot dead-man alert-only tick FAILED: ' || sqlerrm);
  return 'failed: ' || sqlerrm;
end;
$$;

revoke all on function kaibot.db_size_limit_bytes() from public, anon, authenticated;
revoke all on function kaibot.db_size() from public, anon, authenticated;
revoke all on function kaibot.trim_operational_logs(timestamptz) from public, anon, authenticated, service_role;
revoke all on function kaibot.deadman_watch(timestamptz) from public, anon, authenticated;

select cron.schedule('kaibot_trim_logs', '17 7 * * *', 'select kaibot.trim_operational_logs()');
