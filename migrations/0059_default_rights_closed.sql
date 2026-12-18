-- 0059: new functions are closed by default, and pg_net's schema is closed to the API roles (third audit O-16,
-- ticket 14.5, #892; the hand-off of PR #915).
--
-- Status (applied or pending): docs/ops/migrations_pending.md.
-- Production migrations are the stakeholder's (or Product on his word). Independent of every other migration.
-- Any time, also while the engine runs. Changes no trading behaviour and no existing function's rights.
--
-- Why. Supabase's `postgres` role grants EXECUTE on every new function in `public` to `anon` and `authenticated`
-- (its default privileges), and Postgres grants EXECUTE on a new function to PUBLIC. So every migration revokes by
-- hand, and one forgotten revoke would open a function to the internet. pg_net's schema `net` is usable by `anon`
-- and `authenticated`, and both may execute `net.http_post`. The schema is not exposed through the API today, so
-- that is defence in depth.
--
-- 1. Default privileges of `postgres` (only objects created after this; nothing existing changes):
--    - no EXECUTE for `anon` and `authenticated` on new functions in `public` (Supabase's per-schema default);
--    - no EXECUTE for PUBLIC on new functions anywhere (Postgres's built-in default, global by nature);
--    - EXECUTE for `service_role` on new functions in `public` and `kaibot` stays, explicitly (it came through
--      PUBLIC in `kaibot` before; the engine's key must keep reaching what a migration gives it).
--    A migration that wants a new function callable by `authenticated` or `anon` must now grant it. That is what
--    every migration since 0002 does already; one that forgets fails closed, never open.
-- 2. `net`: no USAGE and no EXECUTE for `anon` and `authenticated`. The dead-man's pings run inside definer
--    functions owned by `postgres` and are not affected.
--    In Supabase the `net` objects belong to `supabase_admin`. A revoke run as `postgres` may only warn "no
--    privileges could be revoked" and change nothing. The block at the end says which way it went (a NOTICE) and
--    never fails. If the check below is still true, pg_net has to move out of `public` (docs/ops/hygiene.md).
--
-- Check after applying (read-only):
--   select has_function_privilege('anon', 'net.http_post(text,jsonb,jsonb,jsonb,integer)', 'execute');   -- false
--   select has_schema_privilege('anon', 'net', 'usage');                                                 -- false
--   select defaclrole::regrole, defaclnamespace::regnamespace, defaclacl from pg_default_acl
--    where defaclobjtype = 'f';  -- anon and authenticated in no row; service_role in the public and kaibot rows

-- #1519 (audit 6 B6-3): refuses to run over a database that already has a later migration, so re-running this
-- file can never put back older function bodies (docs/ops/migrations_pending.md, "Never").
do $kb_level$
declare lvl integer;
begin
  if to_regprocedure('public.kb_schema_level()') is not null then
    execute 'select public.kb_schema_level()' into lvl;
    if lvl > 59 then
      raise exception '0059 is older than this database (schema level %): an applied migration is never run again (#1519)', lvl;
    end if;
  end if;
end
$kb_level$;

alter default privileges for role postgres in schema public revoke execute on functions from anon, authenticated;
alter default privileges for role postgres revoke execute on functions from public;
alter default privileges for role postgres in schema public grant execute on functions to service_role;
alter default privileges for role postgres in schema kaibot grant execute on functions to service_role;

revoke execute on all functions in schema net from anon, authenticated;
revoke usage on schema net from anon, authenticated;

do $$
declare
  open_fn int;
  open_schema boolean;
begin
  select count(*) into open_fn from pg_proc p join pg_namespace n on n.oid = p.pronamespace
   where n.nspname = 'net' and (has_function_privilege('anon', p.oid, 'execute')
                                or has_function_privilege('authenticated', p.oid, 'execute'));
  select has_schema_privilege('anon', 'net', 'usage') or has_schema_privilege('authenticated', 'net', 'usage')
    into open_schema;
  if open_fn > 0 or open_schema then
    raise notice '0059: net is still open to anon or authenticated (% functions, schema usage %): its objects '
                 'are not postgres''s here; see docs/ops/hygiene.md (move pg_net out of public)', open_fn, open_schema;
  else
    raise notice '0059: net is closed to anon and authenticated';
  end if;
end $$;
