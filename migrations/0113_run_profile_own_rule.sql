-- 0113: Custom's "Build your own": a rule of one or two of the rule builder's signals (one builder; the owner,
-- 23 Dec 2026; decision 31's amendment of that day, docs/prereg/addenda/own_rule.md).
--
-- Status (applied or pending): docs/ops/migrations_pending.md.
-- After 0112, 0107, 0094 and 0019 (refused without them). **Engine release first**, then this file: an engine without
-- `own_rule` refuses a session of a profile that names it. Outside 09:30-16:00 ET (it adds a name to the dead-man's lists).
--
-- What it changes.
-- 1) `run_profile_field`: `rule` also offers `own_rule`; two new settings for Custom, `own_signal` (one of
--    kaibot.rule_signals(), default trend_90) and `own_signal_2` (the same six, or none, the default). Both are read by
--    the engine only with rule = own_rule.
-- 2) `kaibot.strategy_holding` gets `own_rule` as a rule held across sessions, so the dead-man never sells its stocks as
--    intraday leftovers; `kaibot.deadman_wants_stop` is 0094's list plus `own_rule`: it sells by its list and has no
--    stop, as engine/failsafe.PREREG_STOP_ATR says.
-- 3) Trigger `run_profile_version_own_rule`: a new version whose own rule names the same signal twice is refused (22023,
--    hint own_signal_2), as the engine refuses it. kaibot.run_profile_check is not replaced.
-- No saved profile changes: none can name `own_rule` before this file. No delete, drop or truncate; no table change.
--
-- Check after applying (read-only):
--   select options from kaibot.run_profile_field where key = 'rule';      -- {trend_momentum,mom_12_1_band,own_rule}
--   select kaibot.deadman_wants_stop('own_rule'), kaibot.deadman_wants_stop('some_rule_with_a_stop');      -- false | true
--   select holding from kaibot.strategy_holding where name = 'own_rule';                                   -- multi_day

begin;

-- #1519 (audit 6 B6-3): refuses to run over a database that already has a later migration, so re-running this
-- file can never put back older function bodies (docs/ops/migrations_pending.md, "Never").
do $kb_level$
declare lvl integer;
begin
  if to_regprocedure('public.kb_schema_level()') is not null then
    execute 'select public.kb_schema_level()' into lvl;
    if lvl > 113 then
      raise exception '0113 is older than this database (schema level %): an applied migration is never run again (#1519)', lvl;
    end if;
  end if;
end
$kb_level$;

set local lock_timeout = '5s';  -- the trigger locks kaibot.run_profile_version: behind a long reader, fail and run again

do $kb_need$
begin
  if to_regclass('kaibot.run_profile_trial') is null or to_regclass('kaibot.strategy_holding') is null
     or to_regprocedure('kaibot.deadman_wants_stop(text)') is null or to_regprocedure('kaibot.rule_signals()') is null then
    raise exception '0113 needs 0019, 0073, 0094 and 0107: apply them first';
  end if;
  if to_regprocedure('kaibot.notify_owner_alarm(bigint, text, jsonb, timestamptz, text)') is null then
    raise exception '0113 comes after 0112: apply 0110, 0111 and 0112 first';
  end if;
  if exists (select 1 from kaibot.run_profile_field where key = 'checks_needed') then  -- also without a history row
    raise exception '0113 is older than this database (0115 is in): an applied migration is never run again (#1519)';
  end if;
end
$kb_need$;

-- ---------- 1) the settings ----------
update kaibot.run_profile_field
   set options = array['trend_momentum', 'mom_12_1_band', 'own_rule'],
       help = 'How stocks are chosen: a ready rule, or your own from one or two signals.'
 where key = 'rule';

insert into kaibot.run_profile_field (key, ord, grp, label, help, warning, type, options, min, max, step, unit, off_ok,
                                      is_net, default_value, by_level, kinds, live, main_run_only) values
  ('own_signal', 29, 'algorithm', 'Looks for', 'What your own rule ranks the stocks by.', null,
   'enum', array['trend_90', 'mom_12_1', 'mom_6_1', 'near_high', 'above_avg_100', 'calm'], null, null, null, null,
   false, false, '"trend_90"', false, array['custom'], true, false),
  ('own_signal_2', 30, 'algorithm', 'And also', 'A second signal: the two ranks count equally, and a stock needs both.', null,
   'enum', array['none', 'trend_90', 'mom_12_1', 'mom_6_1', 'near_high', 'above_avg_100', 'calm'], null, null, null, null,
   false, false, '"none"', false, array['custom'], true, false)
on conflict (key) do nothing;

-- ---------- 2) the dead-man knows the rule ----------
insert into kaibot.strategy_holding (name, holding) values ('own_rule', 'multi_day')
on conflict (name) do update set holding = excluded.holding;

create or replace function kaibot.deadman_wants_stop(strategy text) returns boolean
language sql immutable set search_path = '' as $$
  select split_part(coalesce(strategy, ''), '~', 1) not in ('trend_momentum', 'mom_12_1_band', 'mom_12_1_band_nofilter', 'own_rule')
$$;

-- ---------- 3) two different signals ----------
create or replace function kaibot.run_profile_own_rule() returns trigger
language plpgsql security definer set search_path = '' as $$
declare eff jsonb;
begin
  if new.settings->>'rule' = 'own_rule' then
    eff := kaibot.run_profile_effective('custom', new.settings);
    if eff->>'own_signal' = eff->>'own_signal_2' then
      perform kaibot.run_profile_bad('own_signal_2', 'choose a second signal that differs from the first');
    end if;
  end if;
  return new;
end $$;
revoke all on function kaibot.run_profile_own_rule() from public, anon, authenticated, service_role;
create or replace trigger run_profile_version_own_rule before insert on kaibot.run_profile_version
  for each row execute function kaibot.run_profile_own_rule();

commit;
