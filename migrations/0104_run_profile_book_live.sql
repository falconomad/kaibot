-- 0104: the engine reads a Custom profile's book limits (M38 B3 part 2 #1907, decision 31 G4).
--
-- Status (applied or pending): docs/ops/migrations_pending.md.
-- After 0103 (it updates 0103's settings registry; refused without it). Any time, also while the engine runs:
-- it changes only the `live` flag the dashboard reads (`kb_profile_capabilities`); the engine reads a run's profile
-- from the code of #1907 part 2, whatever this flag says. Merge and apply together with that code.
--
-- What it changes: `kaibot.run_profile_field.live = true` for Custom's book numbers, which the engine now applies at
-- each session open (engine/run_profile.ENGINE_READS, gate.CUSTOM_BOOK_KEYS): max_name_pct, max_exposure_pct,
-- max_sector_pct, max_names, min_cash_pct, max_gap_loss_pct, run_end_pct. Relaxed values only on the paper broker
-- (the session is refused otherwise). No other row; no table, column or function; no delete, drop or truncate.
-- Creates no trial. Changes no trading behaviour by itself.
--
-- Check after applying (read-only):
--   select array_agg(key order by ord) from kaibot.run_profile_field where live;
--   -- {level,max_names,run_end_pct,max_name_pct,max_exposure_pct,max_sector_pct,min_cash_pct,max_gap_loss_pct}

begin;

-- #1519 (audit 6 B6-3): refuses to run over a database that already has a later migration, so re-running this
-- file can never put back older function bodies (docs/ops/migrations_pending.md, "Never").
do $kb_level$
declare lvl integer;
begin
  if to_regprocedure('public.kb_schema_level()') is not null then
    execute 'select public.kb_schema_level()' into lvl;
    if lvl > 104 then
      raise exception '0104 is older than this database (schema level %): an applied migration is never run again (#1519)', lvl;
    end if;
  end if;
end
$kb_level$;

do $kb_need$
begin
  if to_regclass('kaibot.run_profile_field') is null then
    raise exception '0104 needs 0103 (kaibot.run_profile_field): apply 0103 first';
  end if;
end
$kb_need$;

update kaibot.run_profile_field set live = true
 where key in ('max_name_pct', 'max_exposure_pct', 'max_sector_pct', 'max_names', 'min_cash_pct',
               'max_gap_loss_pct', 'run_end_pct')
   and not live;

commit;
