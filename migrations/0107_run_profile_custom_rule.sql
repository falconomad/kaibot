-- 0107: Custom's stocks, rule settings and daily loss cap are engine-read, and each saved Custom version queues a
-- replay that logs a trial (M38 B5 #1909, decision 31 G6, G7 and guardrail 6).
--
-- Status (applied or pending): docs/ops/migrations_pending.md.
-- After 0106 (it reads 0015's trial_registry, 0038's kaibot.is_helper, 0061's kaibot.is_owner and 0103's profile
-- tables; refused without them). Any time, also while the engine runs: the engine reads a run's profile from
-- #1909's code whatever these flags say. Merge and apply together with that code.
--
-- What it changes.
-- 1) `run_profile_field.live = true` for universe, universe_sectors, universe_exclude, rule, enter_top_pct,
--    exit_top_pct, atr_risk_pct, schedule, trend_exit, daily_loss_pct. `universe` offers sp500 and sectors only: "My
--    list" and "Picked" are not built, so a save with them is refused (22023) instead of being ignored;
--    universe_list_id and universe_symbols stay not live. Three help lines say what the engine does.
--    daily_loss_pct starts ON at the level's own daily stop (0.75, 1.5 or 3%), which the live book has had all along
--    (Product, 22 Dec; 0103 said "off"); switching it off is a net like the others (typed confirmation).
-- 2) New setting `test_on_past_prices` (Custom, on by default; the owner, 22 Dec 2026): whether a saved version is
--    tested on past prices. Not a safety net; it changes nothing in trading.
--    `kaibot.run_profile_trial`: one row per saved version of a Custom profile (a trigger on run_profile_version, and
--    the versions already saved): queued -> running -> done | could_not_run, or not_tested when the setting is off.
--    NOTHING reads this table to decide whether a run may start, continue or become the main run: a failed, missing
--    or skipped test never stops a Custom paper run. Not a rule test: outside the three-a-month budget of 0073.
-- 3) `public.kb_helper_profile_trial_next()` and `kb_helper_profile_trial_finish(...)` for the research runner's
--    helper (evaluation/profile_trials.py). Finish writes the trial row to kaibot.trial_registry: strategy
--    `custom_profile_<id>`, family `custom`, variant `config_replay` (never eligible for a gate verdict).
-- 4) For the owner: `public.kb_profile_trials(p_id)`, each version's state (not_tested, waiting, running, passed,
--    did_not_pass, could_not_run), and `public.kb_profile_test_now(p_id, p_version)`, which queues the test of a
--    version saved without one, once per version.
-- Additive: one table, one trigger, one settings row, five functions; no delete, drop or truncate. Changes no trading behaviour by
-- itself.
--
-- Check after applying (read-only):
--   select array_agg(key order by ord) from kaibot.run_profile_field where not live;
--   -- {universe_list_id,universe_symbols,net_failsafe_stops,net_watchdog,net_deadman,preopen_review}
--   select has_function_privilege('anon', 'public.kb_helper_profile_trial_next()', 'execute');      -- false
--   select has_function_privilege('authenticated', 'public.kb_profile_trials(bigint)', 'execute');  -- true

begin;

-- #1519 (audit 6 B6-3): refuses to run over a database that already has a later migration, so re-running this
-- file can never put back older function bodies (docs/ops/migrations_pending.md, "Never").
do $kb_level$
declare lvl integer;
begin
  if to_regprocedure('public.kb_schema_level()') is not null then
    execute 'select public.kb_schema_level()' into lvl;
    if lvl > 107 then
      raise exception '0107 is older than this database (schema level %): an applied migration is never run again (#1519)', lvl;
    end if;
  end if;
end
$kb_level$;

set local lock_timeout = '5s';  -- audit 8 O8-9 (#2040): the foreign key and the trigger lock kaibot.run_profile_version.
-- Behind a long reader every later read would queue: after 5 s the file fails, nothing changed; run it again

do $kb_need$
begin
  if to_regclass('kaibot.run_profile_field') is null or to_regclass('kaibot.trial_registry') is null
     or to_regprocedure('kaibot.is_helper()') is null then
    raise exception '0107 needs 0015, 0038 and 0103: apply 0103-0106 first';
  end if;
end
$kb_need$;

-- ---------- 1) what the engine reads ----------
update kaibot.run_profile_field set live = true
 where key in ('universe', 'universe_sectors', 'universe_exclude', 'rule', 'enter_top_pct', 'exit_top_pct',
               'atr_risk_pct', 'schedule', 'trend_exit', 'daily_loss_pct') and not live;
update kaibot.run_profile_field set options = array['sp500', 'sectors'],
       help = 'The S&P 500 as it is each day, or only chosen sectors of it.' where key = 'universe';
update kaibot.run_profile_field set label = 'Never hold',
       help = 'Stocks Kaibo never buys in this profile. One it already holds is sold at the rule''s next decision.'
 where key = 'universe_exclude';
update kaibot.run_profile_field
   set help = 'Stops new buys for the rest of the day after this loss; nothing is sold.',
       warning = 'Without it nothing stops buying on a bad day except the run end.',
       default_value = '{"conservative": 0.75, "balanced": 1.5, "aggressive": 3}', by_level = true
 where key = 'daily_loss_pct';

insert into kaibot.run_profile_field (key, ord, grp, label, help, warning, type, options, min, max, step, unit, off_ok,
                                      is_net, default_value, by_level, kinds, live, main_run_only) values
  ('test_on_past_prices', 28, 'algorithm', 'Test on past prices',
   'Plays these settings over past years on your Mac after you save. The result never stops you from starting or keeping the run.',
   null, 'bool', null, null, null, null, null, false, false, 'true', false, array['custom'], true, false)
on conflict (key) do nothing;

-- ---------- 2) one replay per saved Custom version, unless its owner turned the test off ----------
create table if not exists kaibot.run_profile_trial (
  id          bigint generated always as identity primary key,
  profile_id  bigint not null,
  version     int not null,
  state       text not null default 'queued'
              check (state in ('not_tested', 'queued', 'running', 'done', 'could_not_run')),
  outcome     text check (outcome in ('passed', 'did_not_pass')),
  attempts    int not null default 0,
  queued_at   timestamptz not null default now(),
  started_at  timestamptz,
  finished_at timestamptz,
  trial_id    text,
  result      jsonb,
  unique (profile_id, version),
  foreign key (profile_id, version) references kaibot.run_profile_version (profile_id, version),
  check ((state in ('done', 'could_not_run')) = (result is not null and trial_id is not null)),
  check ((state = 'done') = (outcome is not null))
);
create index if not exists run_profile_trial_queue on kaibot.run_profile_trial (queued_at) where state in ('queued', 'running');
alter table kaibot.run_profile_trial enable row level security;
revoke all on table kaibot.run_profile_trial from public, anon, authenticated, service_role;
grant select on table kaibot.run_profile_trial to service_role;  -- read only, as every table since 0090

-- the state a new version starts in: only an explicit `false` skips the test
create or replace function kaibot.run_profile_trial_first(p_settings jsonb) returns text
language sql immutable security definer set search_path = '' as $$
  select case when p_settings->'test_on_past_prices' = 'false'::jsonb then 'not_tested' else 'queued' end
$$;
revoke all on function kaibot.run_profile_trial_first(jsonb) from public, anon, authenticated, service_role;

create or replace function kaibot.run_profile_trial_queue() returns trigger
language plpgsql security definer set search_path = '' as $$
begin
  if exists (select 1 from kaibot.run_profile p where p.id = new.profile_id and p.kind = 'custom') then
    insert into kaibot.run_profile_trial (profile_id, version, state)
      values (new.profile_id, new.version, kaibot.run_profile_trial_first(new.settings))
    on conflict (profile_id, version) do nothing;
  end if;
  return new;
end $$;
revoke all on function kaibot.run_profile_trial_queue() from public, anon, authenticated, service_role;
create or replace trigger run_profile_version_trial after insert on kaibot.run_profile_version
  for each row execute function kaibot.run_profile_trial_queue();

insert into kaibot.run_profile_trial (profile_id, version, state)
  select v.profile_id, v.version, kaibot.run_profile_trial_first(v.settings) from kaibot.run_profile_version v
    join kaibot.run_profile p on p.id = v.profile_id and p.kind = 'custom'
on conflict (profile_id, version) do nothing;

-- ---------- 3) the research runner (helper only) ----------
create or replace function public.kb_helper_profile_trial_next() returns jsonb
language plpgsql volatile security definer set search_path = '' as $$
declare
  t kaibot.run_profile_trial;
  v kaibot.run_profile_version;
  p kaibot.run_profile;
begin
  if not kaibot.is_helper() then raise exception 'not authorised' using errcode = '42501'; end if;
  select * into t from kaibot.run_profile_trial q
   where q.state = 'queued' or (q.state = 'running' and q.started_at < now() - interval '6 hours')
   order by q.queued_at, q.id limit 1 for update skip locked;
  if t.id is null then return null; end if;
  update kaibot.run_profile_trial set state = 'running', started_at = now(), attempts = attempts + 1
   where id = t.id returning * into t;
  select * into p from kaibot.run_profile where id = t.profile_id;
  select * into v from kaibot.run_profile_version where profile_id = t.profile_id and version = t.version;
  return jsonb_build_object('id', t.id, 'attempt', t.attempts, 'profile_id', p.id, 'kind', p.kind,
    'version', v.version, 'settings', v.settings, 'effective', kaibot.run_profile_effective(p.kind, v.settings),
    'nets_off', to_jsonb(v.nets_off), 'saved_at', v.created_at);
end $$;

create or replace function public.kb_helper_profile_trial_finish(p_id bigint, p_state text, p_result jsonb,
                                                                 p_trial jsonb) returns jsonb
language plpgsql volatile security definer set search_path = '' as $$
declare
  t kaibot.run_profile_trial;
  v_name text;
  v_n int;
  v_have text;
begin
  if not kaibot.is_helper() then raise exception 'not authorised' using errcode = '42501'; end if;
  if p_state is null or p_state not in ('done', 'could_not_run') then
    raise exception 'p_state: done or could_not_run' using errcode = '22023';
  end if;
  select * into t from kaibot.run_profile_trial q where q.id = p_id for update;
  if t.id is null then raise exception 'no such replay' using errcode = 'P0002'; end if;
  if t.state <> 'running' then
    raise exception 'the replay is %, not running', t.state using errcode = '55000';
  end if;
  if p_result is null or jsonb_typeof(p_result) <> 'object' or length(p_result::text) > 65536 then
    raise exception 'p_result must be a json object of at most 64 kB' using errcode = '22023';
  end if;
  -- decision 31 guardrail 6: a Custom result never reads as a pass
  if p_result->>'label' is distinct from 'Custom paper run: not tested' or p_result ? 'verdict' then
    raise exception 'p_result: labelled "Custom paper run: not tested", never a verdict' using errcode = '22023';
  end if;
  if (p_state = 'done') <> coalesce(p_result->>'outcome' in ('passed', 'did_not_pass'), false) then
    raise exception 'p_result.outcome: passed or did_not_pass for a test that ran, none otherwise' using errcode = '22023';
  end if;
  v_name := 'custom_profile_' || t.profile_id;
  if p_trial is null or jsonb_typeof(p_trial) <> 'object' or jsonb_typeof(p_trial->'row') is distinct from 'object'
     or p_trial->>'trial_id' is distinct from v_name || '_v' || t.version
     or p_trial->>'strategy' is distinct from v_name or p_trial->'row'->>'strategy' is distinct from v_name
     or p_trial->'row'->>'family' is distinct from 'custom'
     or p_trial->'row'->>'variant' is distinct from 'config_replay'
     or jsonb_typeof(p_trial->'n_trials') is distinct from 'number' then
    raise exception 'p_trial is not this version''s row (family custom, variant config_replay)' using errcode = '22023';
  end if;
  v_n := (p_trial->>'n_trials')::int;
  if v_n not in (0, 1) or (p_state = 'done' and v_n <> 1)
     or (p_trial->'row'->>'n_trials')::int is distinct from v_n then
    raise exception 'p_trial.n_trials: 1 for a replay that ran, 0 or 1 for one that could not' using errcode = '22023';
  end if;
  insert into kaibot.trial_registry (trial_id, ts, strategy, n_trials, "row")
  values (p_trial->>'trial_id', nullif(p_trial->>'ts', '')::timestamptz, v_name, v_n, p_trial->'row')
  on conflict (trial_id) do nothing;
  select tr.strategy into v_have from kaibot.trial_registry tr where tr.trial_id = p_trial->>'trial_id';
  if v_have is distinct from v_name then
    raise exception 'the trial id belongs to another row' using errcode = '22023';
  end if;
  update kaibot.run_profile_trial set state = p_state, finished_at = now(), trial_id = p_trial->>'trial_id',
    result = p_result, outcome = p_result->>'outcome' where id = t.id returning * into t;
  return jsonb_build_object('id', t.id, 'state', t.state, 'outcome', t.outcome, 'trial_id', t.trial_id);
end $$;

-- ---------- 4) the owner reads ----------
create or replace function public.kb_profile_trials(p_id bigint) returns jsonb
language plpgsql stable security definer set search_path = '' as $$
begin
  if not kaibot.is_owner() then raise exception 'not authorised' using errcode = '42501'; end if;
  perform kaibot.run_profile_owned(p_id);
  return coalesce((select jsonb_agg(jsonb_build_object('version', t.version,
             'state', case t.state when 'queued' then 'waiting' when 'done' then t.outcome else t.state end,
             'queued_at', t.queued_at, 'finished_at', t.finished_at, 'trial_id', t.trial_id, 'result', t.result)
             order by t.version desc) from kaibot.run_profile_trial t where t.profile_id = p_id), '[]'::jsonb);
end $$;

-- "Test it now": the test of a version saved without one, once per version (a version already queued or tested: 55000)
create or replace function public.kb_profile_test_now(p_id bigint, p_version integer) returns jsonb
language plpgsql volatile security definer set search_path = '' as $$
declare t kaibot.run_profile_trial;
begin
  if not kaibot.is_owner() then raise exception 'not authorised' using errcode = '42501'; end if;
  perform kaibot.run_profile_owned(p_id);
  select * into t from kaibot.run_profile_trial q where q.profile_id = p_id and q.version = p_version for update;
  if t.id is null then raise exception 'no such Custom version' using errcode = 'P0002'; end if;
  if t.state <> 'not_tested' then
    raise exception 'this version was already sent to its test' using errcode = '55000', hint = 'version';
  end if;
  update kaibot.run_profile_trial set state = 'queued', queued_at = now() where id = t.id;
  return jsonb_build_object('version', p_version, 'state', 'waiting');
end $$;

revoke all on function public.kb_profile_test_now(bigint, integer) from public, anon;
grant execute on function public.kb_profile_test_now(bigint, integer) to authenticated;
revoke all on function public.kb_helper_profile_trial_next() from public, anon;
revoke all on function public.kb_helper_profile_trial_finish(bigint, text, jsonb, jsonb) from public, anon;
revoke all on function public.kb_profile_trials(bigint) from public, anon;
grant execute on function public.kb_helper_profile_trial_next() to authenticated;
grant execute on function public.kb_helper_profile_trial_finish(bigint, text, jsonb, jsonb) to authenticated;
grant execute on function public.kb_profile_trials(bigint) to authenticated;

commit;
