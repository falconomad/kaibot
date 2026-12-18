-- 0086: "What this rule would pick today" in the rule builder (#1619, audit 7 B7-2; the owner's decision of
-- 17 Dec 2026 on #1619: stocks only, from the last close, no returns or past performance of any kind, no test spent,
-- no trial). After 0014 (kaibot.ticker_list, kaibot.ticker_check), 0038 / 0061 (kaibot.is_helper, kaibot.is_owner)
-- and 0073 (kaibot.rule_signals, kaibot.rule_json_keys, kaibot.user_rule). Independent of 0074-0085.
-- Status (applied or pending): docs/ops/migrations_pending.md.
--
-- Where today's ranking comes from. The six signals of the grammar are computed on the owner's Mac from the daily
-- bar store; no per-symbol signal value reached Supabase before this file (kaibot.daily_close of 0076 holds about 60
-- held symbols and 200 sessions, too few for a 12-month signal or the S&P 500). So the Mac publishes one small
-- snapshot a session, after the evening's data fetch: `python -m kaibot.evaluation.rule_preview`, signed in as the
-- helper (never the service key), reads the session through the live engine's own point-in-time loader
-- (engine/live_daily.StoreLoader: rows <= the close of that session, only once the store's fetch-complete marker
-- has it), computes each signal with the compiled rule's own code (strategies/user_rule.UserRule) and sends, per
-- stock, only its PLACE in each signal's order (1 = best). No signal value, no return, no price is stored: a place
-- is enough to rebuild any universe's ranking (each signal is a cross-sectional rank, so the order inside a subset
-- is the order of the whole), and it carries no figure.
--
-- What changes:
-- 1) kaibot.rule_signal_snapshot_run (one row per published session: as_of, published_at, market_on = SPY closed
--    above its 200-day average that session, the count of stocks, the code version) and kaibot.rule_signal_snapshot
--    (as_of, symbol, name, pos = the column order that breaks ties as momentum.ranking does, in_index = in the live
--    S&P 500 view and past kaibo's price and trading-volume floors that session, list_ok = past the floors (the
--    filter of a hand-picked list), and o_<signal> = the place in each signal's order, null where it cannot be
--    computed). RLS on, no privilege for anon or authenticated: only the functions below read them.
-- 2) kaibot.rule_preview_use (owner, New York day, n): the preview's own allowance, 60 a day per owner.
-- 3) public.kb_helper_rule_preview_symbols(): the helper only. The distinct symbols of every user's lists (symbols
--    only, no owner, no list name), so the snapshot also ranks the stocks of hand-picked lists.
-- 4) public.kb_helper_rule_preview_publish(p_as_of, p_meta, p_rows): the helper only. One session's snapshot, once
--    (a second publish of the same session answers `already` and changes nothing). Every key of every row is on a
--    whitelist: a row with any other key (a value, a score, a return, a price) is refused whole.
-- 5) public.kb_rule_preview(p_rule jsonb): owner only (42501). p_rule is the builder's draft in kb_rule_save's shape
--    and is checked field by field exactly as kb_rule_save checks it (kaibot.rule_preview_fields; the same messages
--    and codes, 22023), except the two checks about storing a rule: the name may be left out while the rule is being
--    built, and the 50-rule cap does not apply because nothing is stored. Answers
--      {as_of, picks: [{symbol, name, rank}], universe_size, note, market_filter: {chosen, today}}
--    from the newest published session: the top `holds.top` stocks the rule would rank highest at that close, best
--    first. `universe_size` is how many stocks it could rank. No return, price path, signal or score value, and no
--    past-performance figure of any kind. It writes nothing but its own counter: no rule, no trial, no test request,
--    and it spends no test of the 3 a month. 61st call of a New York day: KB429 (hint: when it resets).
--
-- Additive: three new tables, new functions, revoke and grant. No change to an existing table or function; no row
-- written when the file is applied. Any time, also while the engine runs (the engine never reads or writes these).
-- Changes no trading behaviour.
--
-- Check after applying (read-only):
--   select has_function_privilege('anon', 'public.kb_rule_preview(jsonb)', 'execute');                     -- false
--   select has_function_privilege('authenticated', 'public.kb_rule_preview(jsonb)', 'execute');            -- true
--   select has_function_privilege('service_role',
--          'public.kb_helper_rule_preview_publish(date, jsonb, jsonb)', 'execute');                      -- false
--   select has_table_privilege('authenticated', 'kaibot.rule_signal_snapshot', 'select');                 -- false
--   select count(*) from information_schema.columns where table_schema = 'kaibot'
--      and table_name = 'rule_signal_snapshot' and column_name ~ '(price|close|return|score|value|ret)';     -- 0
--   after the first evening's job: select max(as_of), count(*) from kaibot.rule_signal_snapshot;  -- the last close

-- #1519 (audit 6 B6-3): refuses to run over a database that already has a later migration, so re-running this
-- file can never put back older function bodies (docs/ops/migrations_pending.md, "Never").
do $kb_level$
declare lvl integer;
begin
  if to_regprocedure('public.kb_schema_level()') is not null then
    execute 'select public.kb_schema_level()' into lvl;
    if lvl > 86 then
      raise exception '0086 is older than this database (schema level %): an applied migration is never run again (#1519)', lvl;
    end if;
  end if;
end
$kb_level$;

-- ---------- tables ----------
create table if not exists kaibot.rule_signal_snapshot_run (
  as_of          date primary key,
  published_at   timestamptz not null default now(),
  market_on      boolean not null,          -- SPY closed above its 200-day average (the market filter would buy)
  stocks         int not null check (stocks between 0 and 5000),
  code_sha       text check (code_sha is null or code_sha ~ '^[0-9a-f]{7,40}$')
);

create table if not exists kaibot.rule_signal_snapshot (
  as_of          date not null references kaibot.rule_signal_snapshot_run (as_of),
  symbol         text not null check (symbol ~ '^[A-Z][A-Z0-9.-]{0,11}$'),
  name           text check (name is null or length(name) between 1 and 120),
  pos            int not null check (pos >= 0),
  in_index       boolean not null,
  list_ok        boolean not null,
  -- the place in each signal's order among the snapshot's stocks (1 = best); null: not computable that session
  o_trend_90     int check (o_trend_90 >= 1),
  o_mom_12_1     int check (o_mom_12_1 >= 1),
  o_mom_6_1      int check (o_mom_6_1 >= 1),
  o_near_high    int check (o_near_high >= 1),
  o_above_avg_100 int check (o_above_avg_100 >= 1),
  o_calm         int check (o_calm >= 1),
  primary key (as_of, symbol)
);

create table if not exists kaibot.rule_preview_use (
  owner          uuid not null,
  day            date not null,             -- the New York calendar day
  n              int not null check (n >= 1),
  primary key (owner, day)
);

alter table kaibot.rule_signal_snapshot_run enable row level security;
alter table kaibot.rule_signal_snapshot enable row level security;
alter table kaibot.rule_preview_use enable row level security;
revoke all on kaibot.rule_signal_snapshot_run, kaibot.rule_signal_snapshot, kaibot.rule_preview_use
  from public, anon, authenticated;

-- ---------- helpers ----------
-- The place of one stock in one signal's order (the signal keys of kaibot.rule_signals()).
create or replace function kaibot.rule_preview_ord(s kaibot.rule_signal_snapshot, p_key text) returns int
language sql immutable set search_path = '' as $$
  select case p_key when 'trend_90' then s.o_trend_90 when 'mom_12_1' then s.o_mom_12_1
                    when 'mom_6_1' then s.o_mom_6_1 when 'near_high' then s.o_near_high
                    when 'above_avg_100' then s.o_above_avg_100 when 'calm' then s.o_calm end
$$;
revoke all on function kaibot.rule_preview_ord(kaibot.rule_signal_snapshot, text) from public, anon, authenticated;

-- The draft's fields, checked as 0073's kb_rule_save checks them (the same order, words and codes), into a
-- user_rule value that is never stored. Not checked: the 50-rule cap (nothing is stored); the name only when given.
create or replace function kaibot.rule_preview_fields(p_rule jsonb, p_owner uuid) returns kaibot.user_rule
language plpgsql stable set search_path = '' as $$
declare
  r kaibot.user_rule;
  k text; nm text; u jsonb; h jsonb; c jsonb; sigs text[]; lst kaibot.ticker_list;
  allowed_sigs text[] := (select array_agg(s->>'key') from jsonb_array_elements(kaibot.rule_signals()) s);
begin
  if p_rule is null or jsonb_typeof(p_rule) <> 'object' then
    raise exception 'rule: send an object with name, universe, signals, holds, cadence, filter and why'
      using errcode = '22023'; end if;
  if length(p_rule::text) > 4096 then raise exception 'rule: too large' using errcode = '22023'; end if;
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

  if p_rule ? 'name' then
    nm := btrim(coalesce(p_rule->>'name', ''));
    if jsonb_typeof(p_rule->'name') is distinct from 'string' or length(nm) not between 1 and 40 then
      raise exception 'name: give the rule a name of 1 to 40 characters' using errcode = '22023'; end if;
  end if;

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
    select * into lst from kaibot.ticker_list l where l.id = (u->>'list_id')::bigint and l.owner = p_owner;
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

  if p_rule ? 'why' and jsonb_typeof(p_rule->'why') not in ('string', 'null') then
    raise exception 'why: one line of text' using errcode = '22023'; end if;
  if length(btrim(coalesce(p_rule->>'why', ''))) > 280 then
    raise exception 'why: at most 280 characters' using errcode = '22023'; end if;

  r.owner := p_owner; r.name := coalesce(nm, '');
  r.universe_kind := u->>'kind';
  r.universe_list_id := lst.id; r.universe_list_name := lst.name; r.universe_symbols := lst.symbols;
  r.signals := sigs;
  r.hold_top := (h->>'top')::int; r.keep_rank := (h->>'keep_until_rank')::int;
  r.cadence := case when c->>'every' = 'week' then 'weekly' else 'monthly' end;
  r.cadence_day := case when c->>'every' = 'week' then c->>'day' end;
  r.market_filter := p_rule->>'filter';
  r.state := 'draft';
  return r;
end $$;
revoke all on function kaibot.rule_preview_fields(jsonb, uuid) from public, anon, authenticated;

-- ---------- the helper's two functions ----------
create or replace function public.kb_helper_rule_preview_symbols() returns jsonb
language plpgsql stable security definer set search_path = '' as $$
begin
  if not kaibot.is_helper() then raise exception 'not authorised' using errcode = '42501'; end if;
  return coalesce((select jsonb_agg(s order by s)
                     from (select distinct unnest(l.symbols) as s from kaibot.ticker_list l) x), '[]'::jsonb);
end $$;

create or replace function public.kb_helper_rule_preview_publish(p_as_of date, p_meta jsonb, p_rows jsonb)
returns jsonb
language plpgsql volatile security definer set search_path = '' as $$
declare
  k text;
  v_today date := (now() at time zone 'America/New_York')::date;
  v_n int;
  allowed text[] := array['symbol', 'name', 'pos', 'in_index', 'list_ok', 'o_trend_90', 'o_mom_12_1', 'o_mom_6_1',
                          'o_near_high', 'o_above_avg_100', 'o_calm'];
begin
  if not kaibot.is_helper() then raise exception 'not authorised' using errcode = '42501'; end if;
  if p_as_of is null or p_as_of > v_today or p_as_of < v_today - 30 then
    raise exception 'p_as_of: a session of the last 30 days, not in the future' using errcode = '22023'; end if;
  if p_meta is null or jsonb_typeof(p_meta) <> 'object' or jsonb_typeof(p_meta->'market_on') is distinct from 'boolean'
  then raise exception 'p_meta: {market_on: true|false, code_sha}' using errcode = '22023'; end if;
  for k in select jsonb_object_keys(p_meta) loop
    if k not in ('market_on', 'code_sha') then
      raise exception 'p_meta: unknown key %', k using errcode = '22023'; end if;
  end loop;
  if p_rows is null or jsonb_typeof(p_rows) <> 'array' or jsonb_array_length(p_rows) not between 1 and 5000 then
    raise exception 'p_rows: an array of 1 to 5000 stocks' using errcode = '22023'; end if;
  if length(p_rows::text) > 1048576 then raise exception 'p_rows: at most 1 MB' using errcode = '22023'; end if;
  -- places only: a row with any other key (a value, a score, a return, a price) is refused whole
  select min(x) into k from jsonb_array_elements(p_rows) e,
         lateral jsonb_object_keys(case when jsonb_typeof(e) = 'object' then e else '{"?": 0}'::jsonb end) x
   where not x = any(allowed);
  if k is not null then
    raise exception 'p_rows: % is not a field of the snapshot (places only, never a value)', k
      using errcode = '22023'; end if;
  if exists (select 1 from jsonb_array_elements(p_rows) e
              where jsonb_typeof(e->'symbol') is distinct from 'string'
                 or jsonb_typeof(e->'pos') is distinct from 'number'
                 or jsonb_typeof(e->'in_index') is distinct from 'boolean'
                 or jsonb_typeof(e->'list_ok') is distinct from 'boolean'
                 or (e ? 'name' and jsonb_typeof(e->'name') not in ('string', 'null'))
                 or exists (select 1 from unnest(allowed[6:]) o
                             where e ? o and jsonb_typeof(e->o) not in ('number', 'null')
                                or (jsonb_typeof(e->o) = 'number' and (e->>o) !~ '^[1-9][0-9]{0,4}$'))) then
    raise exception 'p_rows: each stock is {symbol, name, pos, in_index, list_ok, o_<signal>: place or null}'
      using errcode = '22023'; end if;
  if exists (select 1 from kaibot.rule_signal_snapshot_run r where r.as_of = p_as_of) then
    return jsonb_build_object('as_of', p_as_of, 'published', false, 'already', true);
  end if;
  insert into kaibot.rule_signal_snapshot_run (as_of, market_on, stocks, code_sha)
  values (p_as_of, (p_meta->>'market_on')::boolean, jsonb_array_length(p_rows), nullif(p_meta->>'code_sha', ''));
  insert into kaibot.rule_signal_snapshot (as_of, symbol, name, pos, in_index, list_ok, o_trend_90, o_mom_12_1,
                                           o_mom_6_1, o_near_high, o_above_avg_100, o_calm)
  select p_as_of, x.symbol, nullif(btrim(x.name), ''), x.pos, x.in_index, x.list_ok, x.o_trend_90, x.o_mom_12_1,
         x.o_mom_6_1, x.o_near_high, x.o_above_avg_100, x.o_calm
    from jsonb_to_recordset(p_rows) as x(symbol text, name text, pos int, in_index boolean, list_ok boolean,
                                         o_trend_90 int, o_mom_12_1 int, o_mom_6_1 int, o_near_high int,
                                         o_above_avg_100 int, o_calm int);
  get diagnostics v_n = row_count;
  return jsonb_build_object('as_of', p_as_of, 'published', true, 'already', false, 'stocks', v_n);
end $$;

-- ---------- the owner's function ----------
create or replace function public.kb_rule_preview(p_rule jsonb) returns jsonb
language plpgsql volatile security definer set search_path = '' as $$
declare
  me uuid := (select auth.uid());
  v_day date := (now() at time zone 'America/New_York')::date;
  v_used int;
  r kaibot.user_rule;
  run kaibot.rule_signal_snapshot_run;
  s1 text; s2 text;
  v_picks jsonb; v_size int; v_unranked text[]; v_note text; v_filter jsonb;
begin
  if not kaibot.is_owner() then raise exception 'not authorised' using errcode = '42501'; end if;
  -- the preview's own allowance (it spends no test): 60 a New York day; a refused call rolls its count back
  insert into kaibot.rule_preview_use as u (owner, day, n) values (me, v_day, 1)
  on conflict (owner, day) do update set n = u.n + 1
  returning u.n into v_used;
  if v_used > 60 then
    raise exception 'the 60 previews of today are used' using errcode = 'KB429',
      hint = 'more from midnight New York time (' || (v_day + 1)::text || ')';
  end if;
  r := kaibot.rule_preview_fields(p_rule, me);
  s1 := r.signals[1]; s2 := r.signals[2];
  v_filter := jsonb_build_object('chosen', r.market_filter = 'index_trend', 'today', null);

  select * into run from kaibot.rule_signal_snapshot_run x
   where x.as_of <= v_day and x.published_at <= now()
   order by x.as_of desc limit 1;
  if run.as_of is null then
    return jsonb_build_object('as_of', null, 'picks', '[]'::jsonb, 'universe_size', 0, 'market_filter', v_filter,
      'note', 'No ranking yet: the daily snapshot is written each evening after the data fetch.');
  end if;
  if r.market_filter = 'index_trend' then
    v_filter := jsonb_build_object('chosen', true,
                                   'today', case when run.market_on then 'buying' else 'staying_out' end);
  end if;

  -- the universe at that close, each signal's place inside it (worst = 1), as a share of the stocks that have it;
  -- two signals: the mean of the two shares, and a stock needs both (strategies/user_rule.UserRule.signals)
  with u as (
    select s.symbol, s.name, s.pos, kaibot.rule_preview_ord(s, s1) as o1,
           case when s2 is null then null else kaibot.rule_preview_ord(s, s2) end as o2
      from kaibot.rule_signal_snapshot s
     where s.as_of = run.as_of
       and case when r.universe_kind = 'sp500' then s.in_index
                else s.list_ok and s.symbol = any(r.universe_symbols) end),
  p as (
    select u.symbol, u.name, u.pos,
           case when u.o1 is not null then (row_number() over (partition by u.o1 is null order by u.o1 desc))::numeric
                                           / count(u.o1) over () end as p1,
           case when u.o2 is not null then (row_number() over (partition by u.o2 is null order by u.o2 desc))::numeric
                                           / count(u.o2) over () end as p2
      from u),
  ranked as (
    select p.symbol, p.name,
           row_number() over (order by case when s2 is null then p.p1 else (p.p1 + p.p2) / 2 end desc, p.pos,
                                       p.symbol) as rk
      from p
     where p.p1 is not null and (s2 is null or p.p2 is not null))
  select coalesce(jsonb_agg(jsonb_build_object('symbol', x.symbol,
                    'name', coalesce(x.name, (select c.name from kaibot.ticker_check c
                                               where c.symbol = x.symbol and c.name is not null
                                               order by c.checked_on desc limit 1)),
                    'rank', x.rk) order by x.rk) filter (where x.rk <= r.hold_top), '[]'::jsonb),
         count(*)::int
    into v_picks, v_size
    from ranked x;

  v_note := 'From the close of ' || to_char(run.as_of, 'FMDay DD Mon YYYY') || ': the '
    || least(r.hold_top, v_size) || ' stocks this rule ranks highest, best first, of the ' || v_size
    || ' it could rank. A ranking, not a result: no returns and no test spent.';
  if run.as_of < v_day - 4 then
    v_note := v_note || ' The newest close is not in yet.';
  end if;
  if r.universe_kind = 'list' then
    select array_agg(x order by x) into v_unranked
      from unnest(r.universe_symbols) x
     where not exists (select 1 from kaibot.rule_signal_snapshot s
                        where s.as_of = run.as_of and s.symbol = x and s.list_ok
                          and kaibot.rule_preview_ord(s, s1) is not null
                          and (s2 is null or kaibot.rule_preview_ord(s, s2) is not null));
    if v_unranked is not null then
      v_note := v_note || ' Not ranked: ' || array_to_string(v_unranked, ', ')
        || ' (no daily history yet, too little of it for the signal, or below kaibo''s price and trading-volume '
        || 'floors).';
    end if;
  end if;
  if r.market_filter = 'index_trend' and not run.market_on then
    v_note := v_note || ' The market filter is staying out at this close: the rule would buy nothing new.';
  end if;
  return jsonb_build_object('as_of', run.as_of, 'picks', v_picks, 'universe_size', v_size, 'note', v_note,
                            'market_filter', v_filter);
end $$;

revoke all on function public.kb_helper_rule_preview_symbols() from public, anon, service_role;
revoke all on function public.kb_helper_rule_preview_publish(date, jsonb, jsonb) from public, anon, service_role;
grant execute on function public.kb_helper_rule_preview_symbols() to authenticated;
grant execute on function public.kb_helper_rule_preview_publish(date, jsonb, jsonb) to authenticated;
revoke all on function public.kb_rule_preview(jsonb) from public, anon;
grant execute on function public.kb_rule_preview(jsonb) to authenticated;
