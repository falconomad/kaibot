-- 0076: the held stocks' daily closes (split-adjusted) and 100-day average in the database, for the stock sheet's
-- price chart (#1375, data hand-off of #1354; charts design #1331 section 4). DISPLAY ONLY.
--
-- Status (applied or pending): docs/ops/migrations_pending.md.
-- After 0018 and 0072 (it replaces 0072's kb_price_history with the same answer shape). Any time, also while the
-- engine runs: the engine never reads or writes the table.
--
-- What changes:
-- 1) table kaibot.daily_close (symbol, session, close, raw_close, sma100, adjusted_as_of, available_ts; primary key
--    symbol + session). RLS on, no policy; service_role select, insert and update; no privilege for anon or
--    authenticated (the owner reads it only through kb_price_history). Written each night by the data job
--    scripts/fetch_daily_close.py (run by scripts/fetch_daily.sh) from the Mac's daily bar store, up to the store's
--    fetch-complete marker: `close` is the close adjusted for splits and stock dividends as of `adjusted_as_of`
--    (as the rule sees it), `raw_close` the close as it traded, `sma100` the 100-session mean of `close` (null with
--    fewer than 100). The last 200 sessions of each symbol are rewritten every night on the newest basis.
--    `available_ts` is when the row was written (default now(), refreshed by a trigger on update).
-- 2) kaibot.daily_close_targets() (service_role only): the symbols any run holds or held, plus SPY.
-- 3) `create or replace` of public.kb_price_history(text, int), owner only, the same answer shape as 0072:
--    when kaibot.daily_close has rows of the symbol, `points` are its closes on the symbol's newest split basis in
--    the last `p_sessions` sessions (SPY's rows on its newest basis are the session calendar), with `sma100`;
--    `source` 'daily_close', `adjusted` true, `complete` true when every session of the window has a point. Without
--    rows (before the first night's job) the answer is 0072's from the ledger's marks, unchanged.
-- Additive: one new table with its update trigger, two new functions, one replaced function. No drop, delete or
-- truncate. Changes no trading behaviour.
--
-- Check after applying (read-only):
--   select relrowsecurity from pg_class where oid = 'kaibot.daily_close'::regclass;                      -- true
--   select has_table_privilege('authenticated', 'kaibot.daily_close', 'select');                         -- false
--   select has_table_privilege('service_role', 'kaibot.daily_close', 'insert');                          -- true
--   select has_function_privilege('authenticated', 'kaibot.daily_close_targets()', 'execute');           -- false
--   select has_function_privilege('anon', 'public.kb_price_history(text, int)', 'execute');              -- false
--   after the next night's job: select count(distinct symbol), max(session) from kaibot.daily_close;    -- about 60, the last session
--   as the owner: select public.kb_price_history('XOM')->>'source';                                      -- daily_close

-- #1519 (audit 6 B6-3): refuses to run over a database that already has a later migration, so re-running this
-- file can never put back older function bodies (docs/ops/migrations_pending.md, "Never").
do $kb_level$
declare lvl integer;
begin
  if to_regprocedure('public.kb_schema_level()') is not null then
    execute 'select public.kb_schema_level()' into lvl;
    if lvl > 76 then
      raise exception '0076 is older than this database (schema level %): an applied migration is never run again (#1519)', lvl;
    end if;
  end if;
end
$kb_level$;

create table if not exists kaibot.daily_close (
  symbol          text not null check (symbol = upper(btrim(symbol)) and length(symbol) between 1 and 12),
  session         date not null,
  close           numeric(14,4) not null check (close > 0),
  raw_close       numeric(14,4) not null check (raw_close > 0),
  sma100          numeric(14,4) check (sma100 is null or sma100 > 0),
  adjusted_as_of  date not null check (adjusted_as_of >= session),
  available_ts    timestamptz not null default now(),
  primary key (symbol, session)
);
alter table kaibot.daily_close enable row level security;
revoke all on kaibot.daily_close from public, anon, authenticated;
grant select, insert, update on kaibot.daily_close to service_role;

create or replace function kaibot.daily_close_touch() returns trigger
language plpgsql set search_path = '' as $$
begin
  new.available_ts := now();
  return new;
end $$;
revoke all on function kaibot.daily_close_touch() from public, anon, authenticated;
create or replace trigger daily_close_touch before update on kaibot.daily_close
  for each row execute function kaibot.daily_close_touch();

create or replace function kaibot.daily_close_targets() returns text[]
language sql stable security definer set search_path = '' as $$
  select array(select s from (select distinct p.symbol as s from kaibot.ledger_position p where p.qty > 0
                              union select 'SPY') x order by s);
$$;
revoke all on function kaibot.daily_close_targets() from public, anon, authenticated;
grant execute on function kaibot.daily_close_targets() to service_role;

create or replace function public.kb_price_history(p_symbol text, p_sessions int default 90) returns jsonb
language plpgsql stable security definer set search_path = '' as $$
declare
  v_sym text := upper(btrim(coalesce(p_symbol, '')));
  v_n int := least(greatest(coalesce(p_sessions, 90), 1), 400);
  v_from date; v_to date; v_points jsonb; v_count int; v_days int; v_basis date; v_mkt date;
begin
  if not kaibot.is_owner() then raise exception 'not authorised' using errcode = '42501'; end if;
  if v_sym = '' or length(v_sym) > 12 then return null; end if;
  if not exists (select 1 from kaibot.ledger_position p where p.symbol = v_sym and p.qty > 0) then
    return jsonb_build_object('symbol', v_sym, 'held', false, 'sessions', v_n, 'from', null, 'to', null,
      'points', '[]'::jsonb, 'complete', false, 'adjusted', false, 'source', 'ledger_marks',
      'missing', 'Only stocks a run holds or held have prices here.');
  end if;

  -- 0076 (#1375): the data job's closes, on the symbol's newest split basis
  select max(c.adjusted_as_of) into v_basis from kaibot.daily_close c where c.symbol = v_sym;
  select max(c.adjusted_as_of) into v_mkt from kaibot.daily_close c where c.symbol = 'SPY';
  if v_basis is not null and v_mkt is not null then
    select min(s.session), max(s.session), count(*) into v_from, v_to, v_days
      from (select c.session from kaibot.daily_close c where c.symbol = 'SPY' and c.adjusted_as_of = v_mkt
             order by c.session desc limit v_n) s;
    select coalesce(jsonb_agg(jsonb_build_object('session', c.session, 'close', c.close, 'sma100', c.sma100)
                              order by c.session), '[]'::jsonb), count(*)
      into v_points, v_count
      from kaibot.daily_close c
     where c.symbol = v_sym and c.adjusted_as_of = v_basis and c.session between v_from and v_to;
    return jsonb_build_object('symbol', v_sym, 'held', true, 'sessions', v_n, 'from', v_from, 'to', v_to,
      'points', v_points, 'complete', v_count = v_n, 'adjusted', true, 'source', 'daily_close',
      'missing', case when v_count = v_n then null
                      else 'The chart has ' || v_count || ' of the last ' || v_n || ' sessions: the database keeps '
                           || 'about 200 sessions per stock, and none before its first day of trading.' end);
  end if;

  -- before the data job's first night: 0072's answer from the ledger's marks
  select min(s.session), max(s.session) into v_from, v_to
    from (select distinct d.session from kaibot.ledger_day d order by d.session desc limit v_n) s;
  select coalesce(jsonb_agg(jsonb_build_object('session', x.session, 'close', x.mark, 'sma100', null)
                            order by x.session), '[]'::jsonb), count(*)
    into v_points, v_count
    from (select distinct on (p.session) p.session, p.mark
            from kaibot.ledger_position p
            join kaibot.ledger_day d on d.run_id = p.run_id and d.session = p.session
           where p.symbol = v_sym and p.priced and p.mark > 0 and p.session between v_from and v_to
           order by p.session, p.run_id desc) x;
  return jsonb_build_object('symbol', v_sym, 'held', true, 'sessions', v_n, 'from', v_from, 'to', v_to,
    'points', v_points, 'complete', false, 'adjusted', false, 'source', 'ledger_marks',
    'missing', 'Closes before the buy and the 100-day average are not in the database yet (#1375): '
      || 'the chart has the closes of the sessions a run held the stock (' || v_count || ' of the last '
      || (select count(*) from (select distinct d.session from kaibot.ledger_day d order by d.session desc limit v_n) s)
      || ' sessions), at the price of each day.');
end $$;

revoke all on function public.kb_price_history(text, int) from public, anon;
grant execute on function public.kb_price_history(text, int) to authenticated;
