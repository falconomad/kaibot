-- 0069: the schema level counts only an unbroken run of applied migrations (#1253, audit 4 O-4).
--
-- Status (applied or pending): docs/ops/migrations_pending.md.
-- Production migrations are the stakeholder's (or Product on his word). After 0066 (it replaces 0066's function).
-- Any time, also while the engine runs. Changes no trading behaviour and no table.
--
-- Why. 0066's `kb_schema_level()` answers the highest number in Supabase's history table. Production applies out
-- of order (12 Dec 2026: 0061-0064 and 0066 applied, 0060 and 0065 not), so it answered 66 while 0060 and 0065 were
-- missing, and the release gate (`scripts/auto_release.py`: required <= level) would promote a release that needs
-- 0065. From this migration on it answers the highest number N such that every number from 0022 to N has a row:
-- a missing migration below N cannot hide behind a later one.
--
-- Why from 0022. The history's early rows carry no number in their names (0001-0008 and 0014-0021, written by the
-- Supabase dashboard; scripts/migration_record_check.py ALIASES): this function cannot place them, and they are all
-- applied (migrations_pending.md). 0022 is the first number after the last of them. A row counts in both forms
-- 0066 counted: the leading four digits of its name (`0061_mfa_aal2_owner_helper`) or a bare-number version (`0040`).
-- No numbered row at 0022 or above: the highest numbered row (as 0066). Null when the table is missing or has no
-- numbered row (the caller refuses: fail closed). A migration applied with psql writes no history row, so the level
-- stops below it until its row is recorded (scripts/backfill_migration_history.sql): fail closed again.
--
-- Effect on 12 Dec 2026's production: the answer falls from 66 to 59 until 0060 and 0065 are applied (or until the
-- record shows they will never be). Every release tag that names `required-migration: 0066` is skipped until then:
-- apply 0060 and 0065 before or together with this file.
--
-- Same name, signature, owner, rights and comment pattern as 0066: SECURITY DEFINER, empty search_path, EXECUTE for
-- anon (the auto-release job's publishable key) and service_role (`--check`), not for authenticated.
--
-- Check after applying (read-only):
--   select public.kb_schema_level();   -- 59 while 0060 is missing; the highest applied number once none is missing
--   select has_function_privilege('anon', 'public.kb_schema_level()', 'execute');            -- true
--   select has_function_privilege('authenticated', 'public.kb_schema_level()', 'execute');   -- false

-- #1519 (audit 6 B6-3): refuses to run over a database that already has a later migration, so re-running this
-- file can never put back older function bodies (docs/ops/migrations_pending.md, "Never").
do $kb_level$
declare lvl integer;
begin
  if to_regprocedure('public.kb_schema_level()') is not null then
    execute 'select public.kb_schema_level()' into lvl;
    if lvl > 69 then
      raise exception '0069 is older than this database (schema level %): an applied migration is never run again (#1519)', lvl;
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
    with nums as (
      select distinct n from (
        select substring(name from '^([0-9]{4})_')::int as n from supabase_migrations.schema_migrations
        union all
        select substring(version from '^([0-9]{4})$')::int from supabase_migrations.schema_migrations
      ) s where n is not null
    ), top as (select max(n) as m from nums)
    select case
      when (select m from top) is null then null
      else coalesce(
        (select min(g) - 1 from generate_series(22, (select m from top)) g where g not in (select n from nums)),
        (select m from top))
    end$q$ into v;
  return v;
end $$;

revoke all on function public.kb_schema_level() from public, anon, authenticated;
grant execute on function public.kb_schema_level() to anon, service_role;

comment on function public.kb_schema_level() is
  'Highest migration number N with a history row for every number from 0022 to N (null: unknown). #1145, #1253.';
