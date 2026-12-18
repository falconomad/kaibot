-- 0077: a change record for production (#1258, audit 4 O-9). After 0001 (kaibot.heartbeat), 0045 (the invite
-- triggers on auth.users) and 0061 (kaibot.is_owner with the second factor).
-- Status (applied or pending): docs/ops/migrations_pending.md.
--
-- Why. Migrations, engine code changes and accounts changed production with no trail a second person can read: an
-- account was created, confirmed and deleted on 12 Dec 2026 between 09:18 and 09:22 UTC and nothing recorded it;
-- the migration record is a markdown file that went stale within hours (O-14). This adds one append-only table that
-- the database writes itself, from the three places where production changes, so no script and no key is needed:
--
-- 1) kaibot.change_log (id, at, kind, what, actor, link, detail): RLS on, no privilege for anon, authenticated or
--    service_role; triggers refuse every update, delete and truncate (as 0015's trial registry). Rows are written
--    only by the security-definer functions below.
-- 2) kind 'migration': a trigger on supabase_migrations.schema_migrations, the history row that Supabase's
--    `apply_migration` and `supabase db push` write. One row per applied migration ("migration 0077_change_log
--    applied"), actor = the session's role. Attached by kaibot.change_log_attach(), which this file calls: when the
--    history table does not exist, or the role applying this file may not put a trigger on it, it says so in a
--    NOTICE and returns the reason; nothing fails. A file applied with psql writes no history row: then the one who
--    applies it adds the row by hand (3).
-- 3) kind 'note': kaibot.change_log_add(kind, what, link, detail), for the one who applies a change by hand (the
--    migration applied with psql, a pin by hand, a setting in a dashboard). postgres only: no API role may call it.
-- 4) kind 'code': a trigger on kaibot.heartbeat. When the engine's beat names a different `code_sha` than the last
--    'code' row ("rel-20261214-1@abcdef12", or a bare sha on a hand start), one row: "engine runs <new> (was
--    <old>)". This is the release record: the Mac's auto-release job and `release.sh --latest` change the code only
--    through a restart, and the restarted engine's first beat writes the row. Nothing runs on the other beats (the
--    trigger's WHEN compares the old and the new code_sha).
-- 5) kind 'account': a trigger on auth.users, after insert and after delete: "account created <id>" / "account
--    deleted <id>", actor = the session's role (supabase_auth_admin for sign-ups and the dashboard). The id only,
--    never the email address.
-- 6) public.kb_change_log(p_limit): the owner reads the newest rows (Health page). Owner only.
--
-- Every trigger function catches its own errors (a WARNING, never an exception): a change record must never stop a
-- heartbeat, a sign-up or a migration.
--
-- Additive: one new table, new functions and three triggers; nothing existing changes. Any time, also while the engine
-- runs (the heartbeat trigger only adds a row when the code changes). Changes no trading behaviour.
--
-- Check after applying (read-only):
--   select kaibot.change_log_attach();                           -- 'attached' or 'already attached'
--   select kind, what, actor from kaibot.change_log order by id;  -- 'migration' 0077 (when applied by apply_migration)
--   select has_table_privilege('service_role', 'kaibot.change_log', 'insert');           -- false
--   select has_function_privilege('anon', 'public.kb_change_log(integer)', 'execute');  -- false
--   select has_function_privilege('service_role', 'kaibot.change_log_add(text, text, text, jsonb)', 'execute'); -- false

-- #1519 (audit 6 B6-3): refuses to run over a database that already has a later migration, so re-running this
-- file can never put back older function bodies (docs/ops/migrations_pending.md, "Never").
do $kb_level$
declare lvl integer;
begin
  if to_regprocedure('public.kb_schema_level()') is not null then
    execute 'select public.kb_schema_level()' into lvl;
    if lvl > 77 then
      raise exception '0077 is older than this database (schema level %): an applied migration is never run again (#1519)', lvl;
    end if;
  end if;
end
$kb_level$;

create table if not exists kaibot.change_log (
  id     bigint generated always as identity primary key,
  at     timestamptz not null default clock_timestamp(),
  kind   text not null check (kind in ('migration', 'code', 'account', 'note')),
  what   text not null check (length(what) between 1 and 500),
  actor  text not null,
  link   text check (link is null or (link ~ '^https://' and length(link) <= 500)),
  detail jsonb not null default '{}'::jsonb check (jsonb_typeof(detail) = 'object')
);
create index if not exists change_log_kind_id on kaibot.change_log (kind, id desc);
alter table kaibot.change_log enable row level security;
revoke all on table kaibot.change_log from public, anon, authenticated, service_role;

create or replace function kaibot.change_log_forbid() returns trigger
language plpgsql set search_path = '' as $$
begin
  raise exception 'kaibot.change_log is append-only (#1258: a change that was made stays recorded)'
    using errcode = '42501';
end $$;
drop trigger if exists change_log_append_only on kaibot.change_log;
create trigger change_log_append_only before update or delete on kaibot.change_log
  for each row execute function kaibot.change_log_forbid();
drop trigger if exists change_log_no_truncate on kaibot.change_log;
create trigger change_log_no_truncate before truncate on kaibot.change_log
  for each statement execute function kaibot.change_log_forbid();

-- who: a name set for the session (`set kaibot.actor = 'product'`), else the API role of the request, else the role
create or replace function kaibot.change_log_actor() returns text
language plpgsql stable set search_path = '' as $$
declare
  v_role text;
begin
  begin
    v_role := nullif(current_setting('request.jwt.claims', true), '')::jsonb ->> 'role';
  exception when others then
    v_role := null;
  end;
  return left(coalesce(nullif(current_setting('kaibot.actor', true), ''), v_role, session_user::text), 100);
end $$;
revoke all on function kaibot.change_log_actor() from public, anon, authenticated, service_role;

create or replace function kaibot.change_log_add(p_kind text, p_what text, p_link text default null,
                                                 p_detail jsonb default '{}'::jsonb)
returns bigint
language plpgsql volatile security definer set search_path = '' as $$
declare
  v_id bigint;
begin
  insert into kaibot.change_log (kind, what, actor, link, detail)
  values (p_kind, left(p_what, 500), kaibot.change_log_actor(), p_link, coalesce(p_detail, '{}'::jsonb))
  returning id into v_id;
  return v_id;
end $$;
revoke all on function kaibot.change_log_add(text, text, text, jsonb) from public, anon, authenticated, service_role;

-- 2) migrations: one row per history row
create or replace function kaibot.change_log_on_migration() returns trigger
language plpgsql security definer set search_path = '' as $$
declare
  v_row jsonb := to_jsonb(new);
  v_name text := coalesce(nullif(v_row ->> 'name', ''), v_row ->> 'version', '?');
begin
  perform kaibot.change_log_add('migration', 'migration ' || v_name || ' applied', null,
                                jsonb_build_object('version', v_row ->> 'version', 'name', v_row ->> 'name'));
  return null;
exception when others then
  raise warning 'change_log: migration % not recorded (%)', v_name, sqlerrm;
  return null;
end $$;
revoke all on function kaibot.change_log_on_migration() from public, anon, authenticated, service_role;

create or replace function kaibot.change_log_attach() returns text
language plpgsql volatile set search_path = '' as $$
begin
  if to_regclass('supabase_migrations.schema_migrations') is null then
    raise notice 'change_log: supabase_migrations.schema_migrations does not exist; migrations are recorded by hand';
    return 'no history table';
  end if;
  if exists (select 1 from pg_trigger
              where tgname = 'kaibot_change_log' and tgrelid = 'supabase_migrations.schema_migrations'::regclass) then
    return 'already attached';
  end if;
  begin
    create trigger kaibot_change_log after insert on supabase_migrations.schema_migrations
      for each row execute function kaibot.change_log_on_migration();
  exception when insufficient_privilege then
    raise notice 'change_log: % may not put a trigger on the history table; migrations are recorded by hand',
      current_user;
    return 'not permitted';
  end;
  return 'attached';
end $$;
revoke all on function kaibot.change_log_attach() from public, anon, authenticated, service_role;
select kaibot.change_log_attach();

-- 4) the engine's code: one row when the beat names another code_sha than the last 'code' row
create or replace function kaibot.change_log_on_code() returns trigger
language plpgsql security definer set search_path = '' as $$
declare
  v_code text := nullif(btrim(new.detail ->> 'code_sha'), '');
  v_was text;
  v_link text;
begin
  if v_code is null then return null; end if;
  select c.detail ->> 'code_sha' into v_was from kaibot.change_log c where c.kind = 'code' order by c.id desc limit 1;
  if v_was is not distinct from v_code then return null; end if;
  if v_code ~ '^rel-[0-9]{8}-[0-9]+(@|$)' then
    v_link := 'https://github.com/falconomad/kaibot/tree/' || substring(v_code from '^(rel-[0-9]{8}-[0-9]+)');
  elsif v_code ~ '^[0-9a-f]{7,40}$' then
    v_link := 'https://github.com/falconomad/kaibot/commit/' || v_code;
  end if;
  perform kaibot.change_log_add('code', left('engine runs ' || v_code || coalesce(' (was ' || v_was || ')', ''), 500),
                                v_link, jsonb_build_object('code_sha', v_code, 'was', v_was,
                                                           'host', new.detail ->> 'host'));
  return null;
exception when others then
  raise warning 'change_log: code % not recorded (%)', v_code, sqlerrm;
  return null;
end $$;
revoke all on function kaibot.change_log_on_code() from public, anon, authenticated, service_role;
drop trigger if exists kaibot_change_log_code_new on kaibot.heartbeat;
create trigger kaibot_change_log_code_new after insert on kaibot.heartbeat
  for each row when (new.process = 'engine') execute function kaibot.change_log_on_code();
drop trigger if exists kaibot_change_log_code on kaibot.heartbeat;
create trigger kaibot_change_log_code after update on kaibot.heartbeat
  for each row when (new.process = 'engine'
                     and (new.detail ->> 'code_sha') is distinct from (old.detail ->> 'code_sha'))
  execute function kaibot.change_log_on_code();

-- 5) accounts: created and deleted, by id
create or replace function kaibot.change_log_on_account() returns trigger
language plpgsql security definer set search_path = '' as $$
declare
  v_id uuid := case when tg_op = 'DELETE' then old.id else new.id end;
begin
  perform kaibot.change_log_add('account',
                                'account ' || case when tg_op = 'DELETE' then 'deleted ' else 'created ' end || v_id,
                                null, jsonb_build_object('user_id', v_id, 'op', lower(tg_op)));
  return null;
exception when others then
  raise warning 'change_log: account % not recorded (%)', v_id, sqlerrm;
  return null;
end $$;
revoke all on function kaibot.change_log_on_account() from public, anon, authenticated, service_role;
do $$ begin
  if not exists (select 1 from pg_trigger where tgname = 'kaibot_change_log_account' and tgrelid = 'auth.users'::regclass) then
    create trigger kaibot_change_log_account after insert or delete on auth.users
      for each row execute function kaibot.change_log_on_account();
  end if;
exception when insufficient_privilege then
  raise notice 'change_log: % may not put a trigger on auth.users; accounts are not recorded', current_user;
end $$;

-- 6) the owner reads the newest rows
create or replace function public.kb_change_log(p_limit integer default 50)
returns jsonb
language plpgsql stable security definer set search_path = '' as $$
begin
  if not kaibot.is_owner() then raise exception 'not authorised' using errcode = '42501'; end if;
  return coalesce((select jsonb_agg(jsonb_build_object('id', c.id, 'at', c.at, 'kind', c.kind, 'what', c.what,
                                                       'actor', c.actor, 'link', c.link) order by c.id desc)
                     from (select * from kaibot.change_log
                            order by id desc limit greatest(1, least(coalesce(p_limit, 50), 500))) c), '[]'::jsonb);
end $$;
revoke all on function public.kb_change_log(integer) from public, anon, service_role;
grant execute on function public.kb_change_log(integer) to authenticated;
