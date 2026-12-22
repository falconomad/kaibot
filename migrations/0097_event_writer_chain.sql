-- 0097: the event log's hash chains, one per writer (audit 6, E36-8, #1592). Independent of 0087-0096.
-- Status (applied or pending): docs/ops/migrations_pending.md.
--
-- kaibot.event (0001) is append-only and hash-chained (prev_hash, hash), but the engine, the watchdog and every
-- script that writes an event chained on their own cached tip, so one chain forked as soon as two of them wrote,
-- and nothing checked it. With this column each process other than the engine names itself (`writer`: the
-- watchdog "watchdog", a script "<name>:<pid>"; engine/store.Store.event) and chains on its own newest row; the
-- engine's rows keep writer null (one engine at a time, behind the lease; engine/journal.engine_chain_tip).
-- `python -m kaibot.engine.event_chain` checks every writer's chain (links and hashes) and exits 1 on a break.
--
-- Additive: one nullable column and one index. No row is written or changed (the append-only trigger stays);
-- no delete, drop or truncate. Until this is applied the code writes exactly as before (it asks for the column
-- and falls back when PostgREST says it does not exist). Any time, also while the engine runs.
--
-- Checks after applying:
--   select count(*) from information_schema.columns
--    where table_schema = 'kaibot' and table_name = 'event' and column_name = 'writer';          -- 1
--   select to_regclass('kaibot.event_writer_id') is not null;                                   -- true

-- #1519 (audit 6 B6-3): refuses to run over a database that already has a later migration, so re-running this
-- file can never put back older function bodies (docs/ops/migrations_pending.md, "Never").
do $kb_level$
declare lvl integer;
begin
  if to_regprocedure('public.kb_schema_level()') is not null then
    execute 'select public.kb_schema_level()' into lvl;
    if lvl > 97 then
      raise exception '0097 is older than this database (schema level %): an applied migration is never run again (#1519)', lvl;
    end if;
  end if;
end
$kb_level$;

alter table kaibot.event add column if not exists writer text;
comment on column kaibot.event.writer is
  'E36-8 (#1592): the process whose hash chain this row continues (null: the engine). Set once at insert.';
create index if not exists event_writer_id on kaibot.event (writer, id desc);
