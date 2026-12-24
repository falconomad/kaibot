-- 0114: Custom's stop loss and take profit (one builder; the owner, 23 Dec 2026; decision 31's amendment of that day,
-- docs/prereg/addenda/price_exits.md).
--
-- Status (applied or pending): docs/ops/migrations_pending.md.
-- After 0113 (refused without it). **Engine release first**, then this file: an older
-- engine does not refuse these settings, it trades without them and says nothing (docs/ops/migrations_pending.md, "The
-- rule builder's files").
--
-- What it changes: `run_profile_field` gets two settings for Custom, `stop_loss_pct` (1 to 50) and `take_profit_pct`
-- (2 to 500). Both are off (null) unless the owner sets them, so no saved profile changes. They are not safety nets:
-- leaving them off is not counted among the nets that are off. No delete, drop or truncate; no table or function change.
--
-- Check after applying (read-only):
--   select key, min, max, off_ok, is_net, live, default_value from kaibot.run_profile_field
--    where key in ('stop_loss_pct', 'take_profit_pct');      -- two rows: 1-50 and 2-500, true, false, true, null

begin;

-- #1519 (audit 6 B6-3): refuses to run over a database that already has a later migration, so re-running this
-- file can never put back older function bodies (docs/ops/migrations_pending.md, "Never").
do $kb_level$
declare lvl integer;
begin
  if to_regprocedure('public.kb_schema_level()') is not null then
    execute 'select public.kb_schema_level()' into lvl;
    if lvl > 114 then
      raise exception '0114 is older than this database (schema level %): an applied migration is never run again (#1519)', lvl;
    end if;
  end if;
end
$kb_level$;

set local lock_timeout = '5s';

do $kb_need$
begin
  if to_regclass('kaibot.run_profile_field') is null
     or not exists (select 1 from kaibot.run_profile_field where key = 'own_signal') then
    raise exception '0114 needs 0113: apply it first';
  end if;
end
$kb_need$;

insert into kaibot.run_profile_field (key, ord, grp, label, help, warning, type, options, min, max, step, unit, off_ok,
                                      is_net, default_value, by_level, kinds, live, main_run_only) values
  ('stop_loss_pct', 31, 'sell', 'Stop loss',
   'Sells a stock near the next close once a day closes this far below what you paid. The loss can be larger.', null,
   'number', null, 1, 50, 0.5, '%', true, false, 'null', false, array['custom'], true, false),
  ('take_profit_pct', 32, 'sell', 'Take profit',
   'Sells a stock near the next close once a day closes this far above what you paid.', null,
   'number', null, 2, 500, 1, '%', true, false, 'null', false, array['custom'], true, false)
on conflict (key) do nothing;

commit;
