-- Record migrations in Supabase's migration history: 0041-0047 (audit 2 ticket 5.6, #686) and 0048-0055 (audit 3
-- O-14, W-16, #888).
--
-- Production has every migration 0001-0055 (docs/ops/migrations_pending.md), but Supabase's history table
-- supabase_migrations.schema_migrations ended at 0040, then again at 0047: those migrations were applied by hand
-- with psql, which writes no history row. This file adds the missing rows, and nothing else. It changes no kaibot
-- object, no function and no data the engine or the dashboard reads; it runs no migration.
--
-- The owner runs it (the stakeholder applies everything on the production database), any time, also while the
-- engine runs. From the repo root, one transaction, stops at the first error:
--
--   PGSERVICE=kaibot-prod psql -X -1 -v ON_ERROR_STOP=1 -P pager=off -f scripts/backfill_migration_history.sql
--
-- (PGSERVICE: the libpq service of docs/ops/migrations_pending.md, "The weekly comparison", the password in
-- ~/.pgpass and never on a command line, audit 3 O-13; psql: brew install libpq.) Product may instead paste
-- the whole file into Supabase's SQL editor or `execute_sql`: it is one DO block and one select. Then
-- `list_migrations` (or the last query below) ends at 0055, and
-- `python3 scripts/migration_record_check.py --json <list_migrations answer>` prints 0 differences.
--
-- Idempotent: a migration that already has a row (same number as version, or its name with or without the number)
-- is skipped, so a second run adds nothing. It copies the form of the existing 0040 row, whatever tool wrote it:
--   - version: the number itself ('0040') or a 14-digit UTC timestamp ('20261123210500', the Supabase CLI and MCP
--     form). For a timestamp, each row gets the time it was applied (below, from migrations_pending.md), kept
--     strictly after the row before it. Where the time was not recorded the version is an ordering key, not a
--     record of when:
--       0043, 0044: Product's word on 25 Nov 2026 (0001-0045 applied), so versions just before 0045's;
--       0051: live between 26 Nov 15:45:00 and 15:46:00 UTC (the dead-man's pg_cron job ran its old command at
--             15:45 and kaibot.deadman_tick() from 15:46: cron.job_run_details, read 29 Nov 2026);
--       0048-0050: just before 0051 (numbered before it; when they were applied is not recorded);
--       0052: just after 0051; 0053, 0054, 0055: the time their file was committed, the earliest they can have
--             been applied (all eight were live at the third audit's catalogue read, 28 Nov 2026 22:37 UTC);
--   - name: with the number ('0040_accept_unbooked') or without ('accept_unbooked').
-- It refuses, and writes nothing, when the table is missing, when no 0040 row is there, or when the version form is
-- neither of the two.
-- statements: empty. The SQL is in migrations/; Supabase reads the column only to show it.

do $$
declare
  last_v text;
  last_name text;
  ts_form boolean;
  numbered boolean;
  prev_v text;
  v text;
  m record;
  added int := 0;
begin
  if to_regclass('supabase_migrations.schema_migrations') is null then
    raise exception 'supabase_migrations.schema_migrations does not exist: nothing written';
  end if;

  select s.version, s.name into last_v, last_name
    from supabase_migrations.schema_migrations s
   where s.version = '0040' or s.name in ('0040_accept_unbooked', 'accept_unbooked')
   order by s.version desc limit 1;
  if last_v is null then
    raise exception 'no history row for 0040 (accept_unbooked): read the table first '
                    '(select version, name from supabase_migrations.schema_migrations order by version); nothing written';
  end if;
  if last_v ~ '^[0-9]{14}$' then
    ts_form := true;
  elsif last_v ~ '^[0-9]{4}$' then
    ts_form := false;
  else
    raise exception 'the 0040 row has version %, neither NNNN nor a 14-digit timestamp: nothing written', last_v;
  end if;
  numbered := last_name like '0040\_%';
  prev_v := last_v;

  for m in
    select * from (values
      ('0041', 'engine_lease_machine',     timestamptz '2026-11-23 21:10:00+00'),  -- stakeholder, ~22:10 CET
      ('0042', 'engine_lease_epoch',       timestamptz '2026-11-23 21:10:30+00'),  -- the same sitting
      ('0043', 'headline_feed',            timestamptz '2026-11-24 21:29:00+00'),  -- time not recorded
      ('0044', 'deadman_idempotency_key',  timestamptz '2026-11-24 21:29:30+00'),  -- time not recorded
      ('0045', 'invites',                  timestamptz '2026-11-24 21:30:00+00'),  -- owner, 22:30 CET
      ('0046', 'auth_followups',           timestamptz '2026-11-25 19:42:00+00'),  -- owner, about 20:42 CET
      ('0047', 'helper_shadow_results',    timestamptz '2026-11-25 19:42:30+00'),  -- the same psql sitting
      ('0048', 'invite_hardening',         timestamptz '2026-11-26 15:45:27+00'),  -- not recorded: before 0051
      ('0049', 'overview_engine_heartbeat', timestamptz '2026-11-26 15:45:28+00'), -- not recorded: before 0051
      ('0050', 'tape_multiday_fills',      timestamptz '2026-11-26 15:45:29+00'),  -- not recorded: before 0051
      ('0051', 'deadman_alerts',           timestamptz '2026-11-26 15:45:30+00'),  -- cron: 15:45-15:46 UTC
      ('0052', 'stock_summary_licence',    timestamptz '2026-11-26 15:45:31+00'),  -- not recorded: after 0051
      ('0053', 'helper_held_symbols',      timestamptz '2026-11-26 17:39:26+00'),  -- not before its commit
      ('0054', 'earnings_calendar',        timestamptz '2026-11-26 21:22:50+00'),  -- not before its commit
      ('0055', 'kb_health_unregistered_event_alert', timestamptz '2026-11-26 23:50:13+00')  -- not before its commit
    ) as t(num, slug, applied_at)
    order by num
  loop
    if exists (select 1 from supabase_migrations.schema_migrations s
                where s.version = m.num or s.name in (m.num || '_' || m.slug, m.slug)) then
      select s.version into prev_v from supabase_migrations.schema_migrations s
       where s.version = m.num or s.name in (m.num || '_' || m.slug, m.slug) order by s.version desc limit 1;
      raise notice '% already recorded (version %): skipped', m.num, prev_v;
      continue;
    end if;
    if ts_form then
      v := to_char(m.applied_at at time zone 'UTC', 'YYYYMMDDHH24MISS');
      if v <= prev_v then  -- strictly after the row before it, whatever clock wrote that one
        v := to_char(to_timestamp(prev_v, 'YYYYMMDDHH24MISS') + interval '1 second', 'YYYYMMDDHH24MISS');
      end if;
    else
      v := m.num;
    end if;
    insert into supabase_migrations.schema_migrations (version, name, statements)
    values (v, case when numbered then m.num || '_' || m.slug else m.slug end, array[]::text[]);
    raise notice '% recorded as version %', m.num, v;
    prev_v := v;
    added := added + 1;
  end loop;
  raise notice 'backfill_migration_history: % row(s) added', added;
end $$;

-- the end of the history: the last row should be 0055
select version, name from supabase_migrations.schema_migrations order by version desc limit 17;
