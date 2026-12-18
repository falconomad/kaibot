-- 0075: the upcoming-earnings calendar keeps a source per row, so Finnhub can fill what Alpha Vantage lacks (#1224,
-- audit 4 W4-10). DISPLAY ONLY.
--
-- Status (applied or pending): docs/ops/migrations_pending.md.
-- Production migrations are the stakeholder's (or Product on his word). After 0054, 0058 and 0063. Any time, also
-- while the engine runs: the engine never reads the calendar (tests/test_earnings_calendar_sql.py).
--
-- Why. Alpha Vantage's free EARNINGS_CALENDAR lists only part of the S&P 500 (12 Dec 2026: 221 rows; 14 of the 24
-- holdings, MA and TMO among them, had none), so the Home card could not warn for them. scripts/fetch_av_earnings.py
-- now asks Finnhub's free calendar for the symbols Alpha Vantage lacks and writes them with source 'finnhub', in a
-- second call with the same p_fetched_at (so 0063's newest-fetch filter shows both). Until this migration the
-- column allowed only 'alphavantage' and the refresh ignored a row's source: the script writes no Finnhub row until
-- the refresh answers `accepts_source` (added here), so no Finnhub row is ever labelled Alpha Vantage.
--
-- What changes:
-- 1) the check on kaibot.earnings_calendar.source allows 'alphavantage' or 'finnhub' (replaced: the old check named
--    earnings_calendar_source_check by Postgres' default is dropped and added again, wider; no row changes);
-- 2) `create or replace` of kaibot.earnings_calendar_refresh(jsonb, timestamptz): 0054's body; each row's `source`
--    (default 'alphavantage', as before) is stored and updated; the answer adds "accepts_source": true;
-- 3) `create or replace` of public.kb_upcoming_earnings(int): 0063's body; each item adds its `source`, the answer
--    adds `sources` (the distinct sources of the items). The top-level `source` stays 'alphavantage' for the card.
-- No delete of rows beyond 0054's past-date prune, no truncate; grants as before.
--
-- Check after applying (read-only):
--   select pg_get_constraintdef(oid) from pg_constraint where conname = 'earnings_calendar_source_check';  -- names 'finnhub'
--   select prosrc like '%accepts_source%' from pg_proc where proname = 'earnings_calendar_refresh';      -- true
--   select has_function_privilege('anon', 'public.kb_upcoming_earnings(int)', 'execute');                -- false
--   as the owner: select public.kb_upcoming_earnings(30) ? 'sources';                                     -- true
--   after the next calendar job: select source, count(*) from kaibot.earnings_calendar group by 1;      -- finnhub rows too

-- #1519 (audit 6 B6-3): refuses to run over a database that already has a later migration, so re-running this
-- file can never put back older function bodies (docs/ops/migrations_pending.md, "Never").
do $kb_level$
declare lvl integer;
begin
  if to_regprocedure('public.kb_schema_level()') is not null then
    execute 'select public.kb_schema_level()' into lvl;
    if lvl > 75 then
      raise exception '0075 is older than this database (schema level %): an applied migration is never run again (#1519)', lvl;
    end if;
  end if;
end
$kb_level$;

alter table kaibot.earnings_calendar drop constraint if exists earnings_calendar_source_check;
alter table kaibot.earnings_calendar add constraint earnings_calendar_source_check
  check (source in ('alphavantage', 'finnhub'));

create or replace function kaibot.earnings_calendar_refresh(p_rows jsonb, p_fetched_at timestamptz default now())
returns jsonb
language plpgsql volatile security definer set search_path = '' as $$
declare
  today date := (now() at time zone 'America/New_York')::date;
  v_up int := 0;
  v_pruned int := 0;
begin
  if jsonb_typeof(coalesce(p_rows, '[]'::jsonb)) <> 'array' then
    raise exception 'p_rows must be a JSON array' using errcode = '22023';
  end if;
  insert into kaibot.earnings_calendar as c
         (symbol, fiscal_date_ending, report_date, report_time, estimate, currency, source, fetched_at)
  select upper(btrim(r->>'symbol')), (r->>'fiscal_date_ending')::date, (r->>'report_date')::date,
         nullif(r->>'report_time', ''), nullif(r->>'estimate', '')::numeric, nullif(r->>'currency', ''),
         coalesce(nullif(r->>'source', ''), 'alphavantage'), coalesce(p_fetched_at, now())
    from jsonb_array_elements(coalesce(p_rows, '[]'::jsonb)) r
  on conflict (symbol, fiscal_date_ending) do update
     set report_date = excluded.report_date, report_time = excluded.report_time, estimate = excluded.estimate,
         currency = excluded.currency, source = excluded.source, fetched_at = excluded.fetched_at;
  get diagnostics v_up = row_count;
  delete from kaibot.earnings_calendar c where c.report_date < today;
  get diagnostics v_pruned = row_count;
  return jsonb_build_object('upserted', v_up, 'pruned', v_pruned, 'accepts_source', true,
                            'rows', (select count(*) from kaibot.earnings_calendar));
end $$;
revoke all on function kaibot.earnings_calendar_refresh(jsonb, timestamptz) from public, anon, authenticated;
grant execute on function kaibot.earnings_calendar_refresh(jsonb, timestamptz) to service_role;

create or replace function public.kb_upcoming_earnings(p_days int default 30) returns jsonb
language plpgsql stable security definer set search_path = '' as $$
declare
  today date := (now() at time zone 'America/New_York')::date;
  v_days int := greatest(1, least(coalesce(p_days, 30), 90));
  v_run bigint;
  v_session date;
  v_latest timestamptz;
  v_items jsonb;
begin
  if not kaibot.is_owner() then raise exception 'not authorised' using errcode = '42501'; end if;
  select r.id into v_run from kaibot.run r
   where r.kind = 'paper' and r.status in ('running', 'paused') order by r.id desc limit 1;
  if v_run is not null then
    select max(p.session) into v_session from kaibot.ledger_position p where p.run_id = v_run;
  end if;
  select max(c.fetched_at) into v_latest from kaibot.earnings_calendar c;
  v_items := coalesce((
      select jsonb_agg(jsonb_build_object('symbol', c.symbol, 'report_date', c.report_date,
                                          'days_until', c.report_date - today, 'report_time', c.report_time,
                                          'fiscal_date_ending', c.fiscal_date_ending, 'estimate', c.estimate,
                                          'currency', c.currency, 'source', c.source)
                       order by c.report_date, c.symbol)
        from kaibot.earnings_calendar c
       where c.report_date >= today and c.report_date <= today + v_days
         and c.fetched_at = v_latest  -- 0063 (#877, D-17): only the newest fetch's rows, never a stale one
         and c.symbol in (select p.symbol from kaibot.ledger_position p
                           where p.run_id = v_run and p.session = v_session and p.qty <> 0)), '[]'::jsonb);
  return jsonb_build_object(
    'as_of', now(), 'today', today, 'source', 'alphavantage',
    'sources', coalesce((select jsonb_agg(distinct i->>'source') from jsonb_array_elements(v_items) i),
                        '[]'::jsonb),
    'fetched_at', v_latest,
    'items', v_items);
end $$;
revoke all on function public.kb_upcoming_earnings(int) from public, anon;
grant execute on function public.kb_upcoming_earnings(int) to authenticated;
