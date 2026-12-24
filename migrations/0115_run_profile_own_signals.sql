-- 0115: Custom's own rule grows: more signals with shares, checks before buying, and decision days (one builder; the
-- owner, 23 Dec 2026; decision 31's amendment of that day, docs/prereg/addenda/own_rule.md Amendment 1).
--
-- Status (applied or pending): docs/ops/migrations_pending.md.
-- After 0114 (refused without it). **Engine release first**, then this file: an older
-- engine does not refuse these settings, it trades without them and says nothing (docs/ops/migrations_pending.md, "The
-- rule builder's files").
--
-- What it changes.
-- 1) `run_profile_field`: `own_signal` and `own_signal_2` offer four more signals; `schedule` also offers `two_weeks`
--    and `quarterly`; fifteen new settings for Custom. `trade_day` and `new_names_max` count for every rule,
--    the others only with rule = own_rule. Every default is the rule as it was, so no saved profile changes. None is a safety net.
-- 2) `kaibot.run_profile_own_rule` (0113's trigger function): refuses the same signal twice among three, and a check that
--    is on with another rule than own_rule: the engine reads the checks with that rule only, so it would do nothing.
-- The rule cards keep their six signals (`kaibot.rule_signals()` is not touched). No delete, drop or truncate.
--
-- Check after applying (read-only):
--   select count(*) from kaibot.run_profile_field where ord between 33 and 47 and live;                      -- 15
--   select options from kaibot.run_profile_field where key = 'schedule';      -- {weekly,two_weeks,monthly,quarterly}

begin;

-- #1519 (audit 6 B6-3): refuses to run over a database that already has a later migration, so re-running this
-- file can never put back older function bodies (docs/ops/migrations_pending.md, "Never").
do $kb_level$
declare lvl integer;
begin
  if to_regprocedure('public.kb_schema_level()') is not null then
    execute 'select public.kb_schema_level()' into lvl;
    if lvl > 115 then
      raise exception '0115 is older than this database (schema level %): an applied migration is never run again (#1519)', lvl;
    end if;
  end if;
end
$kb_level$;

set local lock_timeout = '5s';

do $kb_need$
begin
  if to_regprocedure('kaibot.run_profile_own_rule()') is null
     or not exists (select 1 from kaibot.run_profile_field where key = 'take_profit_pct') then
    raise exception '0115 needs 0113 and 0114: apply them first';
  end if;
  if exists (select 1 from kaibot.run_profile_field where key = 'trend_exit_days') then  -- also without a history row
    raise exception '0115 is older than this database (0116 is in): an applied migration is never run again (#1519)';
  end if;
end
$kb_need$;

-- ---------- 1) the settings ----------
update kaibot.run_profile_field
   set options = array['trend_90', 'mom_12_1', 'mom_6_1', 'near_high', 'above_avg_100', 'calm', 'beats_market', 'dip_in_trend', 'low_beta', 'busy']
 where key = 'own_signal';
update kaibot.run_profile_field
   set options = array['none', 'trend_90', 'mom_12_1', 'mom_6_1', 'near_high', 'above_avg_100', 'calm', 'beats_market', 'dip_in_trend', 'low_beta', 'busy'],
       help = 'A second signal: a stock needs a value for each.'
 where key = 'own_signal_2';
update kaibot.run_profile_field
   set options = array['weekly', 'two_weeks', 'monthly', 'quarterly'],
       help = 'When the rule looks again, after the close: every week, every 2 weeks, every month or every quarter.'
 where key = 'schedule';

insert into kaibot.run_profile_field (key, ord, grp, label, help, warning, type, options, min, max, step, unit, off_ok,
                                      is_net, default_value, by_level, kinds, live, main_run_only) values
  ('trade_day', 33, 'algorithm', 'On which day',
   'Weekly or every 2 weeks: the day the orders go out. The decision is taken after the close before it.', null,
   'enum', array['mon', 'tue', 'wed', 'thu', 'fri'], null, null, null, null, false, false, '"wed"', false, array['custom'], true, false),
  ('new_names_max', 34, 'algorithm', 'New stocks at a time',
   'At most this many stocks it does not hold yet in one decision.', null,
   'int', null, 1, 50, 1, 'names', true, false, 'null', false, array['custom'], true, false),
  ('own_signal_3', 35, 'algorithm', 'And also',
   'A third signal: a stock needs all of them.', null,
   'enum', array['none', 'trend_90', 'mom_12_1', 'mom_6_1', 'near_high', 'above_avg_100', 'calm', 'beats_market', 'dip_in_trend', 'low_beta', 'busy'], null, null, null, null, false, false, '"none"', false, array['custom'], true, false),
  ('own_weight', 36, 'algorithm', 'Share of the first signal',
   'How much this signal counts. The shares are added up, so they need not make 100.', null,
   'number', null, 1, 100, 1, '%', false, false, '50', false, array['custom'], true, false),
  ('own_weight_2', 37, 'algorithm', 'Share of the second signal',
   'How much this signal counts. The shares are added up, so they need not make 100.', null,
   'number', null, 1, 100, 1, '%', false, false, '50', false, array['custom'], true, false),
  ('own_weight_3', 38, 'algorithm', 'Share of the third signal',
   'How much this signal counts. The shares are added up, so they need not make 100.', null,
   'number', null, 1, 100, 1, '%', false, false, '50', false, array['custom'], true, false),
  ('own_score', 39, 'algorithm', 'How scores are added up',
   'By place in the ranking, or by how far a stock is ahead of the average one.', null,
   'enum', array['place', 'distance'], null, null, null, null, false, false, '"place"', false, array['custom'], true, false),
  ('check_price_min', 40, 'algorithm', 'Price at least',
   'In dollars. Leaves out cheaper stocks. Kaibo never buys below $5.', null,
   'number', null, 5, 1000, 1, null, true, false, 'null', false, array['custom'], true, false),
  ('check_traded_min', 41, 'algorithm', 'Traded enough each day',
   'Average value traded over 20 days, in million dollars. Kaibo never buys below 50.', null,
   'number', null, 50, 5000, 10, null, true, false, 'null', false, array['custom'], true, false),
  ('check_jump_max', 42, 'algorithm', 'No big jumps',
   'Skips a stock that moved more than this in one day in the last 90.', null,
   'number', null, 3, 50, 1, '%', true, false, 'null', false, array['custom'], true, false),
  ('check_average', 43, 'algorithm', 'Above its own average price',
   'Only stocks above their average of this many days.', null,
   'enum', array['none', '50', '100', '200'], null, null, null, null, false, false, '"none"', false, array['custom'], true, false),
  ('check_near_high', 44, 'algorithm', 'Close to its high',
   'At most this far below its highest close of the past year.', null,
   'number', null, 1, 80, 1, '%', true, false, 'null', false, array['custom'], true, false),
  ('check_rsi_max', 45, 'algorithm', 'Not overheated',
   'Skips a stock that rose too fast: its 14-day RSI, from 0 to 100, is above this.', null,
   'number', null, 50, 95, 1, null, true, false, 'null', false, array['custom'], true, false),
  ('check_rise_6m', 46, 'algorithm', 'Up over the last 6 months',
   'Skips a stock that is lower than 6 months ago.', null,
   'bool', null, null, null, null, null, false, false, 'false', false, array['custom'], true, false),
  ('checks_needed', 47, 'algorithm', 'How many must pass',
   'Of the checks that are on.', null,
   'enum', array['all', 'all_but_one', 'any_3'], null, null, null, null, false, false, '"all"', false, array['custom'], true, false)
on conflict (key) do nothing;

-- ---------- 2) different signals, and no check without effect ----------
create or replace function kaibot.run_profile_own_rule() returns trigger
language plpgsql security definer set search_path = '' as $$
declare
  eff jsonb;
  k text;
begin
  if new.settings->>'rule' = 'own_rule' then
    eff := kaibot.run_profile_effective('custom', new.settings);
    if eff->>'own_signal' = eff->>'own_signal_2' then
      perform kaibot.run_profile_bad('own_signal_2', 'choose a second signal that differs from the first');
    end if;
    if eff->>'own_signal_3' in (eff->>'own_signal', nullif(eff->>'own_signal_2', 'none')) then
      perform kaibot.run_profile_bad('own_signal_3', 'choose a third signal that differs from the others');
    end if;
  else
    select c into k
      from unnest(array['check_price_min', 'check_traded_min', 'check_jump_max', 'check_average', 'check_near_high',
                        'check_rsi_max', 'check_rise_6m']) with ordinality x(c, i)
     where coalesce(new.settings->>c, 'none') not in ('none', 'false')  -- null, none and false: off
     order by i limit 1;
    if k is not null then
      perform kaibot.run_profile_bad(k, 'counts only with your own signals (rule = own_rule)');
    end if;
  end if;
  return new;
end $$;
revoke all on function kaibot.run_profile_own_rule() from public, anon, authenticated, service_role;

commit;
