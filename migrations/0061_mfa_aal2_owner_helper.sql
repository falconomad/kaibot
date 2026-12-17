-- 0061: the database asks for the second factor (aal2) on the owner's and the helpers' paths, for every account that
-- has a verified TOTP factor (#998, follow-up to #997 / #892; the plan in docs/ops/mfa.md, "Make the database require
-- aal2").
--
-- Status (applied or pending): docs/ops/migrations_pending.md.
-- Production migrations are the stakeholder's (or Product on his word). After 0002, 0011, 0032 and 0038. Product
-- applies it outside 09:30-16:00 ET, and only after the owner has signed in once with the code (the session is then
-- aal2). Changes no trading behaviour: the engine signs in as `service_role`, which calls none of the functions
-- changed here and is not named by the new policy.
--
-- Why. Since #997 the dashboard asks for the 6-digit code when the account has a verified factor, but the database did
-- not: a stolen email link gave an `aal1` token that every owner function accepted. Now:
-- - `kaibot.mfa_ok()` is true when the token's `aal` claim is `aal2`, or when the signed-in user has no verified factor
--   in `auth.mfa_factors` (a helper or an account without an app works as before; an unfinished enrolment does not
--   count). No user (service_role, anon, cron) has no factor, so it is true for them too.
-- - `kaibot.is_owner()` and `kaibot.is_helper()` are their old test `and kaibot.mfa_ok()`. Every `kb_*` function is a
--   security definer gated on one of them (directly, through `kaibot.owner_run()`, `kaibot.can_invite()`, or the
--   realtime wrappers `kb_price_stream_reader` / `kb_price_stream_sender`), so this is the one place to add it.
-- - `kaibot.owner_run()` checks `kaibot.mfa_ok()` itself as well, so a later change to is_owner cannot drop it there.
-- - The one table the dashboard reads directly is `realtime.messages` (the private `kb:prices` channel); it gets a
--   restrictive policy "kb mfa required" for `authenticated` (Supabase's "Enforce MFA for users who have enrolled").
--   So does any other table in `public`, `kaibot` or `realtime` with RLS on that `authenticated` holds a privilege
--   on (none other in the repo's schema; the loop covers a production-only grant, and says which tables it took).
--   The policy calls `public.kb_mfa_ok()`, a definer wrapper: `authenticated` has no USAGE on schema `kaibot`.
-- - `kb_invite_check` (the only `anon` function) is unchanged. Member-only functions (`kb_me`, ticker lists by uid,
--   `kb_profile_repair`) are not owner or helper paths and are unchanged.
--
-- Guard: the migration stops (and changes nothing) if the role applying it cannot read `auth.mfa_factors`, because
-- then every owner check would fail with "permission denied" instead of answering.
--
-- Check after applying (read-only):
--   select pg_get_functiondef('kaibot.is_owner()'::regprocedure) ~ 'mfa_ok'
--      and pg_get_functiondef('kaibot.is_helper()'::regprocedure) ~ 'mfa_ok'
--      and pg_get_functiondef('kaibot.owner_run(bigint)'::regprocedure) ~ 'mfa_ok';             -- true
--   select has_function_privilege('authenticated', 'kaibot.mfa_ok()', 'execute'),
--          has_function_privilege('anon', 'public.kb_mfa_ok()', 'execute'),
--          has_function_privilege('authenticated', 'public.kb_mfa_ok()', 'execute');            -- f | f | t
--   select schemaname, tablename, permissive, roles, cmd from pg_policies where policyname = 'kb mfa required';
--     -- realtime | messages | RESTRICTIVE | {authenticated} | ALL (plus any table the NOTICE named)
--   select count(*) from auth.mfa_factors f join kaibot.owner o using (user_id) where f.status = 'verified';  -- 1
--   select count(*) from auth.mfa_factors f join kaibot.helper h using (user_id) where f.status = 'verified'; -- 0
--     (a helper with a verified factor would need aal2, which the relay's password sign-in never has)
--   select has_function_privilege('service_role', 'kaibot.is_owner()', 'execute');           -- false (as before)

-- #1519 (audit 6 B6-3): refuses to run over a database that already has a later migration, so re-running this
-- file can never put back older function bodies (docs/ops/migrations_pending.md, "Never").
do $kb_level$
declare lvl integer;
begin
  if to_regprocedure('public.kb_schema_level()') is not null then
    execute 'select public.kb_schema_level()' into lvl;
    if lvl > 61 then
      raise exception '0061 is older than this database (schema level %): an applied migration is never run again (#1519)', lvl;
    end if;
  end if;
end
$kb_level$;

do $$ begin
  if not has_table_privilege(current_user, 'auth.mfa_factors', 'select') then
    raise exception '0061: % cannot read auth.mfa_factors; nothing changed', current_user;
  end if;
end $$;

create or replace function kaibot.mfa_ok() returns boolean
language sql stable security definer set search_path = '' as $$
  select coalesce((select auth.jwt()) ->> 'aal', 'aal1') = 'aal2'
      or not exists (select 1 from auth.mfa_factors f
                      where f.user_id = (select auth.uid()) and f.status = 'verified');
$$;
revoke all on function kaibot.mfa_ok() from public, anon, authenticated;

-- for policies, which run as the reader (no USAGE on kaibot); answers only about the caller's own session
create or replace function public.kb_mfa_ok() returns boolean
language sql stable security definer set search_path = '' as $$
  select kaibot.mfa_ok();
$$;
revoke all on function public.kb_mfa_ok() from public, anon;
grant execute on function public.kb_mfa_ok() to authenticated;

create or replace function kaibot.is_owner() returns boolean
language sql stable security definer set search_path = '' as $$
  select exists (select 1 from kaibot.owner where user_id = (select auth.uid()))
     and kaibot.mfa_ok();
$$;
revoke all on function kaibot.is_owner() from public, anon, authenticated;

create or replace function kaibot.is_helper() returns boolean
language sql stable security definer set search_path = '' as $$
  select exists (select 1 from kaibot.helper h where h.user_id = (select auth.uid()))
     and not exists (select 1 from kaibot.owner o where o.user_id = (select auth.uid()))
     and kaibot.mfa_ok();
$$;
revoke all on function kaibot.is_helper() from public, anon, authenticated;

create or replace function kaibot.owner_run(p_run bigint) returns kaibot.run
language plpgsql stable security definer set search_path = '' as $$
declare r kaibot.run;
begin
  if not (kaibot.is_owner() and kaibot.mfa_ok()) then
    raise exception 'not authorised' using errcode = '42501';
  end if;
  select * into r from kaibot.run where id = p_run;
  if r.id is null then raise exception 'no such run' using errcode = '22023'; end if;
  return r;
end $$;
revoke all on function kaibot.owner_run(bigint) from public, anon, authenticated;

-- restrictive: a row passes only if a permissive policy lets it AND this one does
do $$
declare t record;
begin
  for t in
    select c.oid, n.nspname, c.relname from pg_class c join pg_namespace n on n.oid = c.relnamespace
     where n.nspname in ('public', 'kaibot', 'realtime') and c.relkind in ('r', 'p') and c.relrowsecurity
       and not c.relispartition
       and (has_table_privilege('authenticated', c.oid, 'select') or has_table_privilege('authenticated', c.oid, 'insert')
         or has_table_privilege('authenticated', c.oid, 'update') or has_table_privilege('authenticated', c.oid, 'delete'))
     order by 2, 3
  loop
    if not exists (select 1 from pg_policies p where p.schemaname = t.nspname and p.tablename = t.relname
                    and p.policyname = 'kb mfa required') then
      execute format('create policy "kb mfa required" on %I.%I as restrictive for all to authenticated '
                     'using ((select public.kb_mfa_ok())) with check ((select public.kb_mfa_ok()))',
                     t.nspname, t.relname);
    end if;
    raise notice '0061: kb mfa required on %.%', t.nspname, t.relname;
  end loop;
  if not exists (select 1 from pg_policies where schemaname = 'realtime' and tablename = 'messages'
                  and policyname = 'kb mfa required') then
    raise exception '0061: realtime.messages did not get the policy; nothing changed';
  end if;
end $$;
