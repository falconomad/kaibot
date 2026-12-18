-- 0072: one stock's daily closes for the stock sheet's price chart (#1354, from the charts design #1331,
-- docs/design/charts_v1.md section 4, hand-off H3). After 0018 (ledger_day, ledger_position); independent of
-- 0019-0071. Status (applied or pending): docs/ops/migrations_pending.md.
--
-- What the database holds. The only daily closes in Supabase are the ledger's marks (`ledger_position.mark`, the
-- close of a session, `priced = true`): one per held (rule, symbol, session). The daily bar store the engine decides
-- on is on the Mac, not in the database. So this answer has a close only for the sessions a run held the stock, at
-- the raw price of that day (not adjusted for a later split), and no 100-day average. It says so in the answer
-- (`complete`, `adjusted`, `missing`) instead of inventing a source. The rest (closes before the buy, split-adjusted,
-- and the 100-day average) needs a data job: #1375 (team:data) names the table it writes; a later migration then
-- reads it here with the same answer shape.
--
-- public.kb_price_history(p_symbol text, p_sessions int default 90): owner-only. The last `p_sessions` (1 to 400)
-- sessions of the ledger (any run), and in them the stock's close where a run held it, oldest first. Only stocks a
-- run holds or held (no general price API). Point in time: closed sessions only (a ledger_day row exists).
-- Shape: docs/ops/results_rpc.md ("kb_price_history").
--
-- Additive: one `create or replace function`, revoke and grant. No table change; no insert, update, delete, drop or
-- truncate. Any time, also while the engine runs (the engine never calls it). Changes no trading behaviour.
--
-- Check after applying (read-only):
--   select has_function_privilege('anon', 'public.kb_price_history(text, int)', 'execute');            -- false
--   select has_function_privilege('authenticated', 'public.kb_price_history(text, int)', 'execute');   -- true
--   as the owner: select public.kb_price_history('XOM')->'points';   -- the closes of the sessions XOM was held

-- #1519 (audit 6 B6-3): refuses to run over a database that already has a later migration, so re-running this
-- file can never put back older function bodies (docs/ops/migrations_pending.md, "Never").
do $kb_level$
declare lvl integer;
begin
  if to_regprocedure('public.kb_schema_level()') is not null then
    execute 'select public.kb_schema_level()' into lvl;
    if lvl > 72 then
      raise exception '0072 is older than this database (schema level %): an applied migration is never run again (#1519)', lvl;
    end if;
  end if;
end
$kb_level$;

create or replace function public.kb_price_history(p_symbol text, p_sessions int default 90) returns jsonb
language plpgsql stable security definer set search_path = '' as $$
declare
  v_sym text := upper(btrim(coalesce(p_symbol, '')));
  v_n int := least(greatest(coalesce(p_sessions, 90), 1), 400);
  v_from date; v_to date; v_points jsonb; v_count int;
begin
  if not kaibot.is_owner() then raise exception 'not authorised' using errcode = '42501'; end if;
  if v_sym = '' or length(v_sym) > 12 then return null; end if;
  if not exists (select 1 from kaibot.ledger_position p where p.symbol = v_sym and p.qty > 0) then
    return jsonb_build_object('symbol', v_sym, 'held', false, 'sessions', v_n, 'from', null, 'to', null,
      'points', '[]'::jsonb, 'complete', false, 'adjusted', false, 'source', 'ledger_marks',
      'missing', 'Only stocks a run holds or held have prices here.');
  end if;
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
