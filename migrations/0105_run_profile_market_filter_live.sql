-- 0105: the engine reads the run's market filter (M38 B2 #1906, decision 31 G3).
--
-- Status (applied or pending): docs/ops/migrations_pending.md.
-- After 0104 (it updates 0103's settings registry; refused without it). Any time, also while the engine runs: it
-- changes only the `live` flag the dashboard reads (`kb_profile_capabilities`). Merge and apply with #1906's code.
--
-- What it changes: `kaibot.run_profile_field.live = true` for `market_filter`: a Flexible or Custom run whose profile
-- version in force at the session's open has the filter off runs its rule's pre-registered `nofilter` neighbour
-- (docs/prereg/addenda/trend_momentum_nofilter_profile.md). No other row; no table, column or function; no delete,
-- drop or truncate. Creates no trial (the replay's trial row is the research runner's). Changes no trading behaviour
-- by itself.
--
-- Check after applying (read-only):
--   select array_agg(key order by ord) from kaibot.run_profile_field where live;
--   -- {level,max_names,market_filter,run_end_pct,max_name_pct,max_exposure_pct,max_sector_pct,min_cash_pct,max_gap_loss_pct}

begin;

-- #1519 (audit 6 B6-3): refuses to run over a database that already has a later migration, so re-running this
-- file can never put back older function bodies (docs/ops/migrations_pending.md, "Never").
do $kb_level$
declare lvl integer;
begin
  if to_regprocedure('public.kb_schema_level()') is not null then
    execute 'select public.kb_schema_level()' into lvl;
    if lvl > 105 then
      raise exception '0105 is older than this database (schema level %): an applied migration is never run again (#1519)', lvl;
    end if;
  end if;
end
$kb_level$;

do $kb_need$
begin
  if to_regclass('kaibot.run_profile_field') is null then
    raise exception '0105 needs 0103 (kaibot.run_profile_field): apply 0103 and 0104 first';
  end if;
end
$kb_need$;

update kaibot.run_profile_field set live = true where key in ('market_filter') and not live;

commit;
