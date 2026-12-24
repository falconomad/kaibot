-- 0103: the four run profiles (decision 31 G1, M38 B1 #1905): stored profiles with versioned settings, the settings
-- registry per kind, kb_new_run(p_profile), and the RPCs the dashboard builds on (docs/api/profiles.md).
--
-- Status (applied or pending): docs/ops/migrations_pending.md.
-- Production migrations are the stakeholder's (or Product on his word). After 0102 (number only: it reads 0002's
-- kaibot.run/command/owner, 0014's kaibot.ticker_list, 0061's kaibot.is_owner). Any time, also while the engine runs:
-- the engine writes the two new run columns only for a new_run command that names a profile, and only this file's
-- kb_new_run(p_amount, p_level, p_idem, p_profile) queues one.
--
-- What it adds.
-- 1) kaibot.run_profile_kind: the four kinds, left to right (default, guided, flexible, custom), title and blurb.
-- 2) kaibot.run_profile_field: the settings registry. Each setting: its type and range, its Kaibo default (by level
--    where the level sets it), the kinds that may change it (default none; guided the level; flexible the level and
--    the market filter; custom all), `live` (the running engine reads it now: only `level` today; #1906-#1909 flip
--    their own flags), `is_net` (switching it off counts as a safety net off), `main_run_only`.
-- 3) kaibot.run_profile (owner, kind, name, archived_at) and kaibot.run_profile_version (append-only: a saved change
--    is a new version, never an edit). The owner is `on delete set null`: deleting an account keeps its profiles,
--    versions and events (nobody's from then on: every owner read matches auth.uid()). kaibot.run_profile_event (append-only): profile_saved, profile_started,
--    profile_deleted, safety_net_off, safety_net_on with before and after. These are the profile's own log; the
--    engine's hash-chained kaibot.event is not written from SQL.
-- 4) kaibot.run gains profile_id and profile_version (null: a run started before profiles).
-- 5) Owner-only RPCs (SECURITY DEFINER, empty search_path, authenticated; anon nothing): kb_profile_capabilities,
--    kb_profile_list, kb_profile_get, kb_profile_save, kb_profile_delete (archives; refused while a run or a queued
--    new run uses it), kb_profile_events, kb_run_profile, and kb_new_run(p_amount, p_level, p_idem, p_profile): the
--    level comes from the profile; the command names the profile and its version. 0002's three-argument kb_new_run
--    stays. A level change saved on a profile with an active run, or with a new run waiting to start, queues the
--    existing set_level command.
-- 6) kb_engine_run_profile(p_run, p_as_of) for the service role only: the version in force at p_as_of,
--    never older than the one the run was started from (point-in-time; the engine reads it at the session open, #1906 onwards).
-- Values are refused, never clamped (22023 with the setting's key as the hint). With any net off a save needs
-- p_confirm = 'turn off' (KB428). Decision 31 section 4: Custom's relaxed values change nothing in the engine until
-- #1907/#1908 make them live, and then on paper only.
--
-- Additive: new tables, two nullable columns, new functions. Changes no trading behaviour.
--
-- Check after applying (read-only):
--   select count(*) from kaibot.run_profile_field;                                                          -- 27
--   select array_agg(key) from kaibot.run_profile_field where live;                                         -- {level}
--   select has_function_privilege('anon', 'public.kb_profile_save(bigint, text, text, jsonb, text, integer, text)', 'execute'); -- false
--   select has_function_privilege('authenticated', 'public.kb_engine_run_profile(bigint, timestamptz)', 'execute');           -- false
--   select has_function_privilege('service_role', 'public.kb_engine_run_profile(bigint, timestamptz)', 'execute');            -- true

begin;

-- #1519 (audit 6 B6-3): refuses to run over a database that already has a later migration, so re-running this
-- file can never put back older function bodies (docs/ops/migrations_pending.md, "Never").
do $kb_level$
declare lvl integer;
begin
  if to_regprocedure('public.kb_schema_level()') is not null then
    execute 'select public.kb_schema_level()' into lvl;
    if lvl > 103 then
      raise exception '0103 is older than this database (schema level %): an applied migration is never run again (#1519)', lvl;
    end if;
  end if;
end
$kb_level$;

set local lock_timeout = '5s';  -- audit 8 O8-9 (#2040): alter table kaibot.run and its index take a short ACCESS EXCLUSIVE lock.
-- Behind a long reader every later read would queue: after 5 s the file fails, nothing changed; run it again

-- ---------- 1) the kinds ----------
create table if not exists kaibot.run_profile_kind (
  kind  text primary key check (kind in ('default', 'guided', 'flexible', 'custom')),
  ord   int not null unique,
  title text not null,
  blurb text not null
);
alter table kaibot.run_profile_kind enable row level security;
revoke all on table kaibot.run_profile_kind from public, anon, authenticated;

insert into kaibot.run_profile_kind (kind, ord, title, blurb) values
  ('default', 1, 'Kaibo default', 'Kaibo does it all. Nothing to set: every safety net is on and explained.'),
  ('guided', 2, 'Guided', 'You choose how bold. Every safety net and the market filter stay on.'),
  ('flexible', 3, 'Flexible', 'You choose how bold and may switch the market filter off. Every other safety net stays on.'),
  ('custom', 4, 'Custom', 'Every dial is yours: the stocks, the rule, when to sell, every limit and safety net. All start on. Paper only.')
on conflict (kind) do nothing;

-- ---------- 2) the settings registry ----------
create table if not exists kaibot.run_profile_field (
  key           text primary key check (key ~ '^[a-z][a-z0-9_]{1,40}$'),
  ord           int not null unique,
  grp           text not null check (grp in ('level', 'stocks', 'algorithm', 'market_filter', 'sell', 'limits', 'nets')),
  label         text not null,
  help          text not null,
  warning       text,
  type          text not null check (type in ('enum', 'bool', 'number', 'int', 'symbols', 'sectors', 'list_id')),
  options       text[],
  min           numeric,
  max           numeric,
  step          numeric,
  unit          text check (unit in ('%', 'names')),
  off_ok        boolean not null default false,
  is_net        boolean not null default false,
  default_value jsonb not null,
  by_level      boolean not null default false,
  kinds         text[] not null,
  live          boolean not null default false,
  main_run_only boolean not null default false
);
alter table kaibot.run_profile_field enable row level security;
revoke all on table kaibot.run_profile_field from public, anon, authenticated;

insert into kaibot.run_profile_field (key, ord, grp, label, help, warning, type, options, min, max, step, unit, off_ok,
                                      is_net, default_value, by_level, kinds, live, main_run_only) values
  ('level', 1, 'level', 'How bold', 'Steady, Balanced or Hunter: sets the most in one stock, in stocks overall and the run end.', null,
   'enum', array['conservative', 'balanced', 'aggressive'], null, null, null, null, false, false, '"balanced"', false,
   array['guided', 'flexible', 'custom'], true, false),
  ('universe', 2, 'stocks', 'Which stocks', 'The S&P 500 as it is each day, chosen sectors, one of your lists, or stocks you pick.', null,
   'enum', array['sp500', 'sectors', 'list', 'picked'], null, null, null, null, false, false, '"sp500"', false,
   array['custom'], false, false),
  ('universe_sectors', 3, 'stocks', 'Sectors', 'The S&P 500 sectors to trade in (when Which stocks is Sectors).', null,
   'sectors', array['XLB', 'XLC', 'XLE', 'XLF', 'XLI', 'XLK', 'XLP', 'XLRE', 'XLU', 'XLV', 'XLY'], 1, 11, null, null,
   false, false, '[]', false, array['custom'], false, false),
  ('universe_list_id', 4, 'stocks', 'My list', 'One of your checked stock lists (when Which stocks is My list).', null,
   'list_id', null, null, null, null, null, false, false, 'null', false, array['custom'], false, false),
  ('universe_symbols', 5, 'stocks', 'Picked stocks', 'The stocks you pick (when Which stocks is Picked).', null,
   'symbols', null, 1, 50, null, null, false, false, '[]', false, array['custom'], false, false),
  ('universe_exclude', 6, 'stocks', 'Never buy', 'Stocks Kaibo never buys in this profile.', null,
   'symbols', null, 0, 100, null, null, false, false, '[]', false, array['custom'], false, false),
  ('rule', 7, 'algorithm', 'The rule', 'How stocks are chosen. trend_momentum is a paper experiment until 31 Jan 2027.', null,
   'enum', array['trend_momentum', 'mom_12_1_band'], null, null, null, null, false, false, '"trend_momentum"', false,
   array['custom'], false, false),
  ('max_names', 8, 'algorithm', 'How many stocks at most', 'The most stocks the book holds at once.', null,
   'int', null, 1, 50, 1, 'names', false, false, '30', false, array['custom'], false, false),
  ('enter_top_pct', 9, 'algorithm', 'Buy from the top', 'Buys only stocks in this top share of the ranking.', null,
   'number', null, 5, 50, 1, '%', false, false, '20', false, array['custom'], false, false),
  ('exit_top_pct', 10, 'algorithm', 'Keep while in the top', 'Sells a stock once it leaves this top share of the ranking.', null,
   'number', null, 5, 100, 1, '%', false, false, '20', false, array['custom'], false, false),
  ('atr_risk_pct', 11, 'algorithm', 'Size per stock', 'What a normal day''s move of one stock may cost, as a share of the pot.', null,
   'number', null, 0.05, 1, 0.05, '%', false, false, '0.1', false, array['custom'], false, false),
  ('schedule', 12, 'algorithm', 'How often it decides', 'When the rule looks again: weekly or monthly, after the close.', null,
   'enum', array['weekly', 'monthly'], null, null, null, null, false, false, '"weekly"', false, array['custom'], false, false),
  ('market_filter', 13, 'market_filter', 'Market filter', 'Buys only while SPY is above its 200-day average.',
   'Without it Kaibo also buys in a falling market, as in 2008 or 2022.',
   'bool', null, null, null, null, null, true, false, 'true', false, array['flexible', 'custom'], false, false),
  ('trend_exit', 14, 'sell', 'Sell when the trend breaks', 'Sells a stock that falls below its 100-day average or jumps more than 15% in a day.',
   'Without it a stock whose trend has broken is kept until it leaves the top band.',
   'bool', null, null, null, null, null, true, true, 'true', false, array['custom'], false, false),
  ('run_end_pct', 15, 'sell', 'Sell everything at this fall from the peak', 'Ends the run and sells the book at this fall from its best value.',
   'Without the run end, a 1987-style day could cost about a third of the pot, and nothing stops a slide.',
   'number', null, 2, 100, 1, '%', true, true, '{"conservative": 13, "balanced": 21, "aggressive": 27}', true,
   array['custom'], false, false),
  ('max_name_pct', 16, 'limits', 'Most in one stock', 'The largest share of the pot one stock may take.',
   'Without it one stock can take the whole pot: one bad night can cost most of it.',
   'number', null, 1, 100, 1, '%', true, true, '{"conservative": 10, "balanced": 15, "aggressive": 20}', true,
   array['custom'], false, false),
  ('max_exposure_pct', 17, 'limits', 'Most in stocks overall', 'The share of the pot that may be in stocks; the rest stays cash.', null,
   'number', null, 0, 100, 1, '%', false, false, '{"conservative": 30, "balanced": 60, "aggressive": 100}', true,
   array['custom'], false, false),
  ('max_sector_pct', 18, 'limits', 'Most in one sector', 'The largest share of the pot one sector may take.',
   'Without it one sector''s bad day hits the whole book at once.',
   'number', null, 5, 100, 1, '%', true, true, '40', false, array['custom'], false, false),
  ('min_cash_pct', 19, 'limits', 'Cash kept aside', 'Cash always kept, on top of the 3% reserve for fees and price moves.',
   'Without it an order can be refused for want of cash at the worst moment.',
   'number', null, 0, 50, 1, '%', true, true, '1', false, array['custom'], false, false),
  ('max_gap_loss_pct', 20, 'limits', 'Overnight gap test per stock', 'Refuses a buy whose overnight gap could cost more than this share of the pot.',
   'Without it a single stock''s overnight crash is not checked before buying.',
   'number', null, 1, 100, 1, '%', true, true, '15', false, array['custom'], false, false),
  ('daily_loss_pct', 21, 'limits', 'Daily loss cap', 'Stops buying for the day after this loss. Off in Kaibo default: the run end is the loss line.',
   'Without it nothing stops buying on a bad day except the run end.',
   'number', null, 0.5, 20, 0.5, '%', true, true, 'null', false, array['custom'], false, false),
  ('pass_cap', 22, 'limits', 'Orders per pass (backstop)', 'At most 120 orders and 1.5x the pot traded in one pass.',
   'Without it a fault could send hundreds of orders in one pass.',
   'bool', null, null, null, null, null, true, true, 'true', false, array['custom'], false, false),
  ('net_failsafe_stops', 23, 'nets', 'Emergency stops under held stocks', 'A resting stop under every held stock, at the broker, in case Kaibo goes silent.',
   'Without them a stock can fall all day while Kaibo is offline.',
   'bool', null, null, null, null, null, true, true, 'true', false, array['custom'], false, false),
  ('net_watchdog', 24, 'nets', 'Backup guard', 'A second process that halts and protects the book if the engine stalls.',
   'Without it a stalled engine is noticed only by the last-resort stop.',
   'bool', null, null, null, null, null, true, true, 'true', false, array['custom'], false, true),
  ('net_deadman', 25, 'nets', 'Last-resort stop', 'Off the Mac, at 15:56 New York time: sells if Kaibo has been silent.',
   'Without it a silent Mac leaves the book unattended overnight.',
   'bool', null, null, null, null, null, true, true, 'true', false, array['custom'], false, true),
  ('net_auto_halts', 26, 'nets', 'Automatic halts', 'The kill switch, the data checks and the corporate-action guard stop buying when something is wrong.',
   'Without them Kaibo keeps buying on bad data or after a split it has not booked.',
   'bool', null, null, null, null, null, true, true, 'true', false, array['custom'], false, false),
  ('preopen_review', 27, 'nets', 'Show me first', 'The pre-open review: names to look at before the market opens.', null,
   'bool', null, null, null, null, null, false, false, 'false', false, array['custom'], false, false)
on conflict (key) do nothing;

-- ---------- 3) profiles, versions, events ----------
create table if not exists kaibot.run_profile (
  id          bigint generated always as identity primary key,
  -- nullable: deleting the account keeps the profile and its append-only versions and events (decision 31: every
  -- saved change stays recorded); a profile whose owner is gone (null) is nobody's: every owner read matches
  -- `owner = auth.uid()`, which null never does
  owner       uuid references auth.users(id) on delete set null,
  kind        text not null references kaibot.run_profile_kind(kind),
  name        text not null check (length(name) between 1 and 40),
  created_at  timestamptz not null default now(),
  updated_at  timestamptz not null default now(),
  archived_at timestamptz
);
create unique index if not exists run_profile_name on kaibot.run_profile (owner, lower(name)) where archived_at is null;
alter table kaibot.run_profile enable row level security;
revoke all on table kaibot.run_profile from public, anon, authenticated;

create table if not exists kaibot.run_profile_version (
  profile_id bigint not null references kaibot.run_profile(id),
  version    int not null check (version >= 1),
  settings   jsonb not null check (jsonb_typeof(settings) = 'object'),
  nets_off   text[] not null default '{}',
  idem       text not null unique,
  created_at timestamptz not null default clock_timestamp(),
  primary key (profile_id, version)
);
alter table kaibot.run_profile_version enable row level security;
revoke all on table kaibot.run_profile_version from public, anon, authenticated;

create table if not exists kaibot.run_profile_event (
  id         bigint generated always as identity primary key,
  at         timestamptz not null default clock_timestamp(),
  profile_id bigint not null references kaibot.run_profile(id),
  version    int,
  type       text not null check (type in ('profile_saved', 'profile_started', 'profile_deleted', 'safety_net_off',
                                           'safety_net_on')),
  detail     jsonb not null default '{}' check (jsonb_typeof(detail) = 'object')
);
create index if not exists run_profile_event_profile on kaibot.run_profile_event (profile_id, id desc);
alter table kaibot.run_profile_event enable row level security;
revoke all on table kaibot.run_profile_event from public, anon, authenticated;

create or replace function kaibot.run_profile_forbid() returns trigger
language plpgsql security definer set search_path = '' as $$
begin
  raise exception '% is append-only (decision 31: every saved profile change stays recorded)', tg_table_name
    using errcode = '42501';
end $$;
revoke all on function kaibot.run_profile_forbid() from public, anon, authenticated, service_role;
drop trigger if exists run_profile_version_append_only on kaibot.run_profile_version;
create trigger run_profile_version_append_only before update or delete on kaibot.run_profile_version
  for each row execute function kaibot.run_profile_forbid();
drop trigger if exists run_profile_event_append_only on kaibot.run_profile_event;
create trigger run_profile_event_append_only before update or delete on kaibot.run_profile_event
  for each row execute function kaibot.run_profile_forbid();

-- ---------- 4) the run names its profile ----------
alter table kaibot.run add column if not exists profile_id bigint references kaibot.run_profile(id);
alter table kaibot.run add column if not exists profile_version int check (profile_version is null or profile_version >= 1);
create index if not exists run_profile_id on kaibot.run (profile_id) where profile_id is not null;

-- ---------- helpers (internal: no API role may call them) ----------
create or replace function kaibot.run_profile_bad(p_key text, p_why text) returns void
language plpgsql security definer set search_path = '' as $$
begin
  raise exception '%', p_why using errcode = '22023', hint = p_key;
end $$;

-- every key, defaults filled in, by_level resolved for the effective level
create or replace function kaibot.run_profile_effective(p_kind text, p_settings jsonb) returns jsonb
language plpgsql stable security definer set search_path = '' as $$
declare
  lvl text := 'balanced';
  s jsonb := coalesce(p_settings, '{}'::jsonb);
begin
  if p_kind <> 'default' and s ? 'level' and jsonb_typeof(s->'level') = 'string' then
    lvl := s->>'level';
  end if;
  return (select jsonb_object_agg(f.key,
            case when s ? f.key and p_kind = any(f.kinds) then s->f.key
                 when f.by_level then coalesce(f.default_value->lvl, 'null'::jsonb)
                 else f.default_value end order by f.ord)
            from kaibot.run_profile_field f);
end $$;

-- audit 8, E8-5 (#2070): is this net off? false or null, or a limit at its widest number, which limits nothing: 100% in
-- one stock is the same book as "no limit in one stock" (cash kept aside: 0). engine/run_profile.NET_WIDEST is the same
create or replace function kaibot.run_profile_net_is_off(p_key text, p_value jsonb) returns boolean
language plpgsql stable security definer set search_path = '' as $$
declare
  f kaibot.run_profile_field;
  n numeric;
begin
  if p_value is null or p_value in ('false'::jsonb, 'null'::jsonb) then return true; end if;
  -- step by step, not in one query: Postgres may cast before it filters, and a switch (true) is no number
  if jsonb_typeof(p_value) <> 'number' then return false; end if;
  n := (p_value #>> '{}')::numeric;
  select * into f from kaibot.run_profile_field where key = p_key and is_net and type = 'number';
  if f.key is null then return false; end if;
  return coalesce(case when f.key = 'min_cash_pct' then n <= f.min else n >= f.max end, false);
end $$;

-- audit 8, E8-4 (#2069): the trial the no-filter addendum asks for before the first paper run with the market filter off
-- (docs/prereg/addenda/trend_momentum_nofilter_profile.md section 3): the rule's own neighbour, engine + SimBroker,
-- point-in-time universe, the base fill (the row that counts), run on or after the addendum's day
create or replace function kaibot.run_profile_nofilter_trial() returns boolean
language sql stable security definer set search_path = '' as $$
  select exists (select 1 from kaibot.trial_registry t
    where t.strategy = 'trend_momentum' and t.n_trials >= 1 and t.ts >= timestamptz '2026-12-22 00:00:00+00'
      and t."row"->'params'->>'spec' = 'trend_momentum~nofilter'
      and t."row"->>'variant' = 'engine_simbroker' and t."row"->>'universe_mode' = 'pit');
$$;

-- refuses (55000, hint market_filter) a main run without the filter before that row. A Custom profile never waits for a
-- test (the addendum's Amendment 1; the owner, 22 Dec 2026)
create or replace function kaibot.run_profile_filter_gate(p_kind text, p_settings jsonb) returns void
language plpgsql stable security definer set search_path = '' as $$
begin
  if coalesce(p_kind, '') <> 'custom'
     and kaibot.run_profile_effective(p_kind, p_settings)->'market_filter' = 'false'::jsonb
     and not kaibot.run_profile_nofilter_trial() then
    raise exception 'a run without the market filter waits for its test (trend_momentum~nofilter)'
      using errcode = '55000', hint = 'market_filter';
  end if;
end $$;

-- the nets (and off-able limits) that are off while Kaibo default, at the same level, has them on
create or replace function kaibot.run_profile_nets_off(p_kind text, p_settings jsonb) returns text[]
language plpgsql stable security definer set search_path = '' as $$
declare
  eff jsonb := kaibot.run_profile_effective(p_kind, p_settings);
  base jsonb := kaibot.run_profile_effective(p_kind, jsonb_build_object('level', eff->'level'));
begin
  return coalesce((select array_agg(f.key order by f.key)
    from kaibot.run_profile_field f
   where f.is_net
     and kaibot.run_profile_net_is_off(f.key, eff->f.key)
     and not kaibot.run_profile_net_is_off(f.key, base->f.key)), '{}');
end $$;

-- refuses (22023, hint = the key) anything the kind does not expose or the registry does not allow; never clamps
create or replace function kaibot.run_profile_check(p_kind text, p_settings jsonb, p_owner uuid) returns jsonb
language plpgsql stable security definer set search_path = '' as $$
declare
  k text;
  v jsonb;
  f kaibot.run_profile_field;
  n numeric;
  x jsonb;
  cnt int;
  eff jsonb;
begin
  if p_kind is null or not exists (select 1 from kaibot.run_profile_kind where kind = p_kind) then
    perform kaibot.run_profile_bad('kind', 'unknown profile kind');
  end if;
  if p_settings is null or jsonb_typeof(p_settings) <> 'object' then
    perform kaibot.run_profile_bad('settings', 'the settings must be an object');
  end if;
  for k, v in select e.key, e.value from jsonb_each(p_settings) e order by e.key loop
    select * into f from kaibot.run_profile_field where key = k;
    if not found then
      perform kaibot.run_profile_bad(k, format('unknown setting %s', k));
    end if;
    if not (p_kind = any(f.kinds)) then
      perform kaibot.run_profile_bad(k, format('%s is locked in this profile', k));
    end if;
    if jsonb_typeof(v) = 'null' then
      if f.type = 'number' and f.off_ok then continue; end if;
      if f.type = 'list_id' then continue; end if;
      perform kaibot.run_profile_bad(k, format('%s cannot be empty', k));
    end if;
    if f.type = 'enum' then
      if jsonb_typeof(v) <> 'string' or not ((v #>> '{}') = any(f.options)) then
        perform kaibot.run_profile_bad(k, format('%s must be one of %s', k, array_to_string(f.options, ', ')));
      end if;
    elsif f.type = 'bool' then
      if jsonb_typeof(v) <> 'boolean' then
        perform kaibot.run_profile_bad(k, format('%s must be true or false', k));
      end if;
    elsif f.type in ('number', 'int') then
      if jsonb_typeof(v) <> 'number' then
        perform kaibot.run_profile_bad(k, format('%s must be a number', k));
      end if;
      n := (v #>> '{}')::numeric;
      if f.type = 'int' and n <> trunc(n) then
        perform kaibot.run_profile_bad(k, format('%s must be a whole number', k));
      end if;
      if n < f.min or n > f.max then
        perform kaibot.run_profile_bad(k, format('%s must be between %s and %s', k, f.min, f.max));
      end if;
    elsif f.type in ('symbols', 'sectors') then
      if jsonb_typeof(v) <> 'array' then
        perform kaibot.run_profile_bad(k, format('%s must be a list', k));
      end if;
      cnt := jsonb_array_length(v);
      if cnt < f.min or cnt > f.max then
        perform kaibot.run_profile_bad(k, format('%s takes %s to %s entries', k, f.min, f.max));
      end if;
      for x in select a.value from jsonb_array_elements(v) a loop
        if jsonb_typeof(x) <> 'string'
           or (f.type = 'symbols' and (x #>> '{}') !~ '^[A-Z]{1,5}([.][A-Z])?$')
           or (f.type = 'sectors' and not ((x #>> '{}') = any(f.options))) then
          perform kaibot.run_profile_bad(k, format('%s has an entry that is not a valid %s', k,
                                                   case when f.type = 'symbols' then 'ticker' else 'sector' end));
        end if;
      end loop;
      if (select count(distinct a.value) from jsonb_array_elements(v) a) <> cnt then
        perform kaibot.run_profile_bad(k, format('%s lists an entry twice', k));
      end if;
    elsif f.type = 'list_id' then
      if jsonb_typeof(v) <> 'number' or (v #>> '{}')::numeric <> trunc((v #>> '{}')::numeric)
         or not exists (select 1 from kaibot.ticker_list l
                         where l.id = (v #>> '{}')::numeric and l.owner = p_owner) then
        perform kaibot.run_profile_bad(k, format('%s is not one of your lists', k));
      end if;
    end if;
  end loop;
  eff := kaibot.run_profile_effective(p_kind, p_settings);
  if (eff->>'exit_top_pct')::numeric < (eff->>'enter_top_pct')::numeric then
    perform kaibot.run_profile_bad('exit_top_pct', 'Keep while in the top must be at least Buy from the top');
  end if;
  if eff->>'universe' = 'sectors' and jsonb_array_length(eff->'universe_sectors') = 0 then
    perform kaibot.run_profile_bad('universe_sectors', 'choose at least one sector');
  elsif eff->>'universe' = 'list' and jsonb_typeof(eff->'universe_list_id') <> 'number' then
    perform kaibot.run_profile_bad('universe_list_id', 'choose one of your lists');
  elsif eff->>'universe' = 'picked' and jsonb_array_length(eff->'universe_symbols') = 0 then
    perform kaibot.run_profile_bad('universe_symbols', 'pick at least one stock');
  end if;
  return p_settings;
end $$;

create or replace function kaibot.run_profile_latest(p_id bigint) returns kaibot.run_profile_version
language sql stable security definer set search_path = '' as $$
  select * from kaibot.run_profile_version where profile_id = p_id order by version desc limit 1;
$$;

create or replace function kaibot.run_profile_active_run(p_id bigint) returns bigint
language sql stable security definer set search_path = '' as $$
  select id from kaibot.run where profile_id = p_id and status in ('scheduled', 'running', 'paused')
   order by id desc limit 1;
$$;

create or replace function kaibot.run_profile_json(p_id bigint) returns jsonb
language plpgsql stable security definer set search_path = '' as $$
declare
  p kaibot.run_profile;
  v kaibot.run_profile_version;
  eff jsonb;
begin
  select * into p from kaibot.run_profile where id = p_id;
  v := kaibot.run_profile_latest(p_id);
  eff := kaibot.run_profile_effective(p.kind, v.settings);
  return jsonb_build_object(
    'id', p.id, 'kind', p.kind, 'name', p.name, 'version', v.version, 'settings', v.settings,
    'effective', eff, 'nets_off', to_jsonb(v.nets_off),
    'market_filter_off', eff->'market_filter' = 'false'::jsonb,
    'active_run_id', kaibot.run_profile_active_run(p.id),
    'created_at', p.created_at, 'updated_at', p.updated_at);
end $$;

-- the owner's live (not archived) profile, else P0002
create or replace function kaibot.run_profile_owned(p_id bigint) returns kaibot.run_profile
language plpgsql stable security definer set search_path = '' as $$
declare p kaibot.run_profile;
begin
  select * into p from kaibot.run_profile where id = p_id and owner = (select auth.uid()) and archived_at is null;
  if p.id is null then raise exception 'no such profile' using errcode = 'P0002'; end if;
  return p;
end $$;

revoke all on function kaibot.run_profile_bad(text, text), kaibot.run_profile_effective(text, jsonb),
  kaibot.run_profile_nofilter_trial(), kaibot.run_profile_filter_gate(text, jsonb),
  kaibot.run_profile_net_is_off(text, jsonb), kaibot.run_profile_nets_off(text, jsonb), kaibot.run_profile_check(text, jsonb, uuid),
  kaibot.run_profile_latest(bigint), kaibot.run_profile_active_run(bigint), kaibot.run_profile_json(bigint),
  kaibot.run_profile_owned(bigint)
  from public, anon, authenticated, service_role;

-- ---------- 5) the dashboard's RPCs (owner only) ----------
create or replace function public.kb_profile_capabilities() returns jsonb
language plpgsql stable security definer set search_path = '' as $$
begin
  if not kaibot.is_owner() then raise exception 'not authorised' using errcode = '42501'; end if;
  return jsonb_build_object(
    'version', 1,
    'kinds', (select jsonb_agg(jsonb_build_object(
                'kind', k.kind, 'order', k.ord, 'title', k.title, 'blurb', k.blurb,
                'editable', coalesce((select jsonb_agg(f.key order by f.ord) from kaibot.run_profile_field f
                                       where k.kind = any(f.kinds)), '[]'::jsonb)) order by k.ord)
                from kaibot.run_profile_kind k),
    'fields', (select jsonb_agg(jsonb_build_object(
                 'key', f.key, 'group', f.grp, 'label', f.label, 'help', f.help, 'warning', f.warning,
                 'type', f.type, 'options', to_jsonb(f.options), 'min', f.min, 'max', f.max, 'step', f.step,
                 'unit', f.unit, 'off_ok', f.off_ok, 'is_net', f.is_net, 'default', f.default_value,
                 'by_level', f.by_level, 'kinds', to_jsonb(f.kinds), 'live', f.live,
                 'main_run_only', f.main_run_only) order by f.ord)
                 from kaibot.run_profile_field f),
    'always_on', jsonb_build_array(
      jsonb_build_object('key', 'paper_only', 'label', 'Paper only', 'help', 'Every run trades on the Alpaca paper account. No real money, ever.'),
      jsonb_build_object('key', 'one_engine', 'label', 'One engine at a time', 'help', 'Two engines can never trade the same account.'),
      jsonb_build_object('key', 'ledger', 'label', 'The ledger and its check with Alpaca', 'help', 'Every order and fill is booked and compared with the broker.'),
      jsonb_build_object('key', 'clock_skew', 'label', 'Clock check', 'help', 'Nothing is sent while the Mac''s clock is off.'),
      jsonb_build_object('key', 'point_in_time', 'label', 'Point-in-time data', 'help', 'Decisions use only data that existed at the time.'),
      jsonb_build_object('key', 'no_llm_sizing', 'label', 'No AI sets price, size, stop or exit', 'help', 'The AI may only veto or downgrade.'),
      jsonb_build_object('key', 'long_only', 'label', 'Long only, no leverage', 'help', 'Kaibo only buys with the cash in the pot.'),
      jsonb_build_object('key', 'logged', 'label', 'Every change logged', 'help', 'Each saved setting and each net switched off is recorded.'),
      jsonb_build_object('key', 'stop_and_sell', 'label', 'Stop and sell', 'help', 'Your own button works on every run, whatever its settings.')));
end $$;

create or replace function public.kb_profile_list() returns jsonb
language plpgsql stable security definer set search_path = '' as $$
begin
  if not kaibot.is_owner() then raise exception 'not authorised' using errcode = '42501'; end if;
  return coalesce((select jsonb_agg(kaibot.run_profile_json(p.id) order by p.id) from kaibot.run_profile p
                    where p.owner = (select auth.uid()) and p.archived_at is null), '[]'::jsonb);
end $$;

create or replace function public.kb_profile_get(p_id bigint) returns jsonb
language plpgsql stable security definer set search_path = '' as $$
declare p kaibot.run_profile;
begin
  if not kaibot.is_owner() then raise exception 'not authorised' using errcode = '42501'; end if;
  p := kaibot.run_profile_owned(p_id);
  return kaibot.run_profile_json(p.id) || jsonb_build_object('versions',
    (select jsonb_agg(jsonb_build_object('version', v.version, 'created_at', v.created_at, 'settings', v.settings,
                                         'nets_off', to_jsonb(v.nets_off)) order by v.version desc)
       from kaibot.run_profile_version v where v.profile_id = p.id));
end $$;

create or replace function public.kb_profile_save(p_id bigint, p_kind text, p_name text, p_settings jsonb, p_idem text,
                                                  p_base_version integer default null, p_confirm text default null)
returns jsonb
language plpgsql security definer set search_path = '' as $$
declare
  uid uuid := (select auth.uid());
  p kaibot.run_profile;
  prev kaibot.run_profile_version;
  nm text := btrim(coalesce(p_name, ''));
  s jsonb;
  off text[];
  prev_off text[];
  prev_eff jsonb;
  eff jsonb;
  ver int;
  changed boolean := false;
  queued boolean := false;
  run_id bigint;
  waiting text;
  for_run boolean;
  f record;
begin
  if not kaibot.is_owner() then raise exception 'not authorised' using errcode = '42501'; end if;
  if p_idem is null or length(p_idem) < 8 or length(p_idem) > 100 then
    perform kaibot.run_profile_bad('idem', 'idempotency key required');
  end if;
  -- the same click again: answer what it saved
  select v.* into prev from kaibot.run_profile_version v join kaibot.run_profile rp on rp.id = v.profile_id
   where v.idem = p_idem and rp.owner = uid;
  if prev.profile_id is not null then
    return kaibot.run_profile_json(prev.profile_id) || jsonb_build_object('saved', false, 'level_change_queued', false);
  end if;
  if length(nm) < 1 or length(nm) > 40 then perform kaibot.run_profile_bad('name', 'a name of 1 to 40 characters'); end if;
  s := kaibot.run_profile_check(p_kind, p_settings, uid);
  off := kaibot.run_profile_nets_off(p_kind, s);
  if cardinality(off) > 0 and lower(btrim(coalesce(p_confirm, ''))) <> 'turn off' then
    raise exception 'type "turn off" to save with a safety net off' using errcode = 'KB428',
      hint = array_to_string(off, ',');
  end if;
  if exists (select 1 from kaibot.run_profile o where o.owner = uid and o.archived_at is null
              and lower(o.name) = lower(nm) and o.id is distinct from p_id) then
    raise exception 'another profile has this name' using errcode = '23505', hint = 'name';
  end if;

  if p_id is null then
    if (select count(*) from kaibot.run_profile o where o.owner = uid and o.archived_at is null) >= 20 then
      raise exception 'at most 20 profiles' using errcode = '54000';
    end if;
    insert into kaibot.run_profile (owner, kind, name) values (uid, p_kind, nm) returning * into p;
    prev_eff := kaibot.run_profile_effective(p_kind, '{}'::jsonb);
    ver := 1;
    changed := true;
  else
    select * into p from kaibot.run_profile where id = p_id and owner = uid and archived_at is null for update;
    if p.id is null then raise exception 'no such profile' using errcode = 'P0002'; end if;
    if p.kind <> p_kind then
      raise exception 'the kind of a profile never changes: save a new profile' using errcode = '55000';
    end if;
    prev := kaibot.run_profile_latest(p.id);
    if p_base_version is not null and p_base_version <> prev.version then
      raise exception 'the profile changed since you read it; read it again' using errcode = 'KB409',
        hint = prev.version::text;
    end if;
    prev_eff := kaibot.run_profile_effective(p.kind, prev.settings);
    ver := prev.version + 1;
    -- audit 8, E8-4: nor is the filter switched off under a run of this profile (or one waiting to start) before it
    if kaibot.run_profile_active_run(p.id) is not null or exists (select 1 from kaibot.command c
         where c.kind = 'new_run' and c.applied_at is null and c.payload->>'profile_id' = p.id::text) then
      perform kaibot.run_profile_filter_gate(p.kind, s);
    end if;
    changed := prev.settings <> s;
    if p.name <> nm then
      update kaibot.run_profile set name = nm, updated_at = now() where id = p.id returning * into p;
      if not changed then
        return kaibot.run_profile_json(p.id) || jsonb_build_object('saved', true, 'level_change_queued', false);
      end if;
    elsif not changed then
      return kaibot.run_profile_json(p.id) || jsonb_build_object('saved', false, 'level_change_queued', false);
    end if;
  end if;

  eff := kaibot.run_profile_effective(p.kind, s);
  insert into kaibot.run_profile_version (profile_id, version, settings, nets_off, idem)
    values (p.id, ver, s, off, p_idem);
  update kaibot.run_profile set updated_at = now() where id = p.id;
  insert into kaibot.run_profile_event (profile_id, version, type, detail)
    values (p.id, ver, 'profile_saved', jsonb_build_object('name', p.name, 'before', case when ver = 1 then null else prev.settings end,
                                                           'after', s));
  prev_off := case when ver = 1 then '{}'::text[] else prev.nets_off end;
  for f in select fl.key from kaibot.run_profile_field fl where fl.is_net order by fl.ord loop
    if f.key = any(off) and not (f.key = any(prev_off)) then
      insert into kaibot.run_profile_event (profile_id, version, type, detail)
        values (p.id, ver, 'safety_net_off', jsonb_build_object('key', f.key, 'before', prev_eff->f.key, 'after', eff->f.key));
    elsif f.key = any(prev_off) and not (f.key = any(off)) then
      insert into kaibot.run_profile_event (profile_id, version, type, detail)
        values (p.id, ver, 'safety_net_on', jsonb_build_object('key', f.key, 'before', prev_eff->f.key, 'after', eff->f.key));
    end if;
  end loop;

  -- Guided end to end today: the profile's active run changes level through the existing command (next session)
  run_id := kaibot.run_profile_active_run(p.id);
  -- audit 8 round 4: while a new run waits (the old book is being sold), the engine keeps every later command behind it,
  -- so a level change queued now reaches THAT run. It is queued when the newest waiting new run is this profile's own
  -- (its command froze the level before this save), and not when it is another's: that run would get this level.
  select c.payload->>'profile_id' into waiting from kaibot.command c
   where c.kind = 'new_run' and c.applied_at is null order by c.id desc limit 1;
  if found then for_run := waiting is not distinct from p.id::text; else for_run := run_id is not null; end if;
  if for_run and (prev_eff->>'level') is distinct from (eff->>'level') then
    insert into kaibot.command (idempotency_key, kind, payload)
      values ('profile:' || p_idem, 'set_level', jsonb_build_object('level', eff->>'level'))
      on conflict (idempotency_key) do nothing;
    queued := true;
  end if;
  return kaibot.run_profile_json(p.id) || jsonb_build_object('saved', true, 'level_change_queued', queued);
end $$;

create or replace function public.kb_profile_delete(p_id bigint) returns jsonb
language plpgsql security definer set search_path = '' as $$
declare p kaibot.run_profile;
begin
  if not kaibot.is_owner() then raise exception 'not authorised' using errcode = '42501'; end if;
  p := kaibot.run_profile_owned(p_id);
  if kaibot.run_profile_active_run(p.id) is not null
     or exists (select 1 from kaibot.command c where c.kind = 'new_run' and c.applied_at is null
                 and c.payload->>'profile_id' = p.id::text) then
    raise exception 'a run uses this profile: stop it first' using errcode = '55000';
  end if;
  update kaibot.run_profile set archived_at = now(), updated_at = now() where id = p.id;
  insert into kaibot.run_profile_event (profile_id, version, type, detail)
    values (p.id, (kaibot.run_profile_latest(p.id)).version, 'profile_deleted', jsonb_build_object('name', p.name));
  return jsonb_build_object('deleted', true, 'id', p.id);
end $$;

create or replace function public.kb_profile_events(p_id bigint, p_limit integer default 50) returns jsonb
language plpgsql stable security definer set search_path = '' as $$
declare p kaibot.run_profile;
begin
  if not kaibot.is_owner() then raise exception 'not authorised' using errcode = '42501'; end if;
  p := kaibot.run_profile_owned(p_id);
  return coalesce((select jsonb_agg(jsonb_build_object('id', e.id, 'at', e.at, 'profile_id', e.profile_id,
                                                       'version', e.version, 'type', e.type, 'detail', e.detail)
                                    order by e.id desc)
                     from (select * from kaibot.run_profile_event x where x.profile_id = p.id
                            order by x.id desc limit least(greatest(coalesce(p_limit, 50), 1), 200)) e), '[]'::jsonb);
end $$;

create or replace function public.kb_new_run(p_amount numeric, p_level text, p_idem text, p_profile bigint) returns jsonb
language plpgsql security definer set search_path = '' as $$
declare
  p kaibot.run_profile;
  v kaibot.run_profile_version;
  lvl text;
  n int;
begin
  if not kaibot.is_owner() then raise exception 'not authorised' using errcode = '42501'; end if;
  if p_amount is null or p_amount < 1000 or p_amount > 100000 then raise exception 'amount must be $1,000-$100,000'; end if;
  if p_idem is null or length(p_idem) < 8 then raise exception 'idempotency key required'; end if;
  if p_profile is null then raise exception 'no such profile' using errcode = 'P0002'; end if;
  p := kaibot.run_profile_owned(p_profile);
  v := kaibot.run_profile_latest(p.id);
  lvl := kaibot.run_profile_effective(p.kind, v.settings)->>'level';
  if p_level is not null and p_level <> lvl then
    raise exception 'the level is the profile''s (%)', lvl using errcode = '22023', hint = 'level';
  end if;
  perform kaibot.run_profile_filter_gate(p.kind, v.settings);
  insert into kaibot.command (idempotency_key, kind, payload)
    values (p_idem, 'new_run', jsonb_build_object('amount_usd', p_amount, 'level', lvl, 'profile_id', p.id,
                                                  'profile_version', v.version))
    on conflict (idempotency_key) do nothing;
  get diagnostics n = row_count;
  if n > 0 then
    insert into kaibot.run_profile_event (profile_id, version, type, detail)
      values (p.id, v.version, 'profile_started', jsonb_build_object('amount_usd', p_amount, 'level', lvl, 'idem', p_idem));
  end if;
  return jsonb_build_object('queued', true, 'profile_id', p.id, 'profile_version', v.version, 'level', lvl);
end $$;

create or replace function public.kb_run_profile(p_run_id bigint) returns jsonb
language plpgsql stable security definer set search_path = '' as $$
declare
  r kaibot.run;
  p kaibot.run_profile;
  v kaibot.run_profile_version;
  eff jsonb;
begin
  if not kaibot.is_owner() then raise exception 'not authorised' using errcode = '42501'; end if;
  select * into r from kaibot.run where id = p_run_id;
  if r.id is null then raise exception 'no such run' using errcode = 'P0002'; end if;
  if r.profile_id is null then return jsonb_build_object('run_id', r.id, 'profile', null); end if;
  select * into p from kaibot.run_profile where id = r.profile_id;
  v := kaibot.run_profile_latest(p.id);
  eff := kaibot.run_profile_effective(p.kind, v.settings);
  return jsonb_build_object('run_id', r.id, 'profile', jsonb_build_object(
    'id', p.id, 'kind', p.kind, 'name', p.name, 'archived', p.archived_at is not null,
    'started_version', r.profile_version, 'current_version', v.version,
    'pending', v.version > coalesce(r.profile_version, v.version),
    'current', jsonb_build_object('settings', v.settings, 'effective', eff, 'nets_off', to_jsonb(v.nets_off),
                                  'market_filter_off', eff->'market_filter' = 'false'::jsonb)));
end $$;

-- ---------- 6) the engine's point-in-time read (service role only) ----------
create or replace function public.kb_engine_run_profile(p_run bigint, p_as_of timestamptz) returns jsonb
language plpgsql stable security definer set search_path = '' as $$
declare
  r kaibot.run;
  p kaibot.run_profile;
  v kaibot.run_profile_version;
  eff jsonb;
begin
  select * into r from kaibot.run where id = p_run;
  if r.profile_id is null then return null; end if;
  select * into p from kaibot.run_profile where id = r.profile_id;
  -- audit 8, E8-1: the version the run was started from is in force from the run's first minute, also when it was saved
  -- after that day's open; a version saved after the start waits for the next session's open
  select * into v from kaibot.run_profile_version
   where profile_id = p.id and (created_at <= p_as_of or version <= r.profile_version)
   order by version desc limit 1;
  if v.profile_id is null then return null; end if;
  eff := kaibot.run_profile_effective(p.kind, v.settings);
  return jsonb_build_object('run_id', r.id, 'profile_id', p.id, 'kind', p.kind, 'version', v.version,
                            'settings', v.settings, 'effective', eff, 'nets_off', to_jsonb(v.nets_off),
                            'market_filter_off', eff->'market_filter' = 'false'::jsonb);
end $$;

revoke all on function public.kb_profile_capabilities() from public, anon;
revoke all on function public.kb_profile_list() from public, anon;
revoke all on function public.kb_profile_get(bigint) from public, anon;
revoke all on function public.kb_profile_save(bigint, text, text, jsonb, text, integer, text) from public, anon;
revoke all on function public.kb_profile_delete(bigint) from public, anon;
revoke all on function public.kb_profile_events(bigint, integer) from public, anon;
revoke all on function public.kb_run_profile(bigint) from public, anon;
revoke all on function public.kb_new_run(numeric, text, text, bigint) from public, anon;
revoke all on function public.kb_engine_run_profile(bigint, timestamptz) from public, anon, authenticated;
grant execute on function public.kb_profile_capabilities() to authenticated;
grant execute on function public.kb_profile_list() to authenticated;
grant execute on function public.kb_profile_get(bigint) to authenticated;
grant execute on function public.kb_profile_save(bigint, text, text, jsonb, text, integer, text) to authenticated;
grant execute on function public.kb_profile_delete(bigint) to authenticated;
grant execute on function public.kb_profile_events(bigint, integer) to authenticated;
grant execute on function public.kb_run_profile(bigint) to authenticated;
grant execute on function public.kb_new_run(numeric, text, text, bigint) to authenticated;
grant execute on function public.kb_engine_run_profile(bigint, timestamptz) to service_role;

commit;
