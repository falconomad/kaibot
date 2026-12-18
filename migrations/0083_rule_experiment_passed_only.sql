-- 0083: a paper experiment starts only for a rule that PASSED its own test (#1474; decision 25 section 2 point 6 and
-- section 4, the owner's choice of 14 Dec 2026). After 0073 (kaibot.user_rule, kaibot.rule_test_request,
-- kaibot.rule_view, kaibot.is_owner). Reads the result the test runner of 0082 (#1392) writes, but needs only 0073's
-- tables, so it applies before or after 0082. Status (applied or pending): docs/ops/migrations_pending.md.
--
-- Why. The web hides the R7 button unless a rule passed (`mayExperiment`), but the server function the R7 screen
-- calls, `kb_rule_start_experiment`, was in no migration, so nothing on the server enforced it. This file adds it,
-- and the table it writes, with the check on the server: it reads the stored test result, never a flag sent by the
-- client.
--
-- "Passed" (kaibot.rule_passed_refusal answers null): the rule is `tested` (so not draft, frozen, testing or
-- retired) AND its test request (kind 'test') is `done` AND the stored result says `"verdict": "passed"`. Anything
-- else is refused with a code naming why: draft, queued, testing, could_not_run, did_not_pass, retired, no_result.
--
-- 1) kaibot.rule_experiment: one row per rule (unique rule_id) asking for a labelled paper experiment: its end date,
--    the weeks whose order lists the user confirms first (decision 25 point 6, "show me, I confirm"), the request's
--    idempotency key, and state requested | running | ended | stopped. There is no column for size, stop, exit or
--    price: the level and risk/gate.py set them, as for every rule. Paper only. RLS on, no privilege for anon or
--    authenticated. Nothing in the engine reads it yet (the engine side of the experiment comes after the release);
--    when it does, `kaibot.rule_passed_refusal` is the check it repeats (src/kaibot/strategies/rule_experiment.py).
-- 2) A guard trigger on kaibot.rule_experiment: a row (insert, or an update that moves it to `running`) for a rule
--    that has not passed is refused with KB412, also when written directly, not through the function below.
-- 3) public.kb_rule_start_experiment(p_id bigint, p_ends_on date, p_confirm_first int, p_idem text): owner-only,
--    security definer, empty search_path (the 0073 pattern). Refuses a rule that has not passed (KB412, hint = the
--    code above); an end date not after today (New York) or more than 366 days ahead, confirm_first outside 1-52, or
--    a malformed key (22023); a second experiment of the same rule (55000). The same key again answers the same.
--
-- Errors: 42501 not authorised; P0002 no such rule; KB412 the rule has not passed its own test (message "only a rule
-- that passed its own test can run as a paper experiment (this rule: <code>)", hint <code>); 22023 an argument is
-- wrong; 55000 the rule already has an experiment.
--
-- Additive: one new table with its trigger, new functions, revoke and grant. No change to an existing table or
-- function; no row is written when the file is applied. Any time, also while the engine runs (the engine never calls
-- it). Changes no trading behaviour.
--
-- Check after applying (read-only):
--   select to_regclass('kaibot.rule_experiment') is not null;                                              -- true
--   select has_function_privilege('anon', 'public.kb_rule_start_experiment(bigint, date, integer, text)',
--          'execute');                                                                                     -- false
--   select has_function_privilege('authenticated', 'public.kb_rule_start_experiment(bigint, date, integer, text)',
--          'execute');                                                                                     -- true
--   select has_table_privilege('authenticated', 'kaibot.rule_experiment', 'select');                        -- false

-- #1519 (audit 6 B6-3): refuses to run over a database that already has a later migration, so re-running this
-- file can never put back older function bodies (docs/ops/migrations_pending.md, "Never").
do $kb_level$
declare lvl integer;
begin
  if to_regprocedure('public.kb_schema_level()') is not null then
    execute 'select public.kb_schema_level()' into lvl;
    if lvl > 83 then
      raise exception '0083 is older than this database (schema level %): an applied migration is never run again (#1519)', lvl;
    end if;
  end if;
end
$kb_level$;

create table if not exists kaibot.rule_experiment (
  id              bigint generated always as identity primary key,
  rule_id         bigint not null unique references kaibot.user_rule (id),
  owner           uuid not null,
  ends_on         date not null,
  confirm_first   int not null check (confirm_first between 1 and 52),
  idem            text not null check (idem ~ '^[A-Za-z0-9_-]{8,64}$'),
  requested_at    timestamptz not null default now(),
  state           text not null default 'requested' check (state in ('requested', 'running', 'ended', 'stopped')),
  unique (owner, idem)
);
alter table kaibot.rule_experiment enable row level security;
revoke all on kaibot.rule_experiment from public, anon, authenticated;

-- Why a rule may not start as a paper experiment, read from the stored rows; null when it passed its own test.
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
  if r.state = 'tested' and t.state = 'done' and t.result->>'verdict' = 'passed' then return null; end if;
  return 'no_result';
end $$;
revoke all on function kaibot.rule_passed_refusal(bigint) from public, anon, authenticated;

create or replace function kaibot.rule_experiment_guard() returns trigger
language plpgsql set search_path = '' as $$
declare why text;
begin
  if tg_op = 'INSERT' or (new.state = 'running' and old.state is distinct from 'running') then
    why := kaibot.rule_passed_refusal(new.rule_id);
    if why is not null then
      raise exception 'only a rule that passed its own test can run as a paper experiment (this rule: %)', why
        using errcode = 'KB412', hint = why;
    end if;
  end if;
  if tg_op = 'UPDATE' and (new.rule_id, new.owner, new.idem) is distinct from (old.rule_id, old.owner, old.idem) then
    raise exception 'an experiment''s rule, owner and key never change' using errcode = '55000';
  end if;
  return new;
end $$;
revoke all on function kaibot.rule_experiment_guard() from public, anon, authenticated;
drop trigger if exists rule_experiment_guard on kaibot.rule_experiment;
create trigger rule_experiment_guard before insert or update on kaibot.rule_experiment
  for each row execute function kaibot.rule_experiment_guard();

create or replace function kaibot.rule_experiment_view(e kaibot.rule_experiment) returns jsonb
language sql stable set search_path = '' as $$
  select jsonb_build_object('id', e.id, 'rule_id', e.rule_id, 'ends_on', e.ends_on, 'confirm_first', e.confirm_first,
                            'requested_at', e.requested_at, 'state', e.state, 'paper_only', true);
$$;
revoke all on function kaibot.rule_experiment_view(kaibot.rule_experiment) from public, anon, authenticated;

create or replace function public.kb_rule_start_experiment(p_id bigint, p_ends_on date, p_confirm_first int,
                                                          p_idem text) returns jsonb
language plpgsql volatile security definer set search_path = '' as $$
declare
  me uuid := (select auth.uid()); r kaibot.user_rule; e kaibot.rule_experiment; why text;
  today date := (now() at time zone 'America/New_York')::date;
begin
  if not kaibot.is_owner() then raise exception 'not authorised' using errcode = '42501'; end if;
  select * into r from kaibot.user_rule where id = p_id and owner = me for update;
  if r.id is null then raise exception 'no such rule' using errcode = 'P0002'; end if;
  if p_idem is null or p_idem !~ '^[A-Za-z0-9_-]{8,64}$' then
    raise exception 'p_idem: 8 to 64 letters, digits, - or _' using errcode = '22023'; end if;
  select * into e from kaibot.rule_experiment where owner = me and idem = p_idem;
  if e.id is not null and e.rule_id = r.id then
    return jsonb_build_object('experiment', kaibot.rule_experiment_view(e), 'rule', kaibot.rule_view(r));
  end if;
  why := kaibot.rule_passed_refusal(r.id);
  if why is not null then
    raise exception 'only a rule that passed its own test can run as a paper experiment (this rule: %)', why
      using errcode = 'KB412', hint = why;
  end if;
  if e.id is not null then
    raise exception 'p_idem: this key was used for another rule' using errcode = '22023'; end if;
  if p_ends_on is null or p_ends_on <= today or p_ends_on > today + 366 then
    raise exception 'p_ends_on: a date after today and at most a year ahead' using errcode = '22023'; end if;
  if p_confirm_first is null or p_confirm_first not between 1 and 52 then
    raise exception 'p_confirm_first: 1 to 52 weeks' using errcode = '22023'; end if;
  if exists (select 1 from kaibot.rule_experiment x where x.rule_id = r.id) then
    raise exception 'this rule already has a paper experiment' using errcode = '55000'; end if;
  insert into kaibot.rule_experiment (rule_id, owner, ends_on, confirm_first, idem)
  values (r.id, me, p_ends_on, p_confirm_first, p_idem) returning * into e;
  return jsonb_build_object('experiment', kaibot.rule_experiment_view(e), 'rule', kaibot.rule_view(r));
end $$;

revoke all on function public.kb_rule_start_experiment(bigint, date, int, text) from public, anon;
grant execute on function public.kb_rule_start_experiment(bigint, date, int, text) to authenticated;
