-- 0071: the Rule page's read-only fields (#1353, from the Rule page design #1338, docs/design/rule_page.md sections
-- 2.1, 2.2, 3.3 and 6). After 0015 (kaibot.trial_registry) and 0070 (kaibot.book_level_limits); independent of
-- 0068 (the registry's copy) and 0069. Status (applied or pending): docs/ops/migrations_pending.md.
--
-- Why. The Rule page shows the live rule in five plain lines, its ten-year test verdict as a sentence with its date,
-- how many ideas the programme has tested (every test raises the pass mark), the review date of the experiment, and
-- in the Change level sheet what a level change does to the stocks held. Today the web turns tag strings into text
-- (lib/gateview.ts, lib/experiment.ts) and has no count of ideas. This file answers them in one call:
--
--   public.kb_rule_card(p_run bigint default null): owner-only. Shape: docs/ops/results_rpc.md ("kb_rule_card").
--   - `lines`: the five sentences, checked against the engine code and docs/prereg/trend_momentum.md (#1353);
--   - `test`: the verdict of strategies/registry.EVIDENCE (failed, decided 13 Nov 2026, decision 15 section 11;
--     the re-run on the full point-in-time list of 27 Nov 2026 fails the same marks), in words;
--   - `experiment`: paper only, ends on profiles.yaml `experiment_ends_on` (the owner's review date);
--   - `ideas_tested`: distinct rules (a neighbour "rule~x" counts as its rule) and configurations in
--     kaibot.trial_registry; null with a reason while the table holds no row (its copy from the research machine
--     is migration 0068, #1246);
--   - `level_change`: what a level change does, in the sentences of the #1353 answer, and the levels' limits (0070);
--   - with a run: its level and the end line now.
-- tests/test_rule_card_sql.py keeps the verdict, the review date and the exposure figures equal to the code.
--
-- Additive: one `create or replace function`, revoke and grant. No table change; no insert, update, delete, drop or
-- truncate. Any time, also while the engine runs (the engine never calls it). Changes no trading behaviour.
--
-- Check after applying (read-only):
--   select has_function_privilege('anon', 'public.kb_rule_card(bigint)', 'execute');            -- false
--   select has_function_privilege('authenticated', 'public.kb_rule_card(bigint)', 'execute');   -- true
--   as the owner: select public.kb_rule_card()->'ideas_tested';  -- {count: null, reason: ...} until 0068's first copy

-- #1519 (audit 6 B6-3): refuses to run over a database that already has a later migration, so re-running this
-- file can never put back older function bodies (docs/ops/migrations_pending.md, "Never").
do $kb_level$
declare lvl integer;
begin
  if to_regprocedure('public.kb_schema_level()') is not null then
    execute 'select public.kb_schema_level()' into lvl;
    if lvl > 71 then
      raise exception '0071 is older than this database (schema level %): an applied migration is never run again (#1519)', lvl;
    end if;
  end if;
end
$kb_level$;

create or replace function public.kb_rule_card(p_run bigint default null) returns jsonb
language plpgsql stable security definer set search_path = '' as $$
declare
  v_rows bigint; v_ideas bigint; v_conf bigint; v_last timestamptz; v_level text; v_lim jsonb;
begin
  if not kaibot.is_owner() then raise exception 'not authorised' using errcode = '42501'; end if;
  select count(*), count(distinct split_part(t.strategy, '~', 1)), coalesce(sum(t.n_trials), 0), max(t.logged_at)
    into v_rows, v_ideas, v_conf, v_last from kaibot.trial_registry t;
  if p_run is not null then
    select r.level into v_level from kaibot.run r where r.id = p_run;
    v_lim := (select l from jsonb_array_elements(kaibot.book_level_limits()) l where l->>'level' = v_level);
  end if;
  return jsonb_build_object(
    'rule', 'trend_momentum',
    'name', 'Trend momentum',
    'prereg', 'docs/prereg/trend_momentum.md',
    'lines', jsonb_build_array(
      jsonb_build_object('key', 'picks_from', 'label', 'Picks from', 'text',
        'the S&P 500 stocks that cost at least $5 and trade at least $50 million a day (20-day average)'),
      jsonb_build_object('key', 'looks_for', 'label', 'Looks for', 'text',
        'the strongest and steadiest rises over the last 90 trading days (about four months)'),
      jsonb_build_object('key', 'holds', 'label', 'Holds', 'text',
        'up to 30 stocks, bought from the top fifth of the list. It sells a stock when it leaves the top fifth, '
        || 'closes below its 100-day average, or has moved more than 15% in one day within the last 90 trading days'),
      jsonb_build_object('key', 'decides', 'label', 'Decides', 'text',
        'once a week, after Tuesday''s close. Orders go out on Wednesday near the close, from 15:50 to 15:57 ET '
        || '(21:50 in Berlin). If Wednesday is a holiday, on the next trading day of that week'),
      jsonb_build_object('key', 'stays_out_when', 'label', 'Stays out when', 'text',
        'SPY (the S&P 500) closes below its 200-day average: then it buys nothing new and keeps what it holds '
        || 'until each stock''s own sell signal')),
    'test', jsonb_build_object(
      'passed', false, 'verdict', 'did_not_pass', 'decided', '2026-11-13'::date, 'rerun_same_result', '2026-11-27'::date,
      'beat_same_spy_by_more_than_luck', false,
      'marks_failed', jsonb_build_array(2, 3, 4, 5),
      'reason', 'Over ten years it made money, but after costs it did not beat SPY by enough for the falls it took, '
        || 'and it did no better than random picks of the same kind of stocks, so its result could be luck. '
        || 'It also failed at twice the costs and on the stock list as it was at each date.',
      'source', 'docs/decisions/15_engine_v3.md section 11'),
    'experiment', jsonb_build_object('paper_only', true, 'ends_on', '2027-01-31'::date,
      'why', 'A paper experiment to check that live trading matches the test (tracking, fills, stops). '
        || 'The owner reviews it on its end date; nothing in the engine acts on the date.'),
    'ideas_tested', case when v_rows = 0 then jsonb_build_object('count', null, 'configurations', null,
        'reason', 'The trial registry has not been copied to the database yet (migration 0068, #1246).')
      else jsonb_build_object('count', v_ideas, 'configurations', v_conf, 'as_of', v_last, 'reason', null) end,
    'level_change', jsonb_build_object(
      'applies_from', 'the next session',
      'holdings', 'kaibo keeps the stocks it holds and sells them only as the rule says. It buys nothing new while '
        || 'the stocks are above the new limit for money in stocks. A stock above the new per-stock limit is cut '
        || 'to it at the next resize week (every second Wednesday).',
      'end_line', 'The new end line counts from the first session at the new level, measured from the pot''s peak: '
        || 'if the pot is already further below its peak than the new line, kaibo ends the rule in that session '
        || 'and sells every stock (two checks a minute apart), and the rule does not trade again until you '
        || 're-enable it.',
      'levels', kaibot.book_level_limits()),
    'run', case when p_run is null or v_level is null then null
      else jsonb_build_object('run_id', p_run, 'level', v_level, 'limits', v_lim) end);
end $$;

revoke all on function public.kb_rule_card(bigint) from public, anon;
grant execute on function public.kb_rule_card(bigint) to authenticated;
