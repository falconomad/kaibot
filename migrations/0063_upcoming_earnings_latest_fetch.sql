-- 0063: the upcoming-earnings card reads only the rows of the newest calendar fetch (#877, M26 ticket 12.8; third
-- engine audit D-17, "stale calendar rows"). DISPLAY ONLY.
--
-- Status (applied or pending): docs/ops/migrations_pending.md.
-- Production migrations are the stakeholder's (or Product on his word). After 0054 (and 0061 if applied: both use
-- kaibot.is_owner(), whatever its body). Any time, also while the engine runs: the engine never reads the calendar
-- (tests/test_earnings_calendar_sql.py, tests/unit/test_av_isolation_877.py).
--
-- Why. kaibot.earnings_calendar_refresh (0054) upserts each fetch's rows by (symbol, fiscal_date_ending) and deletes
-- only rows whose report date has passed. A row that a later fetch no longer carries (Alpha Vantage moved the report
-- to another fiscal period, or dropped it) stayed on the Home card until its old date passed. Every row of one fetch
-- carries that fetch's fetched_at (one call, one p_fetched_at), so the card now shows only rows with the newest
-- fetched_at. Older rows stay in the table (no delete) and leave it as before, once their date has passed.
--
-- What changes: `create or replace` of public.kb_upcoming_earnings(int), the same body as 0054's plus one condition.
-- No delete, drop or truncate; no grant changes.

-- #1519 (audit 6 B6-3): refuses to run over a database that already has a later migration, so re-running this
-- file can never put back older function bodies (docs/ops/migrations_pending.md, "Never").
do $kb_level$
declare lvl integer;
begin
  if to_regprocedure('public.kb_schema_level()') is not null then
    execute 'select public.kb_schema_level()' into lvl;
    if lvl > 63 then
      raise exception '0063 is older than this database (schema level %): an applied migration is never run again (#1519)', lvl;
    end if;
  end if;
end
$kb_level$;

create or replace function public.kb_upcoming_earnings(p_days int default 30) returns jsonb
language plpgsql stable security definer set search_path = '' as $$
declare
  today date := (now() at time zone 'America/New_York')::date;
  v_days int := greatest(1, least(coalesce(p_days, 30), 90));
  v_run bigint;
  v_session date;
  v_latest timestamptz;
begin
  if not kaibot.is_owner() then raise exception 'not authorised' using errcode = '42501'; end if;
  select r.id into v_run from kaibot.run r
   where r.kind = 'paper' and r.status in ('running', 'paused') order by r.id desc limit 1;
  if v_run is not null then
    select max(p.session) into v_session from kaibot.ledger_position p where p.run_id = v_run;
  end if;
  select max(c.fetched_at) into v_latest from kaibot.earnings_calendar c;
  return jsonb_build_object(
    'as_of', now(), 'today', today, 'source', 'alphavantage',
    'fetched_at', v_latest,
    'items', coalesce((
      select jsonb_agg(jsonb_build_object('symbol', c.symbol, 'report_date', c.report_date,
                                          'days_until', c.report_date - today, 'report_time', c.report_time,
                                          'fiscal_date_ending', c.fiscal_date_ending, 'estimate', c.estimate,
                                          'currency', c.currency)
                       order by c.report_date, c.symbol)
        from kaibot.earnings_calendar c
       where c.report_date >= today and c.report_date <= today + v_days
         and c.fetched_at = v_latest  -- 0063 (#877, D-17): only the newest fetch's rows, never a stale one
         and c.symbol in (select p.symbol from kaibot.ledger_position p
                           where p.run_id = v_run and p.session = v_session and p.qty <> 0)), '[]'::jsonb));
end $$;
revoke all on function public.kb_upcoming_earnings(int) from public, anon;
grant execute on function public.kb_upcoming_earnings(int) to authenticated;
