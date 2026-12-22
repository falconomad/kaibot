-- 0106: the engine reads two of a Custom run's net switches (M38 B4 #1908 part 1, decision 31 G5).
--
-- Status (applied or pending): docs/ops/migrations_pending.md.
-- After 0105 (it updates 0103's settings registry; refused without it). Any time, also while the engine runs: it
-- changes only the `live` flag the dashboard reads (`kb_profile_capabilities`). Merge and apply with #1908's code.
--
-- What it changes: `kaibot.run_profile_field.live = true` for `pass_cap` (the send pass's order and value cap) and
-- `net_auto_halts` (the kill switch's trip after loop errors, the stale event calendar, the daily-data checks and the
-- guard against announced corporate actions: said as `halt_skipped`, but buys are not stopped). Integrity halts (reconciliation drift, the LLM budget, the account check, the
-- lease, the clock-skew hold) and the owner's Stop and sell stay on whatever the switch. `net_failsafe_stops`,
-- `net_watchdog` and `net_deadman` stay not live (part 2). No other row; no table, column or function; no delete,
-- drop or truncate. Creates no trial. Changes no trading behaviour by itself.
--
-- Check after applying (read-only):
--   select array_agg(key order by ord) from kaibot.run_profile_field where live;
--   -- eleven keys, ending pass_cap, net_auto_halts

begin;

-- #1519 (audit 6 B6-3): refuses to run over a database that already has a later migration, so re-running this
-- file can never put back older function bodies (docs/ops/migrations_pending.md, "Never").
do $kb_level$
declare lvl integer;
begin
  if to_regprocedure('public.kb_schema_level()') is not null then
    execute 'select public.kb_schema_level()' into lvl;
    if lvl > 106 then
      raise exception '0106 is older than this database (schema level %): an applied migration is never run again (#1519)', lvl;
    end if;
  end if;
end
$kb_level$;

do $kb_need$
begin
  if to_regclass('kaibot.run_profile_field') is null then
    raise exception '0106 needs 0103 (kaibot.run_profile_field): apply 0103-0105 first';
  end if;
end
$kb_need$;

update kaibot.run_profile_field set live = true where key in ('pass_cap', 'net_auto_halts') and not live;

commit;
