-- 0016: Engine v3 S76 (#116, decision 15 section 3) and the retirement of SPY late momentum (#128).
--
-- 1. kaibot.strategy_registry mirrors src/kaibot/strategies/registry.py (tests/test_config_sql.py keeps the two
--    equal): every strategy the engine knows, its mode, holding, whether the owner's config may switch it, and
--    whether it is retired (registered, in no level).
-- 2. Product decision on #128 (12 Nov 2026): the live last-30-minutes SPY trade is switched off. spy_late_momentum
--    leaves Balanced and Hunter (config/profiles.yaml says the same). LIVE-BEHAVIOUR CHANGE: one rule fewer.
-- 3. config_check takes the strategy names from the registry table (kaibot.config_check_strategies) instead of a
--    list written into the function. A retired rule left `true` in a config saved before its retirement is
--    ignored, exactly as engine/userconfig.py does: ignoring it can never switch the rule on, refusing it would
--    refuse every saved Balanced and Hunter config.
--
-- Order and safety (production already has 0001-0013 and 0014's config_check, see docs/ops/migrations_pending.md):
-- apply AFTER 0014. config_check below is 0014's version (focus.custom kept) with only the strategies block
-- replaced, so applying this file on production as it is now keeps the custom-ticker check. Never re-apply 0014's
-- config_check after this file: that brings the hard-coded strategy list back. Every statement is idempotent
-- (if not exists / upsert / create or replace), so applying the file twice gives the same result.

-- #1519 (audit 6 B6-3): refuses to run over a database that already has a later migration, so re-running this
-- file can never put back older function bodies (docs/ops/migrations_pending.md, "Never").
do $kb_level$
declare lvl integer;
begin
  if to_regprocedure('public.kb_schema_level()') is not null then
    execute 'select public.kb_schema_level()' into lvl;
    if lvl > 16 then
      raise exception '0016 is older than this database (schema level %): an applied migration is never run again (#1519)', lvl;
    end if;
  end if;
end
$kb_level$;

create table if not exists kaibot.strategy_registry (
  name text primary key,
  position int not null unique,
  mode text not null check (mode in ('live', 'shadow')),
  holding text not null check (holding in ('intraday', 'multi_day')),
  owner_toggle boolean not null,
  retired boolean not null default false
);
alter table kaibot.strategy_registry enable row level security;
revoke all on kaibot.strategy_registry from public, anon, authenticated;
grant select on kaibot.strategy_registry to service_role;
insert into kaibot.strategy_registry (name, position, mode, holding, owner_toggle, retired) values
  ('dip_reversal', 1, 'live', 'intraday', true, false),
  ('spy_late_momentum', 2, 'live', 'intraday', true, true),
  ('orb_stocks_in_play', 3, 'shadow', 'intraday', false, false),
  ('news_continuation', 4, 'shadow', 'intraday', false, false)
on conflict (name) do update set position = excluded.position, mode = excluded.mode, holding = excluded.holding,
  owner_toggle = excluded.owner_toggle, retired = excluded.retired;

update kaibot.level_limit set strategies = array['dip_reversal'] where level = 'balanced';
update kaibot.level_limit set strategies = array['dip_reversal'] where level = 'aggressive';

-- The owner's `strategies` section against the level's list: null when valid, else the reason.
create or replace function kaibot.config_check_strategies(p_level_strategies text[], p_sec jsonb) returns text
language plpgsql stable set search_path = '' as $$
declare
  k text; v jsonb; reg kaibot.strategy_registry; on_count int;
begin
  if p_sec is null or jsonb_typeof(p_sec) <> 'object' then return 'strategies must be an object'; end if;
  for k, v in select * from jsonb_each(p_sec) loop
    select * into reg from kaibot.strategy_registry r where r.name = k and r.owner_toggle;
    if reg.name is null then return 'unknown strategy: ' || k; end if;
    if jsonb_typeof(v) <> 'boolean' then return 'strategies.' || k || ' must be true or false'; end if;
    if v = 'true'::jsonb and not (k = any(p_level_strategies)) and not reg.retired then
      return k || ' is not part of this level'; end if;
  end loop;
  select count(*) into on_count from unnest(p_level_strategies) s where coalesce((p_sec->>s)::boolean, true);
  if on_count = 0 then return 'at least one strategy must stay on'; end if;
  return null;
end $$;
revoke all on function kaibot.config_check_strategies(text[], jsonb) from public, anon, authenticated;

-- config_check exactly as in 0014 (custom tickers, already in production), with its hard-coded strategies block
-- replaced by the call to the function above. Nothing else in it changes.
create or replace function kaibot.config_check(p_level text, p_body jsonb) returns text
language plpgsql stable set search_path = '' as $$
declare
  lim kaibot.level_limit;
  k text; v jsonb; n numeric; sec jsonb; sel text[]; mode text; first_m int; last_m int;
  cust jsonb; tk jsonb;
  refs text[] := array['SPY','XLK','XLC','XLY','XLP','XLV','XLF','XLI','XLE','XLU','XLRE','XLB'];
  floors jsonb := '{"risk_per_trade_pct":0.10,"max_positions":1,"max_position_pct":5,"max_entries_per_day":1,
                    "daily_stop_pct":0.25,"run_drawdown_end_pct":2}';
  ints text[] := array['max_positions', 'max_entries_per_day'];
begin
  select * into lim from kaibot.level_limit where level = p_level;
  if lim.level is null then return 'unknown level'; end if;
  if p_body is null or jsonb_typeof(p_body) <> 'object' then return 'config must be an object'; end if;
  if length(p_body::text) > 8192 then return 'config too large'; end if;
  if coalesce(p_body->>'schema', '1') <> '1' then return 'unknown config schema'; end if;
  for k in select jsonb_object_keys(p_body) loop
    if k not in ('schema', 'preset', 'boldness', 'focus', 'risk', 'strategies', 'timing', 'advanced') then
      return 'unknown config setting: ' || k; end if;
  end loop;
  foreach k in array array['focus', 'risk', 'strategies', 'timing', 'advanced'] loop
    if p_body ? k and jsonb_typeof(p_body->k) <> 'object' then return k || ' must be an object'; end if;
  end loop;

  -- risk: floor <= value <= level
  sec := coalesce(p_body->'risk', '{}');
  for k, v in select * from jsonb_each(sec) loop
    if not floors ? k then return 'unknown risk setting: ' || k; end if;
    if jsonb_typeof(v) <> 'number' then return 'risk.' || k || ' must be a number'; end if;
    n := v::text::numeric;
    if k = any(ints) and n <> trunc(n) then return 'risk.' || k || ' must be a whole number'; end if;
    if n < (floors->>k)::numeric or n > (case k
        when 'risk_per_trade_pct' then lim.risk_per_trade_pct when 'max_positions' then lim.max_positions
        when 'max_position_pct' then lim.max_position_pct when 'max_entries_per_day' then lim.max_entries_per_day
        when 'daily_stop_pct' then lim.daily_stop_pct else lim.run_drawdown_end_pct end) then
      return 'risk.' || k || ' is outside the allowed range for this level';
    end if;
  end loop;

  -- strategies (0016): the names come from kaibot.strategy_registry; only the level's; at least one on
  k := kaibot.config_check_strategies(lim.strategies, coalesce(p_body->'strategies', '{}'));
  if k is not null then return k; end if;

  -- focus
  sec := coalesce(p_body->'focus', '{}');
  for k in select jsonb_object_keys(sec) loop
    if k not in ('themes', 'symbols', 'exclude', 'mode', 'custom') then return 'unknown focus setting: ' || k; end if;
  end loop;
  mode := coalesce(sec->>'mode', 'all');
  if mode not in ('all', 'prefer', 'only') then return 'focus.mode must be all, prefer or only'; end if;
  foreach k in array array['themes', 'symbols', 'exclude'] loop
    if sec ? k and (jsonb_typeof(sec->k) <> 'array' or jsonb_array_length(sec->k) > 100
                    or exists (select 1 from jsonb_array_elements(sec->k) e where jsonb_typeof(e) <> 'string')) then
      return 'focus.' || k || ' must be a list of names'; end if;
  end loop;
  if (select count(distinct e) from jsonb_array_elements_text(coalesce(sec->'exclude', '[]')) e) > 10 then
    return 'at most 10 stocks can be excluded'; end if;
  if exists (select 1 from jsonb_array_elements_text(coalesce(sec->'themes', '[]')) t
             where not exists (select 1 from kaibot.config_theme c where c.theme = t)) then return 'unknown theme'; end if;
  if exists (select 1 from jsonb_array_elements_text(coalesce(sec->'symbols', '[]') || coalesce(sec->'exclude', '[]')) s
             where not exists (select 1 from kaibot.config_universe u where u.symbol = s)) then
    return 'a focus symbol is not in the universe'; end if;
  -- S68: a custom ticker list, stored by value (symbol + sector ETF). Shape only here; kaibot.config_custom_check
  -- (called by kb_save_config / kb_apply_config) requires every ticker to be ACCEPTED by kb_check_ticker.
  if sec ? 'custom' then
    -- Approved 11 Nov 2026: custom tickers trade only in 'Only these' mode. All and Prefer keep the catalogue.
    if mode <> 'only' then
      return 'A custom list can only be used with ''Only these''. Choose ''Only these'' or remove the list.'; end if;
    cust := sec->'custom';
    if jsonb_typeof(cust) <> 'object' then return 'focus.custom must be an object'; end if;
    for k in select jsonb_object_keys(cust) loop
      if k not in ('name', 'tickers') then return 'unknown focus.custom setting: ' || k; end if;
    end loop;
    if cust ? 'name' and (jsonb_typeof(cust->'name') <> 'string' or length(cust->>'name') > 40) then
      return 'the list name must be text of at most 40 characters'; end if;
    if not cust ? 'tickers' or jsonb_typeof(cust->'tickers') <> 'array' or jsonb_array_length(cust->'tickers') = 0 then
      return 'a custom list needs at least one ticker'; end if;
    if jsonb_array_length(cust->'tickers') > 40 then return 'a custom list can hold at most 40 tickers'; end if;
    for tk in select * from jsonb_array_elements(cust->'tickers') loop
      if jsonb_typeof(tk) <> 'object' or (select count(*) from jsonb_object_keys(tk)) <> 2
         or not (tk ? 'symbol' and tk ? 'etf') then
        return 'each custom ticker needs a symbol and its sector fund'; end if;
      if jsonb_typeof(tk->'symbol') <> 'string' or (tk->>'symbol') !~ '^[A-Z]{1,5}([.][A-Z])?$' then
        return 'a custom ticker is not a valid US stock symbol'; end if;
      if (tk->>'symbol') = any(refs) then return (tk->>'symbol') || ' is a reference fund and cannot be traded'; end if;
      if exists (select 1 from kaibot.config_universe u where u.symbol = tk->>'symbol') then
        return (tk->>'symbol') || ' is already in the catalogue: pick it as a stock instead'; end if;
      if jsonb_typeof(tk->'etf') <> 'string' or not ((tk->>'etf') = any(refs)) then
        return (tk->>'symbol') || ' has an unknown sector fund'; end if;
    end loop;
    if (select count(distinct e->>'symbol') from jsonb_array_elements(cust->'tickers') e)
       <> jsonb_array_length(cust->'tickers') then return 'a custom ticker is listed twice'; end if;
  end if;
  select coalesce(array_agg(distinct x), '{}') into sel from (
    select c.symbol x from kaibot.config_theme c
      where c.theme in (select jsonb_array_elements_text(coalesce(sec->'themes', '[]')))
    union select jsonb_array_elements_text(coalesce(sec->'symbols', '[]'))
    union select e->>'symbol' from jsonb_array_elements(coalesce(sec->'custom'->'tickers', '[]')) e
  ) q where x not in (select jsonb_array_elements_text(coalesce(sec->'exclude', '[]')));
  if mode = 'only' and cardinality(sel) < 5 then return '''Only these'' needs at least 5 stocks'; end if;

  -- timing
  sec := coalesce(p_body->'timing', '{}');
  for k, v in select * from jsonb_each(sec) loop
    if k not in ('entry_start', 'entry_end', 'pause_losses', 'pause_minutes', 'vix_max', 'event_window_min') then
      return 'unknown timing setting: ' || k; end if;
    if k in ('entry_start', 'entry_end') then
      if jsonb_typeof(v) <> 'string' or (v #>> '{}') !~ '^[0-2][0-9]:[0-5][0-9]$' then return 'timing.' || k || ' must be HH:MM'; end if;
    elsif jsonb_typeof(v) <> 'number' then return 'timing.' || k || ' must be a number';
    end if;
  end loop;
  first_m := split_part(coalesce(sec->>'entry_start', '09:35'), ':', 1)::int * 60
             + split_part(coalesce(sec->>'entry_start', '09:35'), ':', 2)::int - 570;
  last_m := split_part(coalesce(sec->>'entry_end', '15:45'), ':', 1)::int * 60
            + split_part(coalesce(sec->>'entry_end', '15:45'), ':', 2)::int - 570;
  if not (5 <= first_m and first_m < last_m and last_m <= 375) or last_m - first_m < 30 then
    return 'entry window must sit inside 09:35-15:45 and be at least 30 minutes long'; end if;
  n := coalesce((sec->>'pause_losses')::numeric, 3);
  if n <> trunc(n) or n < 2 or n > 3 then return 'timing.pause_losses must be 2 or 3'; end if;
  n := coalesce((sec->>'pause_minutes')::numeric, 60);
  if n <> trunc(n) or n < 60 or n > 240 then return 'timing.pause_minutes must be 60..240'; end if;
  n := coalesce((sec->>'vix_max')::numeric, 35);
  if n < 20 or n > 35 then return 'timing.vix_max must be 20..35'; end if;
  n := coalesce((sec->>'event_window_min')::numeric, 30);
  if n <> trunc(n) or n < 30 or n > 90 then return 'timing.event_window_min must be 30..90'; end if;

  -- advanced: tighten only
  sec := coalesce(p_body->'advanced', '{}');
  for k, v in select * from jsonb_each(sec) loop
    if k not in ('min_price_usd', 'min_adv_usd', 'max_spread_bp') then return 'unknown advanced setting: ' || k; end if;
    if jsonb_typeof(v) <> 'number' then return 'advanced.' || k || ' must be a number'; end if;
  end loop;
  n := coalesce((sec->>'min_price_usd')::numeric, 5);
  if n < 5 or n > 1000 then return 'advanced.min_price_usd must be 5..1000'; end if;
  n := coalesce((sec->>'min_adv_usd')::numeric, 50000000);
  if n < 50000000 or n > 50000000000 then return 'advanced.min_adv_usd must be at least 50,000,000'; end if;
  n := coalesce((sec->>'max_spread_bp')::numeric, 5);
  if n < 1 or n > 5 then return 'advanced.max_spread_bp must be 1..5'; end if;
  return null;
exception when others then
  return 'config is malformed';  -- e.g. a number where text was expected: never an internal error to the client
end $$;
revoke all on function kaibot.config_check(text, jsonb) from public, anon, authenticated;
