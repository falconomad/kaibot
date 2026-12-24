-- 0117: what a Custom rule does in a weak market: which average, a fall from the high, how long to wait, stop buying,
-- hold half or sell everything, and a slow way back (one builder; the owner, 23 Dec 2026; decision 31's amendment of that
-- day, docs/prereg/addenda/market_weak.md).
--
-- Status (applied or pending): docs/ops/migrations_pending.md.
-- After 0116 (refused without it). **Engine release first**, then this file: an older
-- engine does not refuse these settings, it trades without them and says nothing (docs/ops/migrations_pending.md, "The
-- rule builder's files").
--
-- What it changes: `run_profile_field` gets five new settings for Custom, for every rule. The defaults are the market
-- filter as it was, so no saved profile changes. None is a safety net (`market_filter` stays one setting of its own). No
-- delete, drop or truncate; no table or function change.
--
-- Check after applying (read-only):
--   select key, default_value from kaibot.run_profile_field where ord between 54 and 58 order by ord;      -- five rows

begin;

-- #1519 (audit 6 B6-3): refuses to run over a database that already has a later migration, so re-running this
-- file can never put back older function bodies (docs/ops/migrations_pending.md, "Never").
do $kb_level$
declare lvl integer;
begin
  if to_regprocedure('public.kb_schema_level()') is not null then
    execute 'select public.kb_schema_level()' into lvl;
    if lvl > 117 then
      raise exception '0117 is older than this database (schema level %): an applied migration is never run again (#1519)', lvl;
    end if;
  end if;
end
$kb_level$;

set local lock_timeout = '5s';

do $kb_need$
begin
  if not exists (select 1 from kaibot.run_profile_field where key = 'trend_exit_days') then
    raise exception '0117 needs 0116: apply it first';
  end if;
end
$kb_need$;

insert into kaibot.run_profile_field (key, ord, grp, label, help, warning, type, options, min, max, step, unit, off_ok,
                                      is_net, default_value, by_level, kinds, live, main_run_only) values
  ('market_avg_days', 54, 'market_filter', 'Below its average',
   'The market is weak when the S&P 500 fund (SPY) closes below its average of this many days. Needs the market filter.', null,
   'enum', array['100', '150', '200'], null, null, null, null, false, false, '"200"', false, array['custom'], true, false),
  ('market_fall_pct', 55, 'market_filter', 'Fallen from its high',
   'The market is also weak when SPY is this far below its highest close of the past year.', null,
   'number', null, 3, 50, 1, '%', true, false, 'null', false, array['custom'], true, false),
  ('market_wait_days', 56, 'market_filter', 'Wait to be sure',
   'It must be weak this many days in a row before anything happens.', null,
   'int', null, 1, 20, 1, null, false, false, '1', false, array['custom'], true, false),
  ('market_action', 57, 'market_filter', 'Then do this',
   'Stop buying, also cut every stock to half its size, or sell everything until the market is strong again.', null,
   'enum', array['stop_buying', 'hold_half', 'sell_all'], null, null, null, null, false, false, '"stop_buying"', false,
   array['custom'], true, false),
  ('market_come_back', 58, 'market_filter', 'Come back slowly',
   'Fills the free places in three steps over about three weeks once the market is strong again.', null,
   'bool', null, null, null, null, null, false, false, 'false', false, array['custom'], true, false)
on conflict (key) do nothing;

commit;
