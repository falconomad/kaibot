-- 0087: a rule test's "passed" is the full gate (#1565, audit 6 S6-1; decision 25's Product note of 17 Dec 2026),
-- a test never stays `running` for ever (#1596 S6-14), the registry's database copy is readable by the test runner
-- (#1571 S6-7), and the Rules list carries each test's verdict and paper-experiment request (#1583 W6-21, #1582 W6-20).
-- After 0015 (kaibot.trial_registry), 0038 / 0061 (kaibot.is_helper), 0073, 0082 and 0083. Status (applied or
-- pending): docs/ops/migrations_pending.md.
--
-- Why. Under 0082 a test said "passed" on S1, S2 and S4 alone, also for a hand-picked list (chosen today, with
-- hindsight), on SPY's price alone and with fills at the closing print, and 0083 then accepted the rule as a paper
-- experiment. The runner now judges S1 to S5 and gate v3's final_requires (verdict rules 2,
-- src/kaibot/evaluation/rule_tests.py); this file makes the server hold the same line.
--
-- 1) kaibot.rule_test_request.attempts (int, default 0): how many times the runner took the request. Additive.
-- 2) public.kb_helper_rule_test_next(): 0082's function, now counting `attempts` and returning it as
--    `request.attempt`; the runner ends a request taken a third time as could_not_run (two runs died without an
--    answer), so a crashing test is no longer taken again every six hours for ever. Same signature.
-- 3) public.kb_helper_rule_test_finish(...): 0082's function plus one check: a 'passed' verdict is refused (22023)
--    unless the rule's universe is the S&P 500, the result says `verdict_rules` 2, `can_pass` true, no reason in
--    `cannot_pass_because`, and every mark S1 to S5 true. Same signature, every other check unchanged.
-- 4) kaibot.rule_passed_refusal(rule_id): 0083's reading plus two refusals: `hand_picked` (a list rule never runs
--    as an experiment) and `earlier_rules` (a "passed" stored under 0082's verdict rules, without `verdict_rules`
--    2). 0083's trigger and kb_rule_start_experiment call it, so both hold the new line. Same signature.
-- 5) kaibot.rule_experiment_view(e): 0083's plus `runs_on_paper` false and `note`: nothing in the engine runs a
--    paper experiment yet (the request is recorded only).
-- 6) kaibot.rule_view(r): 0073's plus `test.verdict`, `test.tested_on`, `test.verdict_rules`,
--    `test.exploratory_only`, `test.may_experiment`, `test.why_not_experiment` and `experiment` (the request, or
--    null). kb_rules lists every rule through it, so the Rules list no longer says "the result is not available yet"
--    for a tested rule.
-- 7) public.kb_rule_cancel_experiment(p_id): owner only; moves the rule's `requested` experiment to `stopped`
--    (nothing ran). A running one is refused (55000; none can run today). Same key again: same answer.
-- 8) public.kb_helper_trial_rows(p_table, p_offset, p_limit): helper only, read only; a page of kaibot.trial
--    (id, strategy, params, metrics) or kaibot.trial_registry (id, trial_id, strategy, n_trials, row), ordered by id,
--    at most 1,000 rows. The test runner counts the user's earlier tests from it, as `trials.load` does.
--
-- The test budget is unchanged: 3 tests a month per user, counted by 0073's kb_rule_freeze. No row is written when
-- the file is applied; no table, column or row is dropped or deleted. Any time, also while the engine runs (the
-- engine never calls these functions). Changes no trading behaviour.
--
-- Check after applying (read-only):
--   select column_name from information_schema.columns
--    where table_schema = 'kaibot' and table_name = 'rule_test_request' and column_name = 'attempts';     -- attempts
--   select has_function_privilege('anon', 'public.kb_helper_trial_rows(text, integer, integer)', 'execute'); -- false
--   select has_function_privilege('authenticated', 'public.kb_rule_cancel_experiment(bigint)', 'execute'); -- true
--   select kaibot.rule_passed_refusal(-1);                                                              -- no_rule

-- #1519 (audit 6 B6-3): refuses to run over a database that already has a later migration, so re-running this
-- file can never put back older function bodies (docs/ops/migrations_pending.md, "Never").
do $kb_level$
declare lvl integer;
begin
  if to_regprocedure('public.kb_schema_level()') is not null then
    execute 'select public.kb_schema_level()' into lvl;
    if lvl > 87 then
      raise exception '0087 is older than this database (schema level %): an applied migration is never run again (#1519)', lvl;
    end if;
  end if;
end
$kb_level$;

alter table kaibot.rule_test_request add column if not exists attempts int not null default 0;

create or replace function public.kb_helper_rule_test_next()
returns jsonb
language plpgsql volatile security definer set search_path = '' as $$
declare
  t kaibot.rule_test_request;
  r kaibot.user_rule;
  again boolean;
begin
  if not kaibot.is_helper() then raise exception 'not authorised' using errcode = '42501'; end if;
  select * into t from kaibot.rule_test_request q
   where q.kind = 'test'
     and (q.state = 'queued' or (q.state = 'running' and q.started_at < now() - interval '6 hours'))
   order by q.requested_at, q.id
   limit 1
   for update skip locked;
  if t.id is null then return null; end if;
  again := t.state = 'running';
  update kaibot.rule_test_request set state = 'running', started_at = now(), attempts = attempts + 1
   where id = t.id returning * into t;
  select * into r from kaibot.user_rule u where u.id = t.rule_id for update;
  if r.state = 'frozen' then
    update kaibot.user_rule set state = 'testing', updated_at = now() where id = r.id returning * into r;
  end if;
  return jsonb_build_object(
    'request', jsonb_build_object('id', t.id, 'rule_id', t.rule_id, 'owner', t.owner, 'kind', t.kind,
      'idea_no', t.idea_no, 'month', to_char(t.month, 'YYYY-MM'), 'prereg_sha256', t.prereg_sha256,
      'requested_at', t.requested_at, 'started_at', t.started_at, 'taken_again', again,
      'attempt', t.attempts),
    'rule', jsonb_build_object('id', r.id, 'owner', r.owner, 'name', r.name, 'state', r.state,
      'universe_kind', r.universe_kind, 'universe_symbols', to_jsonb(r.universe_symbols),
      'signals', to_jsonb(r.signals), 'hold_top', r.hold_top, 'keep_rank', r.keep_rank, 'cadence', r.cadence,
      'cadence_day', r.cadence_day, 'market_filter', r.market_filter, 'frozen_at', r.frozen_at,
      'prereg_text', r.prereg_text, 'prereg_sha256', r.prereg_sha256));
end $$;

create or replace function public.kb_helper_rule_test_finish(p_id bigint, p_state text, p_result jsonb,
                                                             p_trial jsonb)
returns jsonb
language plpgsql volatile security definer set search_path = '' as $$
declare
  t kaibot.rule_test_request;
  v_name text;
  v_n int;
  v_to date;
  v_from date;
  v_have text;
  r kaibot.user_rule;
begin
  if not kaibot.is_helper() then raise exception 'not authorised' using errcode = '42501'; end if;
  if p_state is null or p_state not in ('done', 'could_not_run') then
    raise exception 'p_state: done or could_not_run' using errcode = '22023';
  end if;
  select * into t from kaibot.rule_test_request q where q.id = p_id for update;
  if t.id is null then raise exception 'no such test request' using errcode = 'P0002'; end if;
  if t.state <> 'running' then
    raise exception 'the test request is %, not running', t.state using errcode = '55000';
  end if;
  v_name := 'user_rule_' || t.rule_id;
  select * into r from kaibot.user_rule u where u.id = t.rule_id;

  -- the result: an object of bounded size, in the gate's language, never from the hold-out
  if p_result is null or jsonb_typeof(p_result) <> 'object' then
    raise exception 'p_result must be a json object' using errcode = '22023';
  end if;
  if length(p_result::text) > 262144 then raise exception 'p_result: at most 256 kB' using errcode = '22023'; end if;
  if p_state = 'done' then
    if p_result->>'verdict' is null or p_result->>'verdict' not in ('passed', 'did_not_pass') then
      raise exception 'p_result.verdict: passed or did_not_pass' using errcode = '22023';
    end if;
    begin
      v_to := (p_result->'window'->>'to')::date;
      v_from := (p_result->'holdout'->>'kept_unseen_from')::date;
    exception when others then
      raise exception 'p_result: window.to and holdout.kept_unseen_from must be dates' using errcode = '22023';
    end;
    if v_to is null or v_from is null or v_to >= v_from then
      raise exception 'p_result: the window must end before the hold-out' using errcode = '22023';
    end if;
    -- 0087 (#1565, verdict rules 2): "passed" only for the point-in-time S&P 500, judged by S1 to S5 and gate v3's
    -- final_requires, with no reason it cannot pass; a hand-picked list is exploratory only and never passes
    if p_result->>'verdict' = 'passed' and (
         r.universe_kind is distinct from 'sp500'
      or p_result->'verdict_rules' is distinct from '2'::jsonb
      or p_result->'can_pass' is distinct from 'true'::jsonb
      or coalesce(jsonb_array_length(case when jsonb_typeof(p_result->'cannot_pass_because') = 'array'
                                          then p_result->'cannot_pass_because' end), -1) <> 0
      or exists (select 1 from unnest(array['s1_after_costs', 's2_doubled_costs', 's3_chance', 's4_luck',
                                            's5_point_in_time']) k
                  where p_result->'marks'->k is distinct from 'true'::jsonb)) then
      raise exception 'p_result.verdict: passed needs verdict rules 2, every mark S1 to S5 and the S&P 500 as it was '
                      '(a hand-picked list is exploratory only)' using errcode = '22023';
    end if;
    if coalesce(p_result->'holdout'->>'final_check_used', '') <> 'false' then
      raise exception 'p_result: a test never uses the final check' using errcode = '22023';
    end if;
    if jsonb_typeof(coalesce(p_result->'chart', '[]'::jsonb)) <> 'array' or exists (
         select 1 from jsonb_array_elements(coalesce(p_result->'chart', '[]'::jsonb)) e
          where jsonb_typeof(e) <> 'object' or (e->>'date') is null or (e->>'date') > v_to::text) then
      raise exception 'p_result.chart: every point is dated inside the window' using errcode = '22023';
    end if;
  elsif coalesce(btrim(p_result->>'missing'), '') = '' then
    raise exception 'p_result.missing: say in words what was missing' using errcode = '22023';
  end if;

  -- the trial row: this rule's, this request's registration, counted
  if p_trial is null or jsonb_typeof(p_trial) <> 'object' or jsonb_typeof(p_trial->'row') is distinct from 'object'
     or jsonb_typeof(p_trial->'trial_id') is distinct from 'string'
     or jsonb_typeof(p_trial->'n_trials') is distinct from 'number' then
    raise exception 'p_trial: {trial_id, ts, strategy, n_trials, row}' using errcode = '22023';
  end if;
  v_n := (p_trial->>'n_trials')::int;
  if p_trial->>'strategy' is distinct from v_name or p_trial->'row'->>'strategy' is distinct from v_name then
    raise exception 'p_trial: the trial row is not %''s', v_name using errcode = '22023';
  end if;
  if p_trial->'row'->>'prereg_sha256' is distinct from t.prereg_sha256 then
    raise exception 'p_trial: the trial row does not carry the request''s pre-registration' using errcode = '22023';
  end if;
  if p_trial->'row'->>'owner' is distinct from t.owner::text then
    raise exception 'p_trial: the trial row is not this user''s' using errcode = '22023';
  end if;
  if coalesce(p_trial->'row'->>'primary', '') <> 'false' then
    raise exception 'p_trial: a user rule is never a primary hypothesis (decision 23)' using errcode = '22023';
  end if;
  if (p_state = 'done' and v_n <> 1) or v_n not in (0, 1) or (p_trial->'row'->>'n_trials')::int is distinct from v_n
  then
    raise exception 'p_trial.n_trials: 1 for a test that ran, 0 or 1 for one that could not' using errcode = '22023';
  end if;
  insert into kaibot.trial_registry (trial_id, ts, strategy, n_trials, "row")
  values (p_trial->>'trial_id', nullif(p_trial->>'ts', '')::timestamptz, v_name, v_n, p_trial->'row')
  on conflict (trial_id) do nothing;
  select tr.strategy into v_have from kaibot.trial_registry tr where tr.trial_id = p_trial->>'trial_id';
  if v_have is distinct from v_name then
    raise exception 'p_trial: trial id % belongs to another rule', p_trial->>'trial_id' using errcode = '22023';
  end if;

  update kaibot.rule_test_request set state = p_state, finished_at = now(), trial_id = p_trial->>'trial_id',
    result = p_result
  where id = t.id returning * into t;
  update kaibot.user_rule set state = 'tested', updated_at = now()
  where id = t.rule_id and state in ('frozen', 'testing');
  return jsonb_build_object('request_id', t.id, 'rule_id', t.rule_id, 'state', t.state, 'trial_id', t.trial_id,
                            'finished_at', t.finished_at);
end $$;

-- Why a rule may not start as a paper experiment, read from the stored rows; null when it passed its own test
-- under verdict rules 2 on the point-in-time S&P 500 (0083's reading plus hand_picked and earlier_rules).
create or replace function kaibot.rule_passed_refusal(p_rule_id bigint) returns text
language plpgsql stable set search_path = '' as $$
declare r kaibot.user_rule; t kaibot.rule_test_request;
begin
  select * into r from kaibot.user_rule where id = p_rule_id;
  if r.id is null then return 'no_rule'; end if;
  if r.state = 'retired' then return 'retired'; end if;
  if r.state = 'draft' then return 'draft'; end if;
  select * into t from kaibot.rule_test_request where rule_id = r.id and kind = 'test';
  if r.state = 'frozen' or t.id is null or t.state = 'queued' then return 'queued'; end if;
  if r.state = 'testing' or t.state = 'running' then return 'testing'; end if;
  if t.state = 'could_not_run' then return 'could_not_run'; end if;
  if t.result is null or jsonb_typeof(t.result) <> 'object' or t.result->>'verdict' is null then
    return 'no_result'; end if;
  if t.result->>'verdict' = 'did_not_pass' then return 'did_not_pass'; end if;
  if t.result->>'verdict' is distinct from 'passed' then return 'no_result'; end if;
  if r.universe_kind is distinct from 'sp500' then return 'hand_picked'; end if;
  if t.result->'verdict_rules' is distinct from '2'::jsonb then return 'earlier_rules'; end if;
  if r.state = 'tested' and t.state = 'done' then return null; end if;
  return 'no_result';
end $$;
revoke all on function kaibot.rule_passed_refusal(bigint) from public, anon, authenticated;

create or replace function kaibot.rule_experiment_view(e kaibot.rule_experiment) returns jsonb
language sql stable set search_path = '' as $$
  select jsonb_build_object('id', e.id, 'rule_id', e.rule_id, 'ends_on', e.ends_on, 'confirm_first', e.confirm_first,
                            'requested_at', e.requested_at, 'state', e.state, 'paper_only', true,
                            'runs_on_paper', false,
                            'note', 'requested only: nothing in the engine runs a paper experiment yet');
$$;
revoke all on function kaibot.rule_experiment_view(kaibot.rule_experiment) from public, anon, authenticated;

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
                     'has_result', t.result is not null,
                     -- 0087 (#1583 W6-21): the list says passed / did not pass without opening the rule
                     'verdict', case when t.state = 'done' then t.result->>'verdict' end,
                     'tested_on', t.result->>'tested_on',
                     'verdict_rules', case when t.state = 'done' then t.result->'verdict_rules' end,
                     'exploratory_only', coalesce(t.result->'exploratory_only', to_jsonb(r.universe_kind <> 'sp500')),
                     'may_experiment', kaibot.rule_passed_refusal(r.id) is null,
                     'why_not_experiment', kaibot.rule_passed_refusal(r.id))
               from kaibot.rule_test_request t where t.rule_id = r.id and t.kind = 'test'),
    -- 0087 (#1582 W6-20): the paper-experiment request, so the page shows it and can cancel it
    'experiment', (select kaibot.rule_experiment_view(e) from kaibot.rule_experiment e where e.rule_id = r.id))
$$;
revoke all on function kaibot.rule_view(kaibot.user_rule) from public, anon, authenticated;

create or replace function public.kb_rule_cancel_experiment(p_id bigint) returns jsonb
language plpgsql volatile security definer set search_path = '' as $$
declare me uuid := (select auth.uid()); r kaibot.user_rule; e kaibot.rule_experiment;
begin
  if not kaibot.is_owner() then raise exception 'not authorised' using errcode = '42501'; end if;
  select * into r from kaibot.user_rule where id = p_id and owner = me;
  if r.id is null then raise exception 'no such rule' using errcode = 'P0002'; end if;
  select * into e from kaibot.rule_experiment where rule_id = r.id and owner = me for update;
  if e.id is null then raise exception 'this rule has no paper experiment' using errcode = 'P0002'; end if;
  if e.state = 'requested' then
    update kaibot.rule_experiment set state = 'stopped' where id = e.id returning * into e;
  elsif e.state = 'running' then
    raise exception 'a running experiment is stopped from its own page' using errcode = '55000';
  end if;
  return jsonb_build_object('experiment', kaibot.rule_experiment_view(e), 'rule', kaibot.rule_view(r));
end $$;

create or replace function public.kb_helper_trial_rows(p_table text, p_offset int, p_limit int) returns jsonb
language plpgsql stable security definer set search_path = '' as $$
declare lim int := least(greatest(coalesce(p_limit, 1000), 1), 1000); off int := greatest(coalesce(p_offset, 0), 0);
begin
  if not kaibot.is_helper() then raise exception 'not authorised' using errcode = '42501'; end if;
  if p_table = 'trial_registry' then
    return coalesce((select jsonb_agg(jsonb_build_object('id', x.id, 'trial_id', x.trial_id, 'strategy', x.strategy,
                                                         'n_trials', x.n_trials, 'row', x."row") order by x.id)
                       from (select * from kaibot.trial_registry order by id limit lim offset off) x), '[]'::jsonb);
  elsif p_table = 'trial' then
    return coalesce((select jsonb_agg(jsonb_build_object('id', x.id, 'strategy', x.strategy, 'params', x.params,
                                                         'metrics', x.metrics) order by x.id)
                       from (select * from kaibot.trial order by id limit lim offset off) x), '[]'::jsonb);
  end if;
  raise exception 'p_table: trial or trial_registry' using errcode = '22023';
end $$;

revoke all on function public.kb_helper_rule_test_next() from public, anon, service_role;
revoke all on function public.kb_helper_rule_test_finish(bigint, text, jsonb, jsonb) from public, anon, service_role;
grant execute on function public.kb_helper_rule_test_next() to authenticated;
grant execute on function public.kb_helper_rule_test_finish(bigint, text, jsonb, jsonb) to authenticated;
revoke all on function public.kb_helper_trial_rows(text, int, int) from public, anon, service_role;
grant execute on function public.kb_helper_trial_rows(text, int, int) to authenticated;
revoke all on function public.kb_rule_cancel_experiment(bigint) from public, anon;
grant execute on function public.kb_rule_cancel_experiment(bigint) to authenticated;
