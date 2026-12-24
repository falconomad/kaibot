-- 0116: Custom's further exits: a stop by a stock's own swings, no loss after a gain, a trailing stop, the longest and
-- shortest time held, and the average of the trend exit (one builder; the owner, 23 Dec 2026; decision 31's amendment of
-- that day, docs/prereg/addenda/price_exits.md Amendment 1).
--
-- Status (applied or pending): docs/ops/migrations_pending.md.
-- After 0115 (refused without it). **Engine release first**, then this file: an older
-- engine does not refuse these settings, it trades without them and says nothing (docs/ops/migrations_pending.md, "The
-- rule builder's files").
--
-- What it changes.
-- 1) `run_profile_field`: six new settings for Custom, for every rule. Every default is the rule as it was, so no
--    saved profile changes. None is a safety net.
-- 2) `kaibot.run_profile_own_rule` (0113's trigger function, 0115's text): also refuses a shortest time held above the
--    longest. No delete, drop or truncate.
--
-- Check after applying (read-only):
--   select key, min, max, default_value from kaibot.run_profile_field where ord between 48 and 53 order by ord;   -- six

begin;

-- #1519 (audit 6 B6-3): refuses to run over a database that already has a later migration, so re-running this
-- file can never put back older function bodies (docs/ops/migrations_pending.md, "Never").
do $kb_level$
declare lvl integer;
begin
  if to_regprocedure('public.kb_schema_level()') is not null then
    execute 'select public.kb_schema_level()' into lvl;
    if lvl > 116 then
      raise exception '0116 is older than this database (schema level %): an applied migration is never run again (#1519)', lvl;
    end if;
  end if;
end
$kb_level$;

set local lock_timeout = '5s';

do $kb_need$
begin
  if not exists (select 1 from kaibot.run_profile_field where key = 'checks_needed') then
    raise exception '0116 needs 0115: apply it first';
  end if;
end
$kb_need$;

insert into kaibot.run_profile_field (key, ord, grp, label, help, warning, type, options, min, max, step, unit, off_ok,
                                      is_net, default_value, by_level, kinds, live, main_run_only) values
  ('stop_swings', 48, 'sell', 'Stop by its own swings',
   'Sells near the next close once a day closes this many normal days'' moves below what you paid. A jumpy stock gets more room.', null,
   'number', null, 0.5, 20, 0.5, null, true, false, 'null', false, array['custom'], true, false),
  ('break_even_pct', 49, 'sell', 'No loss after a gain',
   'Once a stock was up this much, it is sold when a day closes at or below what you paid.', null,
   'number', null, 1, 200, 1, '%', true, false, 'null', false, array['custom'], true, false),
  ('trailing_stop_pct', 50, 'sell', 'Trailing stop',
   'Sells near the next close once a day closes this far below the highest close since you bought.', null,
   'number', null, 1, 50, 0.5, '%', true, false, 'null', false, array['custom'], true, false),
  ('max_hold_days', 51, 'sell', 'Longest time held',
   'Sold after this many trading days.', null,
   'int', null, 2, 750, 1, null, true, false, 'null', false, array['custom'], true, false),
  ('min_hold_days', 52, 'sell', 'Shortest time held',
   'The ranking does not sell it before this many trading days. Every stop still does.', null,
   'int', null, 2, 250, 1, null, true, false, 'null', false, array['custom'], true, false),
  ('trend_exit_days', 53, 'sell', 'Average of the trend',
   'The trend breaks when a stock falls below its average of this many days.', null,
   'enum', array['50', '100', '200'], null, null, null, null, false, false, '"100"', false, array['custom'], true, false)
on conflict (key) do nothing;

create or replace function kaibot.run_profile_own_rule() returns trigger
language plpgsql security definer set search_path = '' as $$
declare
  eff jsonb;
  k text;
begin
  if (new.settings->>'min_hold_days')::numeric > (new.settings->>'max_hold_days')::numeric then
    perform kaibot.run_profile_bad('min_hold_days', 'the shortest time held must not be longer than the longest');
  end if;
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
