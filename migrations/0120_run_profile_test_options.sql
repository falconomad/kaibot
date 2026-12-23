-- 0120: how a Custom version is tested on past prices, and a message when a run trades (one builder; the owner,
-- 23 Dec 2026; decision 31's amendment of that day; docs/prereg/addenda/custom_profile_runs.md, Amendment 9).
--
-- Status (applied or pending): docs/ops/migrations_pending.md.
-- After 0117 and 0108 (refused without them), and after 0118 and 0119 in number: a lower number is refused once this one
-- is recorded. **Release first**, then this file: the side runs of older code refuse a profile that sets one of these.
--
-- What it changes.
-- 1) `run_profile_field`: five settings for Custom. test_years, test_costs, test_pot and test_nearby are read by the test
--    on past prices only (evaluation/profile_trials.py); notify_trades by part 3 only. No session, order or stop reads
--    any of them. The defaults are the test as it was and no message, so no saved profile changes. None is a net.
-- 2) `kb_helper_profile_trial_finish` (0107's body, same signature) also takes `p_trial.more`: one trial row for each of
--    at most four slightly different settings. `kb_profile_trials` (0107's body) also answers `looks`: how many
--    configurations of this profile had been tried when the version's test ended.
-- 3) notify_trades: `kaibot.notify_trades_due`, called by `kaibot.notify_tick` (0074's body plus that call, in its own
--    exception block). One notification per session of a run that bought or sold something, naming the stocks: for the
--    main run when 0074's summary of the send is written; for a side run when its session is recorded, called simulated.
--    The version in force at that session's open decides. The main run's message goes only to phones with "Each order"
--    off (the others get every order already) and carries the summary's tag, so it takes the summary's place on the
--    phone. No device: nothing is sent. It holds tickers and the profile's name, no key and no amount.
-- No table is changed, no row deleted by applying it (the two `delete` lines are 0074's housekeeping inside notify_tick).
-- Outside 09:30-16:00 ET (it replaces the notifier's minute function).
--
-- Check after applying (read-only):
--   select key, default_value from kaibot.run_profile_field where ord between 80 and 84 order by ord;       -- five rows
--   select kaibot.notify_trades_due();                                                    -- 0 while no profile sets it
--   select has_function_privilege('authenticated', 'kaibot.notify_trades_due(timestamptz)', 'execute');         -- false

begin;

-- #1519 (audit 6 B6-3): refuses to run over a database that already has a later migration, so re-running this
-- file can never put back older function bodies (docs/ops/migrations_pending.md, "Never").
do $kb_level$
declare lvl integer;
begin
  if to_regprocedure('public.kb_schema_level()') is not null then
    execute 'select public.kb_schema_level()' into lvl;
    if lvl > 120 then
      raise exception '0120 is older than this database (schema level %): an applied migration is never run again (#1519)', lvl;
    end if;
  end if;
end
$kb_level$;

set local lock_timeout = '5s';

do $kb_need$
begin
  if not exists (select 1 from kaibot.run_profile_field where key = 'market_come_back')
     or to_regclass('kaibot.side_run_ledger') is null or to_regclass('kaibot.notify_order') is null then
    raise exception '0120 needs 0074, 0108 and 0117: apply them first';
  end if;
end
$kb_need$;

-- ---------- 1) the settings ----------
insert into kaibot.run_profile_field (key, ord, grp, label, help, warning, type, options, min, max, step, unit, off_ok,
                                      is_net, default_value, by_level, kinds, live, main_run_only) values
  ('test_years', 80, 'algorithm', 'How far back',
   'Longer shows more good and bad times. The test ends with 2024: later prices are kept aside.', null,
   'enum', array['2', '5', 'all'], null, null, null, null, false, false, '"all"', false, array['custom'], true, false),
  ('test_costs', 81, 'algorithm', 'Trading costs in the test',
   'Low is half of normal, high is twice normal. Only the test uses it.', null,
   'enum', array['low', 'normal', 'high'], null, null, null, null, false, false, '"normal"', false, array['custom'],
   true, false),
  ('test_pot', 82, 'algorithm', 'Pot to start with', 'Pretend money for the test, in dollars.', null,
   'number', null, 1000, 1000000, 1000, null, false, false, '100000', false, array['custom'], true, false),
  ('test_nearby', 83, 'algorithm', 'Also test nearby numbers',
   'Tries up to four slightly different settings, to see if the result was luck.', null,
   'bool', null, null, null, null, null, false, false, 'false', false, array['custom'], true, false),
  ('notify_trades', 84, 'nets', 'Tell me when it trades',
   'A message on your phone that names each buy and sale of the day. Needs notifications switched on in Settings.', null,
   'bool', null, null, null, null, null, false, false, 'false', false, array['custom'], true, false)
on conflict (key) do nothing;

-- ---------- 2) the test's rows and answer ----------
create or replace function public.kb_helper_profile_trial_finish(p_id bigint, p_state text, p_result jsonb,
                                                                 p_trial jsonb) returns jsonb
language plpgsql volatile security definer set search_path = '' as $$
declare
  t kaibot.run_profile_trial;
  v_name text;
  v_n int;
  v_have text;
  x jsonb;
  k int := 0;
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
  -- the slightly different settings (test_nearby): at most four more rows, each its own trial, only next to a finished test
  if p_trial ? 'more' then
    if p_state <> 'done' or jsonb_typeof(p_trial->'more') <> 'array' or jsonb_array_length(p_trial->'more') > 4 then
      raise exception 'p_trial.more: at most four rows, with a test that ran' using errcode = '22023';
    end if;
    for x in select e from jsonb_array_elements(p_trial->'more') e loop
      k := k + 1;
      if x->>'trial_id' is distinct from v_name || '_v' || t.version || '_near' || k
         or x->>'strategy' is distinct from v_name or x->'row'->>'strategy' is distinct from v_name
         or x->'row'->>'family' is distinct from 'custom' or x->'row'->>'variant' is distinct from 'config_replay'
         or x->'n_trials' is distinct from '1'::jsonb or x->'row'->'n_trials' is distinct from '1'::jsonb then
        raise exception 'p_trial.more is not this version''s rows (family custom, variant config_replay)'
          using errcode = '22023';
      end if;
      insert into kaibot.trial_registry (trial_id, ts, strategy, n_trials, "row")
      values (x->>'trial_id', nullif(x->>'ts', '')::timestamptz, v_name, 1, x->'row')
      on conflict (trial_id) do nothing;
    end loop;
  end if;
  update kaibot.run_profile_trial set state = p_state, finished_at = now(), trial_id = p_trial->>'trial_id',
    result = p_result, outcome = p_result->>'outcome' where id = t.id returning * into t;
  return jsonb_build_object('id', t.id, 'state', t.state, 'outcome', t.outcome, 'trial_id', t.trial_id);
end $$;

create or replace function public.kb_profile_trials(p_id bigint) returns jsonb
language plpgsql stable security definer set search_path = '' as $$
begin
  if not kaibot.is_owner() then raise exception 'not authorised' using errcode = '42501'; end if;
  perform kaibot.run_profile_owned(p_id);
  return coalesce((select jsonb_agg(jsonb_build_object('version', t.version,
             'state', case t.state when 'queued' then 'waiting' when 'done' then t.outcome else t.state end,
             'queued_at', t.queued_at, 'finished_at', t.finished_at, 'trial_id', t.trial_id, 'result', t.result)
             || jsonb_build_object('looks', case when t.finished_at is not null then (select coalesce(sum(r.n_trials), 0)
                        from kaibot.trial_registry r where r.strategy = 'custom_profile_' || t.profile_id
                          and r.logged_at <= t.finished_at) end)
             order by t.version desc) from kaibot.run_profile_trial t where t.profile_id = p_id), '[]'::jsonb);
end $$;

-- ---------- 3) a message when a run trades ----------
-- the profile's version in force at the session's open asks for it (Custom only)
create or replace function kaibot.notify_trades_on(p_profile bigint, p_session date) returns boolean
language sql stable security definer set search_path = '' as $$
  select exists (select 1 from kaibot.run_profile p where p.id = p_profile and p.kind = 'custom')
     and coalesce((select v.settings->'notify_trades' = 'true'::jsonb from kaibot.side_run_version_at(p_profile,
                     (p_session + time '09:30') at time zone 'America/New_York') v), false)
$$;

-- one message per key, once; to every active phone of the owner, or (p_without) only those with that kind switched off.
-- Quiet hours hold it as in kaibot.notify_emit (0074)
create or replace function kaibot.notify_trades_emit(p_key text, p_who text, p_session date, p_bought text[],
                                                     p_sold text[], p_url text, p_tag text, p_without text,
                                                     p_now timestamptz) returns boolean
language plpgsql security definer set search_path = '' as $$
declare
  t timestamptz := p_now;
  dry boolean := coalesce((select c.dry_run from kaibot.notify_config c), false);
  nb int := coalesce(cardinality(p_bought), 0);
  ns int := coalesce(cardinality(p_sold), 0);
  mid bigint;
begin
  insert into kaibot.notify_message (key, category, title, body, url, tag, created_at, expires_at, dry_run)
    values (p_key, 'summary',
            kaibot.notify_clip(p_who || ': ' || concat_ws(', ', case when nb > 0 then nb || ' bought' end,
                                                         case when ns > 0 then ns || ' sold' end), 120),
            kaibot.notify_clip(concat_ws(' ', kaibot.notify_day(p_session) || '.',
                                         case when nb > 0 then 'Bought ' || kaibot.notify_names(p_bought, 20) || '.' end,
                                         case when ns > 0 then 'Sold ' || kaibot.notify_names(p_sold, 20) || '.' end), 300),
            p_url, p_tag, t, t + interval '1 day', dry)
    on conflict (key) do nothing returning id into mid;
  if mid is null then
    return false;
  end if;
  insert into kaibot.notify_delivery (message_id, device_id, status, not_before)
  select mid, d.id, case when dry then 'dry_run' else 'pending' end,
         case when d.quiet_from is null or d.quiet_until is null or d.quiet_from = d.quiet_until then t
              when (d.quiet_from < d.quiet_until and l.lt >= d.quiet_from and l.lt < d.quiet_until)
                or (d.quiet_from > d.quiet_until and (l.lt >= d.quiet_from or l.lt < d.quiet_until))
                then (l.ld + case when l.lt < d.quiet_until then 0 else 1 end + d.quiet_until) at time zone d.tz
              else t end
    from kaibot.notify_device d
    cross join lateral (select (t at time zone d.tz)::time as lt, (t at time zone d.tz)::date as ld) l
   where d.active and d.user_id in (select o.user_id from kaibot.owner o)
     and (p_without is null or not (p_without = any (d.categories)));
  return true;
end $$;

create or replace function kaibot.notify_trades_due(p_now timestamptz default null) returns int
language plpgsql security definer set search_path = '' as $$
declare
  t timestamptz := coalesce(p_now, now());
  s record;
  n int := 0;
begin
  -- the main run: once 0074's summary of the send is written. A last-resort stop's sale has its own safety message
  for s in select x.strategy, x.session, r.id as run_id, p.id as profile_id, p.name,
                  array_agg(x.symbol order by x.symbol) filter (where x.side = 'buy') as bought,
                  array_agg(x.symbol order by x.symbol) filter (where x.side = 'sell') as sold
             from kaibot.notify_order x
             join kaibot.notify_message m on m.key = 'summary:' || x.strategy || ':' || x.session
                                         and m.created_at > t - interval '1 day'
             join kaibot.run r on r.id = x.run_id
             join kaibot.run_profile p on p.id = r.profile_id
            where x.filled > 0 and x.purpose is distinct from 'stop'
            group by x.strategy, x.session, r.id, p.id, p.name loop
    continue when not kaibot.notify_trades_on(s.profile_id, s.session);
    if kaibot.notify_trades_emit('trades:run:' || s.run_id || ':' || s.strategy || ':' || s.session,
         '“' || kaibot.notify_clip(s.name, 40) || '”', s.session, s.bought, s.sold, '/activity', 'summary-' || s.session,
         'order', t) then
      n := n + 1;
    end if;
  end loop;

  -- the side runs: once the evening job has recorded the session
  for s in select d.side_run_id, d.session, r.profile_id, p.name,
                  array_agg(distinct l.symbol order by l.symbol) filter (where l.side = 'buy') as bought,
                  array_agg(distinct l.symbol order by l.symbol) filter (where l.side = 'sell') as sold
             from kaibot.side_run_day d
             join kaibot.side_run r on r.id = d.side_run_id and r.owner in (select o.user_id from kaibot.owner o)
             join kaibot.run_profile p on p.id = r.profile_id
             join kaibot.side_run_ledger l on l.side_run_id = d.side_run_id and l.session = d.session and l.kind = 'fill'
            where d.recorded_at > t - interval '1 day'
            group by d.side_run_id, d.session, r.profile_id, p.name loop
    continue when not kaibot.notify_trades_on(s.profile_id, s.session);
    if kaibot.notify_trades_emit('trades:side:' || s.side_run_id || ':' || s.session,
         'Simulated side run “' || kaibot.notify_clip(s.name, 40) || '”', s.session, s.bought, s.sold,
         '/side/' || s.side_run_id, 'side-' || s.side_run_id || '-' || s.session, null, t) then
      n := n + 1;
    end if;
  end loop;
  return n;
end $$;

revoke all on function kaibot.notify_trades_on(bigint, date), kaibot.notify_trades_due(timestamptz),
  kaibot.notify_trades_emit(text, text, date, text[], text[], text, text, text, timestamptz)
  from public, anon, authenticated, service_role;

-- 0074's minute function plus the call above
create or replace function kaibot.notify_tick(p_now timestamptz default null) returns jsonb
language plpgsql security definer set search_path = '' as $$
declare
  t timestamptz := coalesce(p_now, now());
  r record;
  said text;
  handled int := 0;
  failed int := 0;
  due int := 0;
  poked boolean := false;
begin
  for r in select b.id, b.event_id from kaibot.notify_outbox b where b.done_at is null order by b.id limit 500
           for update skip locked loop
    begin
      said := kaibot.notify_handle(r.event_id, t);
      update kaibot.notify_outbox set done_at = t, error = null where id = r.id;
      handled := handled + 1;
    exception when others then
      get stacked diagnostics said = message_text;
      update kaibot.notify_outbox set done_at = t, error = left(said, 500) where id = r.id;
      raise warning 'kaibot.notify_tick: outbox row % (event %) failed: %', r.id, r.event_id, said;
      failed := failed + 1;
    end;
  end loop;
  begin
    due := kaibot.notify_due(t);
  exception when others then
    get stacked diagnostics said = message_text;
    raise warning 'kaibot.notify_tick: notify_due failed: %', said;
  end;
  begin
    due := due + kaibot.notify_trades_due(t);
  exception when others then
    get stacked diagnostics said = message_text;
    raise warning 'kaibot.notify_tick: notify_trades_due failed: %', said;
  end;
  -- housekeeping: two weeks of outbox, ninety days of notifications
  delete from kaibot.notify_outbox where done_at < t - interval '14 days';
  delete from kaibot.notify_message where created_at < t - interval '90 days';
  if exists (select 1 from kaibot.notify_delivery dl where dl.status = 'pending' and dl.not_before <= t) then
    poked := kaibot.notify_poke(t) is not null;
  end if;
  return jsonb_build_object('outbox', handled, 'failed', failed, 'due', due, 'poked', poked);
end $$;

commit;
