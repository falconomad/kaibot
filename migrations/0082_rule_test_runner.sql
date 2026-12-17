-- 0082: the rule builder's test runner writes through two helper-only functions (decision 25; #1392, the engine
-- side of the builder). After 0015 (kaibot.trial_registry), 0038 / 0061 (kaibot.is_helper) and 0073 (kaibot.user_rule,
-- kaibot.rule_test_request). Status (applied or pending): docs/ops/migrations_pending.md.
--
-- Why. 0073 queues one rule_test_request per frozen-and-submitted rule; nothing moved a request on. The runner
-- (`python -m kaibot.evaluation.rule_tests`, a research-runner job on the owner's Mac, never the live loop) signs in
-- as the helper (helper.env, docs/ops/helper_role.md), never with the service key, so it needs a narrow write path,
-- as 0068 gave the trial registry's mirror.
--
-- 1) public.kb_helper_rule_test_next(): the helper only. Takes the oldest queued request of kind 'test' (or one
--    left 'running' for more than 6 hours by a runner that died), sets it 'running' and its rule 'testing', and
--    returns {request, rule}: the request's id, owner, idea number and pre-registration hash, and the frozen rule as
--    the compiler reads it (the five fields, the list frozen by value, prereg_text, prereg_sha256). null when the
--    queue is empty. `for update skip locked`: two runners never take the same request. Final checks (kind
--    'final_check') are not taken here (a later story; they need an opening of config/holdout.yaml).
-- 2) public.kb_helper_rule_test_finish(p_id, p_state, p_result, p_trial): the helper only. Ends a 'running' request
--    as 'done' or 'could_not_run' with its result in the gate's language, and writes its trial row into
--    kaibot.trial_registry in the same transaction (insert only, `on conflict (trial_id) do nothing`, as 0068), so
--    `rule_test_request.trial_id` always points at a row that exists. Every test has a trial row: `n_trials` 1 for a
--    test that ran, 0 or 1 for one that could not run (0: nothing was read, no result was seen). The trial row must
--    be this rule's (`strategy` user_rule_<id>), carry the request's pre-registration hash and owner, and say it is
--    not a primary hypothesis. The result must never reach the hold-out: a 'done' result names its window, the date
--    the hold-out starts (`holdout.kept_unseen_from`), ends before it, has no chart point after the window, and says
--    the final check was not used. The rule goes to 'tested'.
-- 3) public.kb_rule_result(p_id): 0073's function with one sentence changed: a queued test now waits for the
--    runner's next run (0073 said the runner was not built). Same signature, same answer otherwise.
--
-- The budget stays 0073's (3 tests a month per user, counted at freeze, server-side): the runner never creates a
-- request. Additive: two new functions and one `create or replace` of an owner-only reader; no table changes, no row
-- written when the file is applied. Any time, also while the engine runs (the engine never calls them). Changes no
-- trading behaviour.
--
-- Check after applying (read-only):
--   select has_function_privilege('anon', 'public.kb_helper_rule_test_next()', 'execute');                     -- false
--   select has_function_privilege('authenticated', 'public.kb_helper_rule_test_next()', 'execute');            -- true
--   select has_function_privilege('service_role', 'public.kb_helper_rule_test_finish(bigint, text, jsonb, jsonb)',
--          'execute');                                                                                        -- false

-- #1519 (audit 6 B6-3): refuses to run over a database that already has a later migration, so re-running this
-- file can never put back older function bodies (docs/ops/migrations_pending.md, "Never").
do $kb_level$
declare lvl integer;
begin
  if to_regprocedure('public.kb_schema_level()') is not null then
    execute 'select public.kb_schema_level()' into lvl;
    if lvl > 82 then
      raise exception '0082 is older than this database (schema level %): an applied migration is never run again (#1519)', lvl;
    end if;
  end if;
end
$kb_level$;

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
  update kaibot.rule_test_request set state = 'running', started_at = now() where id = t.id returning * into t;
  select * into r from kaibot.user_rule u where u.id = t.rule_id for update;
  if r.state = 'frozen' then
    update kaibot.user_rule set state = 'testing', updated_at = now() where id = r.id returning * into r;
  end if;
  return jsonb_build_object(
    'request', jsonb_build_object('id', t.id, 'rule_id', t.rule_id, 'owner', t.owner, 'kind', t.kind,
      'idea_no', t.idea_no, 'month', to_char(t.month, 'YYYY-MM'), 'prereg_sha256', t.prereg_sha256,
      'requested_at', t.requested_at, 'started_at', t.started_at, 'taken_again', again),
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

-- 0073's reader with the queued sentence brought up to date (the runner exists now); nothing else changed.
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
      when t.result is null and t.state = 'running' then 'being tested now'
      when t.result is null then 'not run yet: the request waits in the queue for the test runner''s next run'
      else null end);
end $$;

revoke all on function public.kb_helper_rule_test_next() from public, anon, service_role;
revoke all on function public.kb_helper_rule_test_finish(bigint, text, jsonb, jsonb) from public, anon, service_role;
grant execute on function public.kb_helper_rule_test_next() to authenticated;
grant execute on function public.kb_helper_rule_test_finish(bigint, text, jsonb, jsonb) to authenticated;
revoke all on function public.kb_rule_result(bigint) from public, anon;
grant execute on function public.kb_rule_result(bigint) to authenticated;
