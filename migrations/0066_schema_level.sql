-- 0066: the production schema's level, for the release gate (#1145; final platforms audit G1).
--
-- Status (applied or pending): docs/ops/migrations_pending.md.
-- Production migrations are the stakeholder's (or Product on his word). Independent of every other migration.
-- Any time, also while the engine runs. Changes no trading behaviour and no existing object.
--
-- Why. Production migrations are applied by hand, and the Mac's auto-release job pins and restarts the newest
-- release unattended. A release whose code needs a migration nobody applied yet could be promoted overnight. The
-- engine now declares the highest migration number it needs (`kaibot.engine.schema.REQUIRED_MIGRATION`), the release
-- workflow writes it into the tag (`required-migration: NNNN`), and `scripts/auto_release.py` skips a tag whose
-- number is above this function's answer (`python -m kaibot.engine --check` shows the same comparison).
--
-- What it adds: `public.kb_schema_level()` returns the highest migration number recorded in Supabase's history table
-- `supabase_migrations.schema_migrations`: the leading four digits of a row's name (`0061_mfa_aal2_owner_helper`)
-- or of its version when the version is the bare number (`0040`). The early unnumbered rows never hold the highest
-- number. Null when the table is missing or has no numbered row (the caller then refuses: fail closed). Read-only,
-- SECURITY DEFINER (the API roles have no right on `supabase_migrations`), an empty search_path.
-- EXECUTE for `service_role` (the engine's key: `--check`) and `anon` (the auto-release job reads it with the
-- project's publishable key, as heartbeat_watch.py reads kb_monitor_engine: no secret on the job's path). It answers
-- one integer that the public repository's migrations/ folder already implies, nothing else.
--
-- Note: the highest number, not "every number up to it". A gap (0060 is pending while 0061-0063 are applied) is
-- not seen here; docs/ops/migrations_pending.md and the weekly comparison (#888) keep the gaps.
--
-- Check after applying (read-only):
--   select public.kb_schema_level();                                                                  -- 64
--   select has_function_privilege('anon', 'public.kb_schema_level()', 'execute');                     -- true
--   select has_function_privilege('authenticated', 'public.kb_schema_level()', 'execute');            -- false

-- #1519 (audit 6 B6-3): refuses to run over a database that already has a later migration, so re-running this
-- file can never put back older function bodies (docs/ops/migrations_pending.md, "Never").
do $kb_level$
declare lvl integer;
begin
  if to_regprocedure('public.kb_schema_level()') is not null then
    execute 'select public.kb_schema_level()' into lvl;
    if lvl > 66 then
      raise exception '0066 is older than this database (schema level %): an applied migration is never run again (#1519)', lvl;
    end if;
  end if;
end
$kb_level$;

create or replace function public.kb_schema_level() returns integer
language plpgsql stable security definer set search_path = '' as $$
declare
  v integer;
begin
  if to_regclass('supabase_migrations.schema_migrations') is null then
    return null;
  end if;
  execute $q$
    select max(n)::int from (
      select substring(name from '^([0-9]{4})_')::int as n from supabase_migrations.schema_migrations
      union all
      select substring(version from '^([0-9]{4})$')::int from supabase_migrations.schema_migrations
    ) s$q$ into v;
  return v;
end $$;

revoke all on function public.kb_schema_level() from public, anon, authenticated;
grant execute on function public.kb_schema_level() to anon, service_role;

comment on function public.kb_schema_level() is
  'Highest migration number in supabase_migrations.schema_migrations (null: unknown). Release gate, #1145.';
