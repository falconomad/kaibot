-- The engine writes through the Data API with the service_role key (schema `kaibot` is in the exposed schemas).
-- Only service_role gets the schema; anon and authenticated get nothing (the dashboard uses kb_* functions).

-- #1519 (audit 6 B6-3): refuses to run over a database that already has a later migration, so re-running this
-- file can never put back older function bodies (docs/ops/migrations_pending.md, "Never").
do $kb_level$
declare lvl integer;
begin
  if to_regprocedure('public.kb_schema_level()') is not null then
    execute 'select public.kb_schema_level()' into lvl;
    if lvl > 4 then
      raise exception '0004 is older than this database (schema level %): an applied migration is never run again (#1519)', lvl;
    end if;
  end if;
end
$kb_level$;

grant usage on schema kaibot to service_role;
grant select, insert, update, delete on all tables in schema kaibot to service_role;
grant usage, select on all sequences in schema kaibot to service_role;
alter default privileges in schema kaibot grant select, insert, update, delete on tables to service_role;
alter default privileges in schema kaibot grant usage, select on sequences to service_role;
revoke all on schema kaibot from anon, authenticated;
