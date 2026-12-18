-- 0092: the change log records every change to an account's second factor (#1588, audit 6 B6-8).
--
-- Status (applied or pending): docs/ops/migrations_pending.md.
-- Production migrations are the stakeholder's (or Product on his word). After 0061 (the second-factor rule) and 0077
-- (kaibot.change_log). Any time, also while the engine runs (the engine never touches auth). Additive.
--
-- Why. The owner functions accept "aal2, or no verified factor" (0061's kaibot.mfa_ok). If the owner's TOTP factor
-- is removed (by the owner, or by whoever holds the service key through Supabase Auth's admin API), every owner
-- function accepts a password-only session again, and nothing recorded it: 0077 logs accounts created and deleted,
-- not factors. Now a trigger on auth.mfa_factors writes one 'account' row per factor added, verified, changed or
-- removed: "second factor removed for account <id> (owner)". The id and the role (owner, helper, member) only; never
-- a secret, a phone number or the factor's name. The owner reads it on the Health page (kb_change_log, 0077).
--
-- As 0077's other triggers: the function catches its own errors (a WARNING), so a sign-in or an enrolment never
-- fails because of the log; when the role applying this file may not put a trigger on auth.mfa_factors, a NOTICE
-- says so and nothing fails (then the factor changes are not recorded: check below).
--
-- One new function and one trigger; no row, table, or existing function changes; no delete, drop or truncate.
-- Changes no trading behaviour.
--
-- Check after applying (read-only):
--   select count(*) from pg_trigger where tgname = 'kaibot_change_log_mfa' and tgrelid = 'auth.mfa_factors'::regclass; -- 1
--   select has_function_privilege('authenticated', 'kaibot.change_log_on_mfa_factor()', 'execute');                     -- false

-- #1519 (audit 6 B6-3): refuses to run over a database that already has a later migration, so re-running this
-- file can never put back older function bodies (docs/ops/migrations_pending.md, "Never").
do $kb_level$
declare lvl integer;
begin
  if to_regprocedure('public.kb_schema_level()') is not null then
    execute 'select public.kb_schema_level()' into lvl;
    if lvl > 92 then
      raise exception '0092 is older than this database (schema level %): an applied migration is never run again (#1519)', lvl;
    end if;
  end if;
end
$kb_level$;

create or replace function kaibot.change_log_on_mfa_factor() returns trigger
language plpgsql security definer set search_path = '' as $$
declare
  v_user uuid := case when tg_op = 'DELETE' then old.user_id else new.user_id end;
  v_status text := case when tg_op = 'DELETE' then old.status::text else new.status::text end;
  v_was text := case when tg_op = 'UPDATE' then old.status::text end;
  v_what text;
  v_role text;
begin
  v_what := case
    when tg_op = 'DELETE' then 'removed'
    when tg_op = 'INSERT' then 'added (' || v_status || ')'
    when v_status = 'verified' and v_was is distinct from 'verified' then 'verified'
    else 'changed (' || coalesce(v_was, '?') || ' to ' || v_status || ')' end;
  v_role := case when exists (select 1 from kaibot.owner o where o.user_id = v_user) then 'owner'
                 when exists (select 1 from kaibot.helper h where h.user_id = v_user) then 'helper'
                 else 'member' end;
  perform kaibot.change_log_add('account', 'second factor ' || v_what || ' for account ' || v_user || ' (' || v_role || ')',
                                null, jsonb_build_object('user_id', v_user, 'op', lower(tg_op), 'status', v_status,
                                                         'was', v_was, 'role', v_role));
  return null;
exception when others then
  raise warning 'change_log: second factor change of % not recorded (%)', v_user, sqlerrm;
  return null;
end $$;
revoke all on function kaibot.change_log_on_mfa_factor() from public, anon, authenticated, service_role;

do $$ begin
  if not exists (select 1 from pg_trigger where tgname = 'kaibot_change_log_mfa'
                  and tgrelid = 'auth.mfa_factors'::regclass) then
    create trigger kaibot_change_log_mfa after insert or delete or update of status on auth.mfa_factors
      for each row execute function kaibot.change_log_on_mfa_factor();
  end if;
exception when insufficient_privilege then
  raise notice 'change_log: % may not put a trigger on auth.mfa_factors; second-factor changes are not recorded',
               current_user;
end $$;
