-- 0073: the rule builder's storage (decision 25, "rule cards with a test budget"; epic #1337, stories #1341-#1343).
-- After 0014 (kaibot.ticker_list, kaibot.ticker_check, kaibot.ticker_latest, kaibot.config_universe) and 0061
-- (kaibot.is_owner with the second factor); independent of 0062-0072. Status (applied or pending):
-- docs/ops/migrations_pending.md.
--
-- Why. The owner accepted decision 25 as written on 12 Dec 2026 (in chat with Product): 3 tests a month per user;
-- build the dashboard and storage parts now, the engine side after the 16 Dec release. This file is the storage
-- only: a user's rules as the five fields of the grammar, their read-back in words, the frozen pre-registration with
-- its sha256, and the test budget. No engine code reads it yet; nothing here runs a test or touches an order.
--
-- Tables (RLS on, no privilege for anon or authenticated; the browser uses the functions below):
--   kaibot.user_rule          a rule: the five fields, the read-back, state draft | frozen | testing | tested |
--                             retired, frozen_at, prereg_text and prereg_sha256. There is no column for size, stop,
--                             exit or price: the level and risk/gate.py set them, as for every rule.
--                             A frozen rule cannot be edited (trigger); "editing" one saves a new draft (parent_id).
--   kaibot.rule_test_request  one row per frozen-and-submitted test (state queued | running | done |
--                             could_not_run). The budget counts these rows, never drafts. The engine-side runner
--                             (after 16 Dec; written up in the backend-quant issue named in the PR) moves a request on
--                             and writes `trial_id` and `result`; until then every request stays `queued`.
--
-- Functions (owner-only via kaibot.is_owner(), security definer, empty search_path; rows keyed by auth.uid(), so
-- they move to tenancy, decision 27, without a data change). Answer shapes: the comment on #1341
-- ("Answer shapes for the builder").
--   public.kb_rules()                                 the user's rules, the budget, the field menu, the user's lists
--   public.kb_rule_save(p_rule jsonb, p_id bigint)    save a draft (new, or update of a draft; a non-draft id makes
--                                                     a new draft whose parent_id is that rule); validates every
--                                                     field; refuses any key about size, stop, exit or price
--   public.kb_rule_freeze(p_id bigint, p_plan_sha256 text)
--                                                     atomic: budget check, freeze (writes the pre-registration and
--                                                     its sha256), one rule_test_request row `queued`. p_plan_sha256
--                                                     is the plan the user read (from kb_rule_save / kb_rule_result);
--                                                     a different one (the rule or its list changed) is refused.
--   public.kb_rule_budget()                           {limit 3, used, left, month, resets_on}
--   public.kb_rule_result(p_id bigint)                one rule with its plan or frozen pre-registration and its
--                                                     test; `result` is null until the runner exists
--   public.kb_rule_retire(p_id bigint)                retire a draft or a tested rule
-- Errors: 42501 not authorised; 22023 a field is wrong (message "<field>: <words>"); P0002 no such rule;
-- 55000 the rule is not in a state for this; KB409 the plan changed since it was read; KB429 no test left this
-- month (hint: the date the budget resets).
--
-- Budget: 3 tests per user per calendar month in New York time (the market's calendar, as kaibot.ticker_check's
-- day), counted as rule_test_request rows of kind 'test'. A request that could not run still counts (the rule was
-- frozen and submitted; decision 25: every run is counted). Checked under a per-user advisory lock, so two freezes
-- at once cannot both take the last test.
--
-- Additive: two new tables with their triggers, new functions, revoke and grant. No change to an existing table or
-- function; no row is written when the file is applied. Any time, also while the engine runs (the engine never calls
-- them). Changes no trading behaviour.
--
-- Check after applying (read-only):
--   select to_regclass('kaibot.user_rule') is not null and to_regclass('kaibot.rule_test_request') is not null;  -- true
--   select has_function_privilege('anon', 'public.kb_rule_freeze(bigint, text)', 'execute');            -- false
--   select has_function_privilege('authenticated', 'public.kb_rule_freeze(bigint, text)', 'execute');   -- true
--   select has_table_privilege('authenticated', 'kaibot.user_rule', 'select');                          -- false
--   select count(*) from information_schema.columns where table_schema = 'kaibot' and table_name = 'user_rule'
--      and column_name ~ '(size|stop|exit|price|qty|weight)';                                           -- 0
--   as the owner: select public.kb_rule_budget();   -- {"limit": 3, "used": 0, "left": 3, ...}

-- #1519 (audit 6 B6-3): refuses to run over a database that already has a later migration, so re-running this
-- file can never put back older function bodies (docs/ops/migrations_pending.md, "Never").
do $kb_level$
declare lvl integer;
begin
  if to_regprocedure('public.kb_schema_level()') is not null then
    execute 'select public.kb_schema_level()' into lvl;
    if lvl > 73 then
      raise exception '0073 is older than this database (schema level %): an applied migration is never run again (#1519)', lvl;
    end if;
  end if;
end
$kb_level$;

-- ---------- tables ----------
create table if not exists kaibot.user_rule (
  id              bigint generated always as identity primary key,
  owner           uuid not null,
  name            text not null check (length(name) between 1 and 40),
  parent_id       bigint references kaibot.user_rule (id),
  -- 1. universe: the S&P 500, or one of the owner's lists (kaibot.ticker_list; snapshot by value when frozen)
  universe_kind   text not null check (universe_kind in ('sp500', 'list')),
  universe_list_id bigint,
  universe_list_name text,
  universe_symbols text[],
  -- 2. signals: one or two keys of kaibot.rule_signals()
  signals         text[] not null check (cardinality(signals) between 1 and 2),
  -- 3. holds: buy from the top N, keep until below rank M (M >= N)
  hold_top        int not null check (hold_top between 5 and 30),
  keep_rank       int not null check (keep_rank between 5 and 100),
  -- 4. cadence: weekly on a day, or monthly (the first trading day of the month)
  cadence         text not null check (cadence in ('weekly', 'monthly')),
  cadence_day     text check (cadence_day in ('mon', 'tue', 'wed', 'thu', 'fri')),
  -- 5. market filter
  market_filter   text not null check (market_filter in ('none', 'index_trend')),
  why             text check (why is null or length(why) between 1 and 280),
  readback        jsonb not null,
  state           text not null default 'draft'
                  check (state in ('draft', 'frozen', 'testing', 'tested', 'retired')),
  frozen_at       timestamptz,
  prereg_text     text,
  prereg_sha256   text check (prereg_sha256 is null or prereg_sha256 ~ '^[0-9a-f]{64}$'),
  created_at      timestamptz not null default now(),
  updated_at      timestamptz not null default now(),
  retired_at      timestamptz,
  check (keep_rank >= hold_top),
  check ((cadence = 'weekly') = (cadence_day is not null)),
  check ((universe_kind = 'list') = (universe_list_id is not null)),
  check ((frozen_at is null) = (prereg_text is null) and (frozen_at is null) = (prereg_sha256 is null)),
  check (state not in ('frozen', 'testing', 'tested') or frozen_at is not null),
  check (state <> 'draft' or frozen_at is null),
  check (frozen_at is null or universe_kind = 'sp500' or universe_symbols is not null)
);
create index if not exists user_rule_owner on kaibot.user_rule (owner, id);

create table if not exists kaibot.rule_test_request (
  id              bigint generated always as identity primary key,
  rule_id         bigint not null references kaibot.user_rule (id),
  owner           uuid not null,
  kind            text not null default 'test' check (kind in ('test', 'final_check')),
  requested_at    timestamptz not null default now(),
  month           date not null,                      -- first day of the New York calendar month it counts in
  idea_no         int not null check (idea_no >= 1),  -- "idea N of yours": the owner's tests so far, this one included
  prereg_sha256   text not null check (prereg_sha256 ~ '^[0-9a-f]{64}$'),
  state           text not null default 'queued' check (state in ('queued', 'running', 'done', 'could_not_run')),
  started_at      timestamptz,
  finished_at     timestamptz,
  trial_id        text,                               -- the trial row the runner writes (kaibot.trial_registry)
  result          jsonb,                              -- the runner's answer in the gate's language; never the hold-out
  unique (rule_id, kind),
  check (result is null or state in ('done', 'could_not_run'))
);
create index if not exists rule_test_request_budget on kaibot.rule_test_request (owner, month) where kind = 'test';
create index if not exists rule_test_request_queue on kaibot.rule_test_request (requested_at) where state = 'queued';

alter table kaibot.user_rule enable row level security;
alter table kaibot.rule_test_request enable row level security;
revoke all on kaibot.user_rule, kaibot.rule_test_request from public, anon, authenticated;

-- A frozen rule is never edited: after frozen_at is set only the state (frozen -> testing -> tested, or -> retired)
-- and retired_at / updated_at may change. A frozen rule is never deleted.
create or replace function kaibot.user_rule_guard() returns trigger
language plpgsql set search_path = '' as $$
begin
  if tg_op = 'DELETE' then
    if old.frozen_at is not null then
      raise exception 'a frozen rule cannot be deleted' using errcode = '55000'; end if;
    return old;
  end if;
  if old.frozen_at is not null then
    if (new.owner, new.name, new.parent_id, new.universe_kind, new.universe_list_id, new.universe_list_name,
        new.universe_symbols, new.signals, new.hold_top, new.keep_rank, new.cadence, new.cadence_day,
        new.market_filter, new.why, new.readback, new.frozen_at, new.prereg_text, new.prereg_sha256, new.created_at)
       is distinct from
       (old.owner, old.name, old.parent_id, old.universe_kind, old.universe_list_id, old.universe_list_name,
        old.universe_symbols, old.signals, old.hold_top, old.keep_rank, old.cadence, old.cadence_day,
        old.market_filter, old.why, old.readback, old.frozen_at, old.prereg_text, old.prereg_sha256, old.created_at)
    then raise exception 'a frozen rule cannot be edited; save it as a new rule' using errcode = '55000'; end if;
    if new.state is distinct from old.state and not (
         (old.state = 'frozen' and new.state in ('testing', 'tested'))
      or (old.state = 'testing' and new.state = 'tested')
      or (old.state = 'tested' and new.state = 'retired')) then
      raise exception 'a frozen rule cannot go from % to %', old.state, new.state using errcode = '55000'; end if;
  elsif old.state = 'retired' and new.state <> 'retired' then
    raise exception 'a retired rule stays retired' using errcode = '55000';
  end if;
  return new;
end $$;
revoke all on function kaibot.user_rule_guard() from public, anon, authenticated;
drop trigger if exists user_rule_guard on kaibot.user_rule;
create trigger user_rule_guard before update or delete on kaibot.user_rule
  for each row execute function kaibot.user_rule_guard();

-- A test request is never deleted; what it was asked for never changes (only the runner's fields move on).
create or replace function kaibot.rule_test_request_guard() returns trigger
language plpgsql set search_path = '' as $$
begin
  if tg_op = 'DELETE' then
    raise exception 'a test request is never deleted (it is counted)' using errcode = '55000'; end if;
  if (new.rule_id, new.owner, new.kind, new.requested_at, new.month, new.idea_no, new.prereg_sha256)
     is distinct from (old.rule_id, old.owner, old.kind, old.requested_at, old.month, old.idea_no, old.prereg_sha256)
  then raise exception 'a test request cannot be changed' using errcode = '55000'; end if;
  if old.state in ('done', 'could_not_run') and (new.state, new.result, new.trial_id)
     is distinct from (old.state, old.result, old.trial_id) then
    raise exception 'a finished test cannot be changed' using errcode = '55000'; end if;
  return new;
end $$;
revoke all on function kaibot.rule_test_request_guard() from public, anon, authenticated;
drop trigger if exists rule_test_request_guard on kaibot.rule_test_request;
create trigger rule_test_request_guard before update or delete on kaibot.rule_test_request
  for each row execute function kaibot.rule_test_request_guard();

-- ---------- the grammar's menus ----------
-- The signal whitelist: features the engine already computes from point-in-time daily closes (read at or before the
-- decision close). `source` names the code; the engine-side compile (after 16 Dec) maps each key to it.
create or replace function kaibot.rule_signals() returns jsonb
language sql immutable set search_path = '' as $$
  select jsonb_build_array(
    jsonb_build_object('key', 'trend_90', 'label', 'Steady 90-day rise', 'better', 'higher',
      'text', 'the strongest and steadiest rise over the last 90 trading days',
      'source', 'strategies/momentum.regression_score (90 sessions)'),
    jsonb_build_object('key', 'mom_12_1', 'label', '12-month rise', 'better', 'higher',
      'text', 'the biggest rise over the last 12 months, leaving out the latest month',
      'source', 'strategies/momentum.momentum_score (252 sessions, skip 21)'),
    jsonb_build_object('key', 'mom_6_1', 'label', '6-month rise', 'better', 'higher',
      'text', 'the biggest rise over the last 6 months, leaving out the latest month',
      'source', 'strategies/momentum.momentum_score (126 sessions, skip 21)'),
    jsonb_build_object('key', 'near_high', 'label', 'Near the 52-week high', 'better', 'higher',
      'text', 'the closest to their highest close of the last 52 weeks',
      'source', 'strategies/momentum_gbm.features_at high252_gap'),
    jsonb_build_object('key', 'above_avg_100', 'label', 'Above the 100-day average', 'better', 'higher',
      'text', 'the furthest above their 100-day average',
      'source', 'strategies/momentum_gbm.features_at sma100_gap'),
    jsonb_build_object('key', 'calm', 'label', 'Calm stocks', 'better', 'lower',
      'text', 'the smallest day-to-day swings over the last 3 months',
      'source', 'strategies/momentum_gbm.features_at vol63'))
$$;
revoke all on function kaibot.rule_signals() from public, anon, authenticated;

create or replace function kaibot.rule_menu() returns jsonb
language sql immutable set search_path = '' as $$
  select jsonb_build_object(
    'universe', jsonb_build_array('sp500', 'list'),
    'signals', kaibot.rule_signals(),
    'signals_max', 2,
    'holds', jsonb_build_object('top_min', 5, 'top_max', 30, 'keep_until_rank_max', 100),
    'cadence', jsonb_build_object('every', jsonb_build_array('week', 'month'),
                                  'days', jsonb_build_array('mon', 'tue', 'wed', 'thu', 'fri')),
    'filter', jsonb_build_array('none', 'index_trend'),
    'why_max', 280,
    'kaibo_sets', jsonb_build_array('size', 'caps', 'stop line', 'exits', 'order type and time'))
$$;
revoke all on function kaibot.rule_menu() from public, anon, authenticated;

-- ---------- helpers ----------
-- Every key anywhere in a jsonb value (objects inside arrays too).
create or replace function kaibot.rule_json_keys(p jsonb) returns setof text
language sql immutable set search_path = '' as $$
  with recursive walk(v) as (
    select p
    union all
    select c.v from walk w, lateral (
      select e.value as v from jsonb_each(case when jsonb_typeof(w.v) = 'object' then w.v else '{}'::jsonb end) e
      union all
      select a.value from jsonb_array_elements(case when jsonb_typeof(w.v) = 'array' then w.v else '[]'::jsonb end) a
    ) c)
  select k from walk w, lateral jsonb_object_keys(case when jsonb_typeof(w.v) = 'object' then w.v else '{}'::jsonb end) k
$$;
revoke all on function kaibot.rule_json_keys(jsonb) from public, anon, authenticated;

-- A symbol accepted by the ticker check (the catalogue, or its latest check accepted), as kb_ticker_lists shows it.
create or replace function kaibot.rule_symbol_ok(p_symbol text) returns boolean
language sql stable set search_path = '' as $$
  select exists (select 1 from kaibot.config_universe u where u.symbol = p_symbol)
      or coalesce((kaibot.ticker_latest(p_symbol)).status = 'accepted', false)
$$;
revoke all on function kaibot.rule_symbol_ok(text) from public, anon, authenticated;

-- The five lines in words, keyed as kb_rule_card's lines (picks_from, looks_for, holds, decides, stays_out_when).
create or replace function kaibot.rule_readback(r kaibot.user_rule) returns jsonb
language plpgsql stable set search_path = '' as $$
declare
  sig jsonb := kaibot.rule_signals();
  looks text; picks text; decides text; dayname text; n int;
begin
  select string_agg(s->>'text', ', and ' order by x.i) into looks
    from unnest(r.signals) with ordinality x(k, i), jsonb_array_elements(sig) s where s->>'key' = x.k;
  if cardinality(r.signals) = 2 then
    looks := looks || ' (each stock gets one rank per signal; the two ranks count equally)';
  end if;
  if r.universe_kind = 'sp500' then
    picks := 'the stocks in the S&P 500 on each decision day (kaibo''s usual price and trading-volume floors apply)';
  else
    n := coalesce(cardinality(r.universe_symbols),
                  (select cardinality(l.symbols) from kaibot.ticker_list l
                    where l.id = r.universe_list_id and l.owner = r.owner));
    picks := 'the stocks of your list "' || coalesce(r.universe_list_name, '?') || '"'
             || case when n is null then ' (the list no longer exists)' else ' (' || n || ' stocks)' end;
  end if;
  dayname := case r.cadence_day when 'mon' then 'Monday' when 'tue' then 'Tuesday' when 'wed' then 'Wednesday'
                                when 'thu' then 'Thursday' when 'fri' then 'Friday' end;
  decides := case r.cadence
    when 'weekly' then 'once a week, on ' || dayname || ', from the closing prices of the trading day before. If '
      || dayname || ' is a holiday, on the next trading day of that week. kaibo sets the order time'
    else 'once a month, on the first trading day of the month, from the closing prices of the trading day before. '
      || 'kaibo sets the order time' end;
  return jsonb_build_array(
    jsonb_build_object('key', 'picks_from', 'label', 'Picks from', 'text', picks),
    jsonb_build_object('key', 'looks_for', 'label', 'Looks for', 'text', coalesce(looks, '?')),
    jsonb_build_object('key', 'holds', 'label', 'Holds', 'text',
      'up to ' || r.hold_top || ' stocks, bought from the top ' || r.hold_top || ' of the list. It keeps a stock '
      || 'until it falls below rank ' || r.keep_rank || '. kaibo sets how much of each, the stop line and the exits'),
    jsonb_build_object('key', 'decides', 'label', 'Decides', 'text', decides),
    jsonb_build_object('key', 'stays_out_when', 'label', 'Stays out when', 'text',
      case r.market_filter when 'index_trend'
        then 'SPY (the S&P 500) closes below its 200-day average: then it buys nothing new and keeps what it holds '
             || 'until each stock''s own sell signal'
        else 'never: it buys what ranks highest whatever the market does' end));
end $$;
revoke all on function kaibot.rule_readback(kaibot.user_rule) from public, anon, authenticated;

-- The test plan in words: what the freeze writes below its header. Deterministic: the same rule and list give the
-- same text, so its sha256 tells whether the user froze what they read.
create or replace function kaibot.rule_plan(r kaibot.user_rule) returns text
language plpgsql stable set search_path = '' as $$
declare
  syms text[] := r.universe_symbols;
  lines text := '';
  l jsonb;
begin
  if r.universe_kind = 'list' and syms is null then
    select l2.symbols into syms from kaibot.ticker_list l2 where l2.id = r.universe_list_id and l2.owner = r.owner;
  end if;
  for l in select * from jsonb_array_elements(kaibot.rule_readback(r)) loop
    lines := lines || '- **' || (l->>'label') || ':** ' || (l->>'text') || E'\n';
  end loop;
  return '## The rule' || E'\n\n' || lines
    || '- **Fields:** universe=' || r.universe_kind
       || case when r.universe_kind = 'list' then ' [' || coalesce(array_to_string(syms, ' '), '') || ']' else '' end
       || '; signals=' || array_to_string(r.signals, ',') || '; holds=top ' || r.hold_top
       || ', keep until rank ' || r.keep_rank || '; cadence=' || r.cadence || coalesce(' ' || r.cadence_day, '')
       || '; filter=' || r.market_filter || E'\n\n'
    || '## Hypothesis' || E'\n\n' || coalesce(r.why, '(not written yet)') || E'\n\n'
    || '## What is fixed by kaibo, not by the rule' || E'\n\n'
    || 'Size, caps, the stop line, exits, the order type and time come from the level and risk/gate.py. '
    || 'No LLM sets price, size, stop or exit.' || E'\n\n'
    || '## How it is judged' || E'\n\n'
    || '- **Primary metric:** the gate''s: after costs and at doubled costs, against SPY at the rule''s own exposure, '
    || 'with the chance interval and the power line (decisions 16, 18, 21).' || E'\n'
    || '- **Primary hypothesis:** false (a user rule is exploratory; it is deflated by every idea tried, '
    || 'decision 23).' || E'\n'
    || '- **Neighbours:** none declared; one frozen rule is one test.' || E'\n'
    || '- **Data:** the design window only. The hold-out is never shown; one final check on it, once, on request.'
    || E'\n'
    || '- **design_saw_holdout:** unknown (the builder never shows the hold-out, but the user may have seen prices '
    || 'elsewhere), so a final check on the hold-out is a consistency check, not an out-of-sample test.' || E'\n'
    || '- **Paper only.** It may run on a paper pot as a labelled experiment only after it passes its own test.'
    || E'\n';
end $$;
revoke all on function kaibot.rule_plan(kaibot.user_rule) from public, anon, authenticated;

create or replace function kaibot.rule_sha256(p text) returns text
language sql immutable set search_path = '' as $$ select encode(sha256(convert_to(p, 'UTF8')), 'hex') $$;
revoke all on function kaibot.rule_sha256(text) from public, anon, authenticated;

create or replace function kaibot.rule_month(p_ts timestamptz) returns date
language sql stable set search_path = '' as $$
  select date_trunc('month', p_ts at time zone 'America/New_York')::date $$;
revoke all on function kaibot.rule_month(timestamptz) from public, anon, authenticated;

create or replace function kaibot.rule_budget(p_owner uuid) returns jsonb
language sql stable set search_path = '' as $$
  select jsonb_build_object('limit', 3, 'used', u.used, 'left', greatest(3 - u.used, 0),
    'month', to_char(m.m, 'YYYY-MM'), 'resets_on', (m.m + interval '1 month')::date,
    'timezone', 'America/New_York', 'counts', 'frozen and submitted tests; drafts never count')
  from (select kaibot.rule_month(now()) as m) m,
       lateral (select count(*)::int as used from kaibot.rule_test_request t
                 where t.owner = p_owner and t.kind = 'test' and t.month = m.m) u
$$;
revoke all on function kaibot.rule_budget(uuid) from public, anon, authenticated;

-- What stops a draft from being frozen now (empty array: it can be frozen).
create or replace function kaibot.rule_blockers(r kaibot.user_rule) returns jsonb
language plpgsql stable set search_path = '' as $$
declare
  b jsonb := '[]'; syms text[]; bad text[];
begin
  if r.state <> 'draft' then return jsonb_build_array(jsonb_build_object('code', 'not_draft')); end if;
  if r.why is null then b := b || jsonb_build_object('code', 'why_missing'); end if;
  if r.universe_kind = 'list' then
    select l.symbols into syms from kaibot.ticker_list l where l.id = r.universe_list_id and l.owner = r.owner;
    if syms is null then
      b := b || jsonb_build_object('code', 'list_missing');
    else
      if cardinality(syms) < r.hold_top then
        b := b || jsonb_build_object('code', 'list_too_small', 'size', cardinality(syms), 'holds', r.hold_top);
      end if;
      select array_agg(s order by s) into bad from unnest(syms) s where not kaibot.rule_symbol_ok(s);
      if bad is not null then b := b || jsonb_build_object('code', 'tickers_not_accepted', 'symbols', to_jsonb(bad));
      end if;
    end if;
  end if;
  if (kaibot.rule_budget(r.owner)->>'left')::int = 0 then
    b := b || jsonb_build_object('code', 'budget_used_up', 'resets_on', kaibot.rule_budget(r.owner)->'resets_on');
  end if;
  return b;
end $$;
revoke all on function kaibot.rule_blockers(kaibot.user_rule) from public, anon, authenticated;

-- One rule as the answers show it.
create or replace function kaibot.rule_view(r kaibot.user_rule) returns jsonb
language sql stable set search_path = '' as $$
  select jsonb_build_object(
    'id', r.id, 'name', r.name, 'state', r.state, 'parent_id', r.parent_id,
    'created_at', r.created_at, 'updated_at', r.updated_at, 'frozen_at', r.frozen_at, 'retired_at', r.retired_at,
    'fields', jsonb_build_object(
      'universe', case when r.universe_kind = 'sp500' then jsonb_build_object('kind', 'sp500')
                  else jsonb_build_object('kind', 'list', 'list_id', r.universe_list_id,
                         'list_name', r.universe_list_name, 'symbols', to_jsonb(r.universe_symbols)) end,
      'signals', to_jsonb(r.signals),
      'holds', jsonb_build_object('top', r.hold_top, 'keep_until_rank', r.keep_rank),
      'cadence', case when r.cadence = 'weekly' then jsonb_build_object('every', 'week', 'day', r.cadence_day)
                 else jsonb_build_object('every', 'month') end,
      'filter', r.market_filter,
      'why', r.why),
    'readback', case when r.frozen_at is null then kaibot.rule_readback(r) else r.readback end,
    'plan_sha256', case when r.state = 'draft' then kaibot.rule_sha256(kaibot.rule_plan(r)) end,
    'prereg_sha256', r.prereg_sha256,
    'blocked_by', case when r.state = 'draft' then kaibot.rule_blockers(r) else '[]'::jsonb end,
    'can_freeze', r.state = 'draft' and kaibot.rule_blockers(r) = '[]'::jsonb,
    'test', (select jsonb_build_object('request_id', t.id, 'state', t.state, 'requested_at', t.requested_at,
                     'idea_no', t.idea_no, 'month', to_char(t.month, 'YYYY-MM'), 'finished_at', t.finished_at,
                     'has_result', t.result is not null)
               from kaibot.rule_test_request t where t.rule_id = r.id and t.kind = 'test'))
$$;
revoke all on function kaibot.rule_view(kaibot.user_rule) from public, anon, authenticated;

-- ---------- the owner's functions ----------
create or replace function public.kb_rules() returns jsonb
language plpgsql stable security definer set search_path = '' as $$
declare me uuid := (select auth.uid());
begin
  if not kaibot.is_owner() then raise exception 'not authorised' using errcode = '42501'; end if;
  return jsonb_build_object(
    'rules', coalesce((select jsonb_agg(kaibot.rule_view(r) order by r.id desc)
                         from kaibot.user_rule r where r.owner = me), '[]'::jsonb),
    'budget', kaibot.rule_budget(me),
    'menu', kaibot.rule_menu(),
    'lists', coalesce((select jsonb_agg(jsonb_build_object('id', l.id, 'name', l.name, 'size', cardinality(l.symbols))
                                        order by lower(l.name))
                         from kaibot.ticker_list l where l.owner = me), '[]'::jsonb),
    'max_rules', 50);
end $$;

create or replace function public.kb_rule_save(p_rule jsonb, p_id bigint default null) returns jsonb
language plpgsql volatile security definer set search_path = '' as $$
declare
  me uuid := (select auth.uid());
  old kaibot.user_rule; r kaibot.user_rule;
  k text; v jsonb; nm text; u jsonb; h jsonb; c jsonb; sigs text[]; lst kaibot.ticker_list;
  allowed_sigs text[] := (select array_agg(s->>'key') from jsonb_array_elements(kaibot.rule_signals()) s);
begin
  if not kaibot.is_owner() then raise exception 'not authorised' using errcode = '42501'; end if;
  if p_rule is null or jsonb_typeof(p_rule) <> 'object' then
    raise exception 'rule: send an object with name, universe, signals, holds, cadence, filter and why'
      using errcode = '22023'; end if;
  if length(p_rule::text) > 4096 then raise exception 'rule: too large' using errcode = '22023'; end if;
  -- kaibo sets size, stops, exits and prices: a rule has no field for them, anywhere
  select min(x) into k from kaibot.rule_json_keys(p_rule) x
   where x ~* '(size|stop|exit|price|qty|quantity|shares|weight|amount|dollar|notional|leverage|limit_px|take_profit|trail|target)';
  if k is not null then
    raise exception '%: kaibo sets size, stops, exits and prices; a rule has no field for them', k
      using errcode = '22023'; end if;
  for k in select jsonb_object_keys(p_rule) loop
    if k not in ('name', 'universe', 'signals', 'holds', 'cadence', 'filter', 'why') then
      raise exception '%: not a field of a rule (the fields are name, universe, signals, holds, cadence, filter, why)', k
        using errcode = '22023'; end if;
  end loop;

  if p_id is not null then
    select * into old from kaibot.user_rule where id = p_id and owner = me;
    if old.id is null then raise exception 'no such rule' using errcode = 'P0002'; end if;
  end if;
  if (old.id is null or old.state <> 'draft') and (select count(*) from kaibot.user_rule where owner = me) >= 50 then
    raise exception 'rule: you can keep at most 50 rules' using errcode = '22023'; end if;

  nm := btrim(coalesce(p_rule->>'name', ''));
  if jsonb_typeof(p_rule->'name') is distinct from 'string' or length(nm) not between 1 and 40 then
    raise exception 'name: give the rule a name of 1 to 40 characters' using errcode = '22023'; end if;

  -- 1. universe
  u := p_rule->'universe';
  if jsonb_typeof(u) is distinct from 'object' then
    raise exception 'universe: {"kind": "sp500"} or {"kind": "list", "list_id": <id>}' using errcode = '22023'; end if;
  for k in select jsonb_object_keys(u) loop
    if k not in ('kind', 'list_id') then raise exception 'universe: unknown key %', k using errcode = '22023'; end if;
  end loop;
  if u->>'kind' = 'sp500' then
    if u ? 'list_id' then raise exception 'universe: the S&P 500 takes no list' using errcode = '22023'; end if;
  elsif u->>'kind' = 'list' then
    if jsonb_typeof(u->'list_id') is distinct from 'number' or (u->>'list_id') !~ '^[0-9]{1,18}$' then
      raise exception 'universe: list_id must be the id of one of your lists' using errcode = '22023'; end if;
    select * into lst from kaibot.ticker_list l where l.id = (u->>'list_id')::bigint and l.owner = me;
    if lst.id is null then
      raise exception 'universe: that list does not exist in My lists' using errcode = '22023'; end if;
  else
    raise exception 'universe: kind must be "sp500" or "list"' using errcode = '22023';
  end if;

  -- 2. signals
  if jsonb_typeof(p_rule->'signals') is distinct from 'array'
     or jsonb_array_length(p_rule->'signals') not between 1 and 2
     or exists (select 1 from jsonb_array_elements(p_rule->'signals') e where jsonb_typeof(e) <> 'string') then
    raise exception 'signals: choose one or two from the menu' using errcode = '22023'; end if;
  select array_agg(e order by i) into sigs from jsonb_array_elements_text(p_rule->'signals') with ordinality x(e, i);
  if not sigs <@ allowed_sigs then
    raise exception 'signals: % is not on the menu (%)',
      (select min(s) from unnest(sigs) s where not s = any(allowed_sigs)), array_to_string(allowed_sigs, ', ')
      using errcode = '22023'; end if;
  if cardinality(sigs) = 2 and sigs[1] = sigs[2] then
    raise exception 'signals: choose two different signals, or one' using errcode = '22023'; end if;

  -- 3. holds
  h := p_rule->'holds';
  if jsonb_typeof(h) is distinct from 'object'
     or exists (select 1 from jsonb_object_keys(h) x where x not in ('top', 'keep_until_rank'))
     or jsonb_typeof(h->'top') is distinct from 'number' or jsonb_typeof(h->'keep_until_rank') is distinct from 'number'
     or (h->>'top') !~ '^[0-9]{1,3}$' or (h->>'keep_until_rank') !~ '^[0-9]{1,3}$' then
    raise exception 'holds: {"top": N, "keep_until_rank": M}, whole numbers' using errcode = '22023'; end if;
  if (h->>'top')::int not between 5 and 30 then
    raise exception 'holds: top must be between 5 and 30' using errcode = '22023'; end if;
  if (h->>'keep_until_rank')::int < (h->>'top')::int or (h->>'keep_until_rank')::int > 100 then
    raise exception 'holds: keep_until_rank must be at least top and at most 100' using errcode = '22023'; end if;

  -- 4. cadence
  c := p_rule->'cadence';
  if jsonb_typeof(c) is distinct from 'object'
     or exists (select 1 from jsonb_object_keys(c) x where x not in ('every', 'day')) then
    raise exception 'cadence: {"every": "week", "day": "mon".."fri"} or {"every": "month"}' using errcode = '22023';
  end if;
  if c->>'every' = 'week' then
    if coalesce(c->>'day', '') not in ('mon', 'tue', 'wed', 'thu', 'fri') then
      raise exception 'cadence: a weekly rule needs a day, mon to fri' using errcode = '22023'; end if;
  elsif c->>'every' = 'month' then
    if c ? 'day' then raise exception 'cadence: a monthly rule decides on the first trading day; no day'
      using errcode = '22023'; end if;
  else
    raise exception 'cadence: every must be "week" or "month"' using errcode = '22023';
  end if;

  -- 5. filter
  if jsonb_typeof(p_rule->'filter') is distinct from 'string' or p_rule->>'filter' not in ('none', 'index_trend') then
    raise exception 'filter: "none" or "index_trend"' using errcode = '22023'; end if;

  -- the hypothesis line (needed to freeze, optional in a draft)
  if p_rule ? 'why' and jsonb_typeof(p_rule->'why') not in ('string', 'null') then
    raise exception 'why: one line of text' using errcode = '22023'; end if;
  if length(btrim(coalesce(p_rule->>'why', ''))) > 280 then
    raise exception 'why: at most 280 characters' using errcode = '22023'; end if;

  r.owner := me; r.name := nm;
  r.parent_id := case when old.id is not null and old.state <> 'draft' then old.id else old.parent_id end;
  r.universe_kind := u->>'kind';
  r.universe_list_id := lst.id; r.universe_list_name := lst.name; r.universe_symbols := null;
  r.signals := sigs;
  r.hold_top := (h->>'top')::int; r.keep_rank := (h->>'keep_until_rank')::int;
  r.cadence := case when c->>'every' = 'week' then 'weekly' else 'monthly' end;
  r.cadence_day := case when c->>'every' = 'week' then c->>'day' end;
  r.market_filter := p_rule->>'filter';
  r.why := nullif(btrim(coalesce(p_rule->>'why', '')), '');
  r.state := 'draft';
  r.readback := kaibot.rule_readback(r);

  if old.id is not null and old.state = 'draft' then
    update kaibot.user_rule set name = r.name, universe_kind = r.universe_kind, universe_list_id = r.universe_list_id,
      universe_list_name = r.universe_list_name, signals = r.signals, hold_top = r.hold_top, keep_rank = r.keep_rank,
      cadence = r.cadence, cadence_day = r.cadence_day, market_filter = r.market_filter, why = r.why,
      readback = r.readback, updated_at = now()
    where id = old.id returning * into r;
  else  -- new, or a new draft from a frozen / tested / retired rule (a frozen rule is never edited)
    insert into kaibot.user_rule (owner, name, parent_id, universe_kind, universe_list_id, universe_list_name, signals,
      hold_top, keep_rank, cadence, cadence_day, market_filter, why, readback)
    values (r.owner, r.name, r.parent_id, r.universe_kind, r.universe_list_id, r.universe_list_name, r.signals,
      r.hold_top, r.keep_rank, r.cadence, r.cadence_day, r.market_filter, r.why, r.readback)
    returning * into r;
  end if;
  return kaibot.rule_view(r) || jsonb_build_object('plan_text', kaibot.rule_plan(r),
    'new_rule', old.id is null or old.state <> 'draft');
end $$;

create or replace function public.kb_rule_freeze(p_id bigint, p_plan_sha256 text) returns jsonb
language plpgsql volatile security definer set search_path = '' as $$
declare
  me uuid := (select auth.uid());
  r kaibot.user_rule; b jsonb; plan text; idea int; ts timestamptz := now(); txt text; syms text[]; t_id bigint;
begin
  if not kaibot.is_owner() then raise exception 'not authorised' using errcode = '42501'; end if;
  -- one freeze at a time per user, so two at once cannot both take the last test
  perform pg_advisory_xact_lock(hashtextextended('kaibot.rule_budget:' || me::text, 0));
  select * into r from kaibot.user_rule where id = p_id and owner = me for update;
  if r.id is null then raise exception 'no such rule' using errcode = 'P0002'; end if;
  if r.state <> 'draft' then
    raise exception 'this rule is % and cannot be frozen again; save it as a new rule', r.state using errcode = '55000';
  end if;
  plan := kaibot.rule_plan(r);
  if p_plan_sha256 is distinct from kaibot.rule_sha256(plan) then
    raise exception 'the rule or its list changed since you read the plan; read it again' using errcode = 'KB409';
  end if;
  b := kaibot.rule_blockers(r);
  if b @> '[{"code": "budget_used_up"}]' then
    raise exception 'no test left this month' using errcode = 'KB429',
      hint = 'next test available on ' || (kaibot.rule_budget(me)->>'resets_on');
  end if;
  if b <> '[]'::jsonb then
    raise exception 'rule: cannot be frozen yet: %',
      (select string_agg(e->>'code', ', ') from jsonb_array_elements(b) e) using errcode = '22023',
      detail = b::text;
  end if;
  if r.universe_kind = 'list' then
    select l.symbols into syms from kaibot.ticker_list l where l.id = r.universe_list_id and l.owner = me;
  end if;
  idea := 1 + (select count(*) from kaibot.rule_test_request t where t.owner = me and t.kind = 'test');
  txt := '# Pre-registration: user rule ' || r.id || ' "' || r.name || '"' || E'\n\n'
      || '- **Rule:** `user_rule_' || r.id || '`' || coalesce(' (a new rule from rule ' || r.parent_id || ')', '')
      || E'\n'
      || '- **Status:** pre-registered (frozen)' || E'\n'
      || '- **Frozen at:** ' || to_char(ts at time zone 'UTC', 'YYYY-MM-DD"T"HH24:MI:SS"Z"') || E'\n'
      || '- **Idea of this user:** ' || idea || E'\n'
      || '- **Grammar:** decision 25 (five fields); drafted in the builder' || E'\n\n'
      || plan;
  update kaibot.user_rule set universe_symbols = syms, readback = kaibot.rule_readback(r), state = 'frozen',
    frozen_at = ts, prereg_text = txt, prereg_sha256 = kaibot.rule_sha256(txt), updated_at = ts
  where id = r.id returning * into r;
  insert into kaibot.rule_test_request (rule_id, owner, kind, requested_at, month, idea_no, prereg_sha256)
  values (r.id, me, 'test', ts, kaibot.rule_month(ts), idea, r.prereg_sha256) returning id into t_id;
  return jsonb_build_object('rule', kaibot.rule_view(r), 'request_id', t_id, 'state', 'queued', 'idea_no', idea,
    'prereg_sha256', r.prereg_sha256, 'budget', kaibot.rule_budget(me));
end $$;

create or replace function public.kb_rule_budget() returns jsonb
language plpgsql stable security definer set search_path = '' as $$
begin
  if not kaibot.is_owner() then raise exception 'not authorised' using errcode = '42501'; end if;
  return kaibot.rule_budget((select auth.uid()));
end $$;

create or replace function public.kb_rule_result(p_id bigint) returns jsonb
language plpgsql stable security definer set search_path = '' as $$
declare
  me uuid := (select auth.uid()); r kaibot.user_rule; t kaibot.rule_test_request;
begin
  if not kaibot.is_owner() then raise exception 'not authorised' using errcode = '42501'; end if;
  select * into r from kaibot.user_rule where id = p_id and owner = me;
  if r.id is null then raise exception 'no such rule' using errcode = 'P0002'; end if;
  select * into t from kaibot.rule_test_request where rule_id = r.id and kind = 'test';
  return jsonb_build_object(
    'rule', kaibot.rule_view(r),
    'plan_text', case when r.frozen_at is null then kaibot.rule_plan(r) end,
    'prereg_text', r.prereg_text,
    'request', case when t.id is null then null else jsonb_build_object('id', t.id, 'state', t.state,
      'requested_at', t.requested_at, 'started_at', t.started_at, 'finished_at', t.finished_at,
      'idea_no', t.idea_no, 'month', to_char(t.month, 'YYYY-MM'), 'trial_id', t.trial_id) end,
    'result', t.result,
    'result_note', case
      when t.id is null then 'not tested: freeze the rule to spend one test'
      when t.result is null then 'not run yet: the test runner is not built; the request waits in the queue'
      else null end);
end $$;

create or replace function public.kb_rule_retire(p_id bigint) returns jsonb
language plpgsql volatile security definer set search_path = '' as $$
declare me uuid := (select auth.uid()); r kaibot.user_rule;
begin
  if not kaibot.is_owner() then raise exception 'not authorised' using errcode = '42501'; end if;
  select * into r from kaibot.user_rule where id = p_id and owner = me for update;
  if r.id is null then raise exception 'no such rule' using errcode = 'P0002'; end if;
  if r.state = 'retired' then return kaibot.rule_view(r); end if;
  if r.state not in ('draft', 'tested') then
    raise exception 'a rule waiting for or in its test cannot be retired; wait for the result' using errcode = '55000';
  end if;
  update kaibot.user_rule set state = 'retired', retired_at = now(), updated_at = now()
  where id = r.id returning * into r;
  return kaibot.rule_view(r);
end $$;

revoke all on function public.kb_rules(), public.kb_rule_save(jsonb, bigint), public.kb_rule_freeze(bigint, text),
  public.kb_rule_budget(), public.kb_rule_result(bigint), public.kb_rule_retire(bigint) from public, anon;
grant execute on function public.kb_rules(), public.kb_rule_save(jsonb, bigint), public.kb_rule_freeze(bigint, text),
  public.kb_rule_budget(), public.kb_rule_result(bigint), public.kb_rule_retire(bigint) to authenticated;
