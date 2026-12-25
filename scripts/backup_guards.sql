-- R2-OPS-1: Kaibo's own triggers and policies on tables of other schemas, as SQL, one statement a line (backup_local.sh
-- writes it as supabase/guards.sql.gz). A dump of kaibot and public holds none of them, and without them a restored
-- database lets anyone sign up. One read-only query; psql runs it with -At. Load it after the dump and its rights:
-- - every trigger whose function is in kaibot (on auth.users and auth.mfa_factors: 0045, 0077, 0092);
-- - every policy named "kb ..." (on realtime.messages: 0032, 0038, 0061), created only when it is not there yet.
-- The two of the invites come first, so that nothing before them can stop them from loading.
-- Never drop or alter: the postgres role of a Supabase project does not own these tables.
-- No search path, so that every name in the answer says its schema.
set search_path = '';
select line from (
  select case when t.tgname like 'kaibot_invite%' then 1 else 2 end as ord, t.tgrelid::regclass::text as tab, t.tgname::text as name,
         regexp_replace(pg_get_triggerdef(t.oid), '^CREATE TRIGGER', 'CREATE OR REPLACE TRIGGER') || ';' as line
    from pg_trigger t join pg_class c on c.oid = t.tgrelid join pg_namespace n on n.oid = c.relnamespace
    join pg_proc p on p.oid = t.tgfoid join pg_namespace f on f.oid = p.pronamespace
   where not t.tgisinternal and t.tgenabled <> 'D' and f.nspname = 'kaibot' and n.nspname not in ('kaibot', 'public')
  union all
  select 3, format('%I.%I', schemaname, tablename), policyname::text,
         format('do $kb$ begin if not exists (select 1 from pg_policies where schemaname = %L and tablename = %L and '
                'policyname = %L) then ', schemaname, tablename, policyname)
         || translate(format('create policy %I on %I.%I as %s for %s to %s', policyname, schemaname, tablename, permissive, cmd,
                   (select string_agg(case when r = 'public' then 'public' else quote_ident(r) end, ', ')
                      from unnest(roles) r))
         || coalesce(' using (' || qual || ')', '') || coalesce(' with check (' || with_check || ')', ''), E'\n', ' ')
         || '; end if; end $kb$;'
    from pg_policies where policyname like 'kb %' and schemaname not in ('kaibot', 'public')
) x order by ord, tab, name
