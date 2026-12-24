-- 0118: Custom may sell a part at a stop or at a profit, wait before buying a stock back, and pause its new buys after a
-- loss or a row of losing sales; and send fewer orders at a time (one builder; the owner, 23 Dec 2026; decision 31's
-- amendment of that day, docs/prereg/addenda/sell_parts_limits.md).
--
-- Status (applied or pending): docs/ops/migrations_pending.md.
-- After 0117 (refused without it). **Engine release first**, then this file: an older
-- engine does not refuse these settings, it trades without them and says nothing (docs/ops/migrations_pending.md, "The
-- rule builder's files").
--
-- What it changes: `run_profile_field` gets seven new settings for Custom, for every rule. The defaults are the runs as
-- they are, so no saved profile changes. None is a safety net. No delete, drop or truncate; no table or function change.
--
-- Check after applying (read-only):
--   select key, default_value from kaibot.run_profile_field where ord between 59 and 65 order by ord;      -- seven rows

begin;

-- #1519 (audit 6 B6-3): refuses to run over a database that already has a later migration, so re-running this
-- file can never put back older function bodies (docs/ops/migrations_pending.md, "Never").
do $kb_level$
declare lvl integer;
begin
  if to_regprocedure('public.kb_schema_level()') is not null then
    execute 'select public.kb_schema_level()' into lvl;
    if lvl > 118 then
      raise exception '0118 is older than this database (schema level %): an applied migration is never run again (#1519)', lvl;
    end if;
  end if;
end
$kb_level$;

set local lock_timeout = '5s';

do $kb_need$
begin
  if not exists (select 1 from kaibot.run_profile_field where key = 'market_come_back') then
    raise exception '0118 needs 0117: apply it first';
  end if;
end
$kb_need$;

insert into kaibot.run_profile_field (key, ord, grp, label, help, warning, type, options, min, max, step, unit, off_ok,
                                      is_net, default_value, by_level, kinds, live, main_run_only) values
  ('rebuy_wait_days', 59, 'algorithm', 'Wait before buying back',
   'A stock it just sold stays out this many trading days.', null,
   'int', null, 1, 250, 1, null, true, false, 'null', false, array['custom'], true, false),
  ('stop_sell_part', 60, 'sell', 'How much to sell',
   'When a stop is hit. After half, the stops start again from that day''s close, and the next one sells the rest.', null,
   'enum', array['all', 'half'], null, null, null, null, false, false, '"all"', false, array['custom'], true, false),
  ('profit_sell_part', 61, 'sell', 'How much to sell',
   'When the profit is reached, once. The rest runs on until another reason sells it.', null,
   'enum', array['all', 'half', 'third'], null, null, null, null, false, false, '"all"', false, array['custom'], true,
   false),
  ('week_loss_pct', 62, 'limits', 'In one week',
   'No new buys until Monday after this loss.', null,
   'number', null, 1, 40, 0.5, '%', true, false, 'null', false, array['custom'], true, false),
  ('month_loss_pct', 63, 'limits', 'In one month',
   'No new buys until next month after this loss.', null,
   'number', null, 1, 60, 0.5, '%', true, false, 'null', false, array['custom'], true, false),
  ('losing_sales_max', 64, 'limits', 'Losing sales in a row',
   'Pauses buying for a week after this many.', null,
   'int', null, 2, 20, 1, null, true, false, 'null', false, array['custom'], true, false),
  ('orders_max', 65, 'limits', 'Orders at a time',
   'At most this many orders in one decision. Sales always go out and count first.', null,
   'int', null, 1, 120, 1, null, false, false, '120', false, array['custom'], true, false)
on conflict (key) do nothing;

commit;
