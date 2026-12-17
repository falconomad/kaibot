-- 0058: a narrow sign-in for the calendar writer; the service key can no longer write the owner or helper tables
-- (#838, M22 ticket 10B.5; third engine audit O-11). After 0002 (kaibot.owner), 0038 (the helper role) and 0054 (the
-- earnings calendar). Independent of 0057 (#852: the heartbeat watcher's own narrow read, kb_monitor_engine, which is
-- the watcher half of O-11). Status (applied or pending): docs/ops/migrations_pending.md.
--
-- Why. The Supabase service key bypasses every policy: with it a process can insert a command, take the engine
-- lease, keep the engine's heartbeat fresh while the engine is dead, or replace the owner. The Alpha Vantage job
-- (scripts/fetch_av_earnings.py) held it only to upsert a display-only table.
--
-- 1) public.kb_helper_calendar_refresh(p_rows jsonb, p_fetched_at timestamptz default now()): the helper only
--    (kaibot.is_helper(), 0038), at most 5000 rows a call. It runs 0054's kaibot.earnings_calendar_refresh unchanged
--    (upsert, then prune past report dates of that one table) and returns its answer. The job uses it as soon as
--    helper.env exists (docs/ops/helper_role.md) and the call works; until then it keeps writing with the service
--    key through 0054's function, so the Home card never goes stale (execute on it stays with service_role).
-- 2) service_role loses insert, update, delete and truncate on kaibot.owner and kaibot.helper (select stays). The
--    owner is claimed by kb_claim_owner (0002, a definer function) and helpers are listed in the SQL editor: no
--    process ever wrote these tables with the service key, so nothing that runs changes.
--
-- Additive except the revokes of 2): create or replace function, revoke and grant. No row is written or deleted. Any
-- time, also while the engine runs (the engine never writes the owner or helper tables).
--
-- Check after applying (read-only):
--   select has_table_privilege('service_role', 'kaibot.owner', 'insert');                                     -- false
--   select has_table_privilege('service_role', 'kaibot.helper', 'insert');                                    -- false
--   select has_function_privilege('anon', 'public.kb_helper_calendar_refresh(jsonb, timestamptz)', 'execute'); -- false
--   select has_function_privilege('authenticated', 'public.kb_helper_calendar_refresh(jsonb, timestamptz)', 'execute'); -- true

-- #1519 (audit 6 B6-3): refuses to run over a database that already has a later migration, so re-running this
-- file can never put back older function bodies (docs/ops/migrations_pending.md, "Never").
do $kb_level$
declare lvl integer;
begin
  if to_regprocedure('public.kb_schema_level()') is not null then
    execute 'select public.kb_schema_level()' into lvl;
    if lvl > 58 then
      raise exception '0058 is older than this database (schema level %): an applied migration is never run again (#1519)', lvl;
    end if;
  end if;
end
$kb_level$;

create or replace function public.kb_helper_calendar_refresh(p_rows jsonb, p_fetched_at timestamptz default now())
returns jsonb
language plpgsql volatile security definer set search_path = '' as $$
begin
  if not kaibot.is_helper() then raise exception 'not authorised' using errcode = '42501'; end if;
  if jsonb_typeof(coalesce(p_rows, '[]'::jsonb)) = 'array' and jsonb_array_length(p_rows) > 5000 then
    raise exception 'at most 5000 rows a call' using errcode = '22023';
  end if;
  return kaibot.earnings_calendar_refresh(p_rows, p_fetched_at);
end $$;
revoke all on function public.kb_helper_calendar_refresh(jsonb, timestamptz) from public, anon, service_role;
grant execute on function public.kb_helper_calendar_refresh(jsonb, timestamptz) to authenticated;

-- the service key can no longer replace the owner or list itself a helper
revoke insert, update, delete, truncate on kaibot.owner from service_role;
revoke insert, update, delete, truncate on kaibot.helper from service_role;
