-- 0108: side runs (M38 B6 #1910, decision 31 G2): a profile played each evening with SimBroker, next to the main run.
--
-- Status (applied or pending): docs/ops/migrations_pending.md.
-- After 0103 (kaibot.run_profile, its helpers and kb_new_run) and 0107 (number order). Reads 0015's
-- kaibot.trial_registry, 0038 / 0061's kaibot.is_helper and kaibot.is_owner. Any time, also while the engine runs: the
-- engine reads none of these tables and calls none of these functions, and no side run is a row of kaibot.run.
--
-- A side run is SIMULATED: nothing of it is sent to Alpaca. The research runner's evening job
-- (src/kaibot/evaluation/side_runs.py) plays one session after the other through the one decision core on SimBroker.
--
-- What it adds.
-- 1) kaibot.side_run (one row per side run: owner, profile, pot, status, the open book between two sessions),
--    kaibot.side_run_day and kaibot.side_run_ledger (append-only: a session is recorded once and never revised),
--    kaibot.side_run_runner (one row: when the evening job last asked for work).
-- 2) Owner only (SECURITY DEFINER, empty search_path, authenticated): kb_side_run_start, kb_side_run_stop,
--    kb_side_run_list, kb_side_run_results, kb_side_run_promote. Promote calls 0103's kb_new_run with the run's
--    profile and pot (it sells the main book, as today) and needs p_confirm = 'replace main run'.
-- 3) Helper only: kb_helper_side_runs (the active side runs with their profile versions), kb_helper_side_run_record
--    (one session, once, in order), kb_helper_side_run_note (why a run waits).
-- 4) kb_profile_capabilities: 0103's body plus `side_runs`: true only when the evening job asked for work in the last
--    7 days. Until that job is allowed on the Mac (its own pull request) it is false, and kb_side_run_start refuses.
-- 5) A profile with an active side run cannot be archived (55000), as with a main run.
--
-- The market filter: a side run without it neither starts nor records a session before the trial registry holds the
-- pre-registered replay's row `trend_momentum~nofilter` (docs/prereg/addenda/trend_momentum_nofilter_profile.md
-- section 3: a fresh engine + SimBroker run on the point-in-time universe, logged on or after 22 Dec 2026).
-- A Custom profile is exempt: no test on past prices ever blocks a Custom paper run (the owner, 22 Dec 2026).
--
-- Additive: new tables and functions, one trigger, one `create or replace`. No row is changed, dropped or deleted.
-- Changes no trading behaviour.
--
-- Check after applying (read-only):
--   select count(*) from kaibot.side_run;                                                                    -- 0
--   select kaibot.side_runs_live();                                                                          -- false
--   select has_function_privilege('anon', 'public.kb_side_run_start(bigint, numeric, text)', 'execute');      -- false
--   select has_function_privilege('service_role', 'public.kb_helper_side_runs()', 'execute');                 -- false

begin;

-- #1519 (audit 6 B6-3): refuses to run over a database that already has a later migration, so re-running this
-- file can never put back older function bodies (docs/ops/migrations_pending.md, "Never").
do $kb_level$
declare lvl integer;
begin
  if to_regprocedure('public.kb_schema_level()') is not null then
    execute 'select public.kb_schema_level()' into lvl;
    if lvl > 108 then
      raise exception '0108 is older than this database (schema level %): an applied migration is never run again (#1519)', lvl;
    end if;
  end if;
end
$kb_level$;

set local lock_timeout = '5s';  -- audit 8 O8-9 (#2040): the foreign keys and the trigger lock kaibot.run_profile.
-- Behind a long reader every later read would queue: after 5 s the file fails, nothing changed; run it again

do $kb_need$
begin
  if to_regclass('kaibot.run_profile') is null then
    raise exception '0108 needs 0103 (kaibot.run_profile): apply 0103 first';
  end if;
end
$kb_need$;

-- ---------- 1) tables ----------
create table if not exists kaibot.side_run (
  id              bigint generated always as identity primary key,
  owner           uuid references auth.users(id) on delete set null,  -- null: the account is gone; nobody's
  profile_id      bigint not null references kaibot.run_profile(id),
  started_version int not null check (started_version >= 1),
  amount_usd      numeric not null check (amount_usd between 1000 and 100000),
  idem            text not null unique,
  status          text not null default 'active' check (status in ('active', 'stopped', 'ended', 'promoted')),
  created_at      timestamptz not null default clock_timestamp(),
  finished_at     timestamptz,
  end_reason      text,
  last_session    date,
  state           jsonb check (state is null or jsonb_typeof(state) = 'object'),
  note            text,
  note_at         timestamptz
);
create index if not exists side_run_owner on kaibot.side_run (owner, id desc);
create index if not exists side_run_profile on kaibot.side_run (profile_id);

create table if not exists kaibot.side_run_day (
  side_run_id     bigint not null references kaibot.side_run(id),
  session         date not null,
  profile_version int not null,
  start_equity    numeric not null,
  close_equity    numeric not null check (close_equity > 0),
  cash            numeric not null,
  exposure        numeric not null,
  costs           numeric not null,
  positions       jsonb not null check (jsonb_typeof(positions) = 'array'),
  recorded_at     timestamptz not null default clock_timestamp(),
  primary key (side_run_id, session)
);

create table if not exists kaibot.side_run_ledger (
  side_run_id bigint not null,
  session     date not null,
  seq         int not null,
  kind        text not null check (kind in ('fill', 'dividend', 'split', 'symbol_change')),
  symbol      text not null check (length(symbol) between 1 and 40),
  side        text check (side in ('buy', 'sell')),
  qty         numeric,
  price       numeric,
  fees        numeric,
  amount_usd  numeric,
  pnl_usd     numeric,
  reason      text,
  primary key (side_run_id, session, seq),
  foreign key (side_run_id, session) references kaibot.side_run_day(side_run_id, session)
);

create table if not exists kaibot.side_run_runner (
  id        int primary key default 1 check (id = 1),
  last_seen timestamptz not null
);

alter table kaibot.side_run enable row level security;
alter table kaibot.side_run_day enable row level security;
alter table kaibot.side_run_ledger enable row level security;
alter table kaibot.side_run_runner enable row level security;
revoke all on table kaibot.side_run from public, anon, authenticated, service_role;
grant select on table kaibot.side_run to service_role;  -- read only, as every table (0090)
revoke all on table kaibot.side_run_day from public, anon, authenticated, service_role;
grant select on table kaibot.side_run_day to service_role;  -- read only, as every table (0090)
revoke all on table kaibot.side_run_ledger from public, anon, authenticated, service_role;
grant select on table kaibot.side_run_ledger to service_role;  -- read only, as every table (0090)
revoke all on table kaibot.side_run_runner from public, anon, authenticated, service_role;
grant select on table kaibot.side_run_runner to service_role;  -- read only, as every table (0090)

create or replace function kaibot.side_run_forbid() returns trigger
language plpgsql security definer set search_path = '' as $$
begin
  raise exception '% is append-only (a side run''s recorded session is never revised)', tg_table_name
    using errcode = '42501';
end $$;
drop trigger if exists side_run_day_append_only on kaibot.side_run_day;
create trigger side_run_day_append_only before update or delete on kaibot.side_run_day
  for each row execute function kaibot.side_run_forbid();
drop trigger if exists side_run_ledger_append_only on kaibot.side_run_ledger;
create trigger side_run_ledger_append_only before update or delete on kaibot.side_run_ledger
  for each row execute function kaibot.side_run_forbid();

create or replace function kaibot.side_run_keeps_profile() returns trigger
language plpgsql security definer set search_path = '' as $$
begin
  if new.archived_at is not null and old.archived_at is null
     and exists (select 1 from kaibot.side_run s where s.profile_id = new.id and s.status = 'active') then
    raise exception 'a side run uses this profile: stop it first' using errcode = '55000';
  end if;
  return new;
end $$;
drop trigger if exists run_profile_side_run on kaibot.run_profile;
create trigger run_profile_side_run before update on kaibot.run_profile
  for each row execute function kaibot.side_run_keeps_profile();

-- ---------- helpers (internal: no API role may call them) ----------
create or replace function kaibot.side_runs_live() returns boolean
language sql stable security definer set search_path = '' as $$
  select exists (select 1 from kaibot.side_run_runner r where r.last_seen > now() - interval '7 days');
$$;

-- the trial the no-filter addendum asks for: the rule's own neighbour, engine + SimBroker, point-in-time universe,
-- the base fill (the row that counts), run on or after the addendum's day
create or replace function kaibot.side_run_nofilter_trial() returns boolean
language sql stable security definer set search_path = '' as $$
  select exists (select 1 from kaibot.trial_registry t
    where t.strategy = 'trend_momentum' and t.n_trials >= 1 and t.ts >= timestamptz '2026-12-22 00:00:00+00'
      and t."row"->'params'->>'spec' = 'trend_momentum~nofilter'
      and t."row"->>'variant' = 'engine_simbroker' and t."row"->>'universe_mode' = 'pit');
$$;

create or replace function kaibot.side_run_filter_off(p_kind text, p_settings jsonb) returns boolean
language sql stable security definer set search_path = '' as $$
  select coalesce(kaibot.run_profile_effective(p_kind, p_settings)->'market_filter' = 'false'::jsonb, false);
$$;

create or replace function kaibot.side_run_version_at(p_profile bigint, p_at timestamptz)
returns kaibot.run_profile_version
language sql stable security definer set search_path = '' as $$
  select * from kaibot.run_profile_version v where v.profile_id = p_profile and v.created_at <= p_at
   order by v.version desc limit 1;
$$;

create or replace function kaibot.side_run_json(p_id bigint) returns jsonb
language plpgsql stable security definer set search_path = '' as $$
declare
  s kaibot.side_run;
  p kaibot.run_profile;
  v kaibot.run_profile_version;
  d kaibot.side_run_day;
  eff jsonb;
begin
  select * into s from kaibot.side_run where id = p_id;
  select * into p from kaibot.run_profile where id = s.profile_id;
  v := kaibot.run_profile_latest(p.id);
  eff := kaibot.run_profile_effective(p.kind, v.settings);
  select * into d from kaibot.side_run_day x where x.side_run_id = s.id order by x.session desc limit 1;
  return jsonb_build_object(
    'id', s.id, 'role', 'side', 'simulated', true, 'label', 'Side run: simulated, not sent to Alpaca',
    'status', s.status, 'end_reason', s.end_reason, 'amount_usd', s.amount_usd,
    'created_at', s.created_at, 'finished_at', s.finished_at,
    'profile', jsonb_build_object('id', p.id, 'kind', p.kind, 'name', p.name, 'started_version', s.started_version,
                                  'current_version', v.version),
    'level', eff->'level', 'nets_off', to_jsonb(v.nets_off),
    'market_filter_off', kaibot.side_run_filter_off(p.kind, v.settings),
    'not_tested', p.kind = 'custom',
    'last_session', s.last_session, 'equity', d.close_equity,
    'day_change_pct', case when d.start_equity > 0 then round((d.close_equity / d.start_equity - 1) * 100, 4) end,
    'total_change_pct', case when d.close_equity is not null
                             then round((d.close_equity / s.amount_usd - 1) * 100, 4) end,
    'positions', coalesce(jsonb_array_length(d.positions), 0),
    'note', s.note, 'note_at', s.note_at);
end $$;

create or replace function kaibot.side_run_owned(p_id bigint) returns kaibot.side_run
language plpgsql volatile security definer set search_path = '' as $$
declare s kaibot.side_run;
begin
  select * into s from kaibot.side_run where id = p_id and owner = (select auth.uid()) for update;
  if s.id is null then raise exception 'no such side run' using errcode = 'P0002'; end if;
  return s;
end $$;

revoke all on function kaibot.side_run_forbid(), kaibot.side_run_keeps_profile(), kaibot.side_runs_live(),
  kaibot.side_run_nofilter_trial(), kaibot.side_run_filter_off(text, jsonb),
  kaibot.side_run_version_at(bigint, timestamptz), kaibot.side_run_json(bigint), kaibot.side_run_owned(bigint)
  from public, anon, authenticated, service_role;

-- ---------- 2) the dashboard's functions (owner only) ----------
create or replace function public.kb_side_run_start(p_profile bigint, p_amount numeric, p_idem text) returns jsonb
language plpgsql volatile security definer set search_path = '' as $$
declare
  p kaibot.run_profile;
  v kaibot.run_profile_version;
  s kaibot.side_run;
begin
  if not kaibot.is_owner() then raise exception 'not authorised' using errcode = '42501'; end if;
  if p_amount is null or p_amount < 1000 or p_amount > 100000 then
    raise exception 'amount must be $1,000-$100,000' using errcode = '22023', hint = 'amount';
  end if;
  if p_idem is null or length(p_idem) < 8 then raise exception 'idempotency key required'; end if;
  perform pg_advisory_xact_lock(hashtext('kaibot.side_run'));
  select * into s from kaibot.side_run where idem = p_idem;
  if s.id is not null then
    if s.owner is distinct from (select auth.uid()) then
      raise exception 'idempotency key already used' using errcode = '23505';
    end if;
    return kaibot.side_run_json(s.id);
  end if;
  p := kaibot.run_profile_owned(p_profile);
  if p.kind is null then raise exception 'no such profile' using errcode = 'P0002'; end if;  -- never past the gate below
  v := kaibot.run_profile_latest(p.id);
  if not kaibot.side_runs_live() then
    raise exception 'side runs are not available yet: the evening job has not run' using errcode = '55000',
      hint = 'side_runs';
  end if;
  if coalesce(p.kind, '') <> 'custom' and kaibot.side_run_filter_off(p.kind, v.settings)
     and not kaibot.side_run_nofilter_trial() then
    raise exception 'a side run without the market filter waits for its test (trend_momentum~nofilter)'
      using errcode = '55000', hint = 'market_filter';
  end if;
  if exists (select 1 from kaibot.side_run x where x.profile_id = p.id and x.status = 'active') then
    raise exception 'this profile already has a side run' using errcode = '55000', hint = 'profile';
  end if;
  if (select count(*) from kaibot.side_run x where x.owner = p.owner and x.status = 'active') >= 5 then
    raise exception 'at most 5 side runs at once' using errcode = '54000';
  end if;
  insert into kaibot.side_run (owner, profile_id, started_version, amount_usd, idem)
    values (p.owner, p.id, v.version, p_amount, p_idem) returning * into s;
  insert into kaibot.run_profile_event (profile_id, version, type, detail)
    values (p.id, v.version, 'profile_started', jsonb_build_object('amount_usd', p_amount, 'idem', p_idem,
      'level', kaibot.run_profile_effective(p.kind, v.settings)->>'level', 'side_run_id', s.id));
  return kaibot.side_run_json(s.id);
end $$;

create or replace function public.kb_side_run_stop(p_id bigint) returns jsonb
language plpgsql volatile security definer set search_path = '' as $$
declare s kaibot.side_run;
begin
  if not kaibot.is_owner() then raise exception 'not authorised' using errcode = '42501'; end if;
  s := kaibot.side_run_owned(p_id);
  if s.status = 'active' then
    update kaibot.side_run set status = 'stopped', finished_at = now(), end_reason = 'stopped by you', note = null,
      note_at = null where id = s.id;
  end if;
  return kaibot.side_run_json(s.id);
end $$;

create or replace function public.kb_side_run_list() returns jsonb
language plpgsql stable security definer set search_path = '' as $$
begin
  if not kaibot.is_owner() then raise exception 'not authorised' using errcode = '42501'; end if;
  return coalesce((select jsonb_agg(kaibot.side_run_json(s.id) order by s.id) from kaibot.side_run s
                    where s.owner = (select auth.uid())), '[]'::jsonb);
end $$;

create or replace function public.kb_side_run_results(p_id bigint, p_days int default 400) returns jsonb
language plpgsql stable security definer set search_path = '' as $$
declare
  s kaibot.side_run;
  n int := least(greatest(coalesce(p_days, 400), 1), 1000);
  first_day date;
begin
  if not kaibot.is_owner() then raise exception 'not authorised' using errcode = '42501'; end if;
  select * into s from kaibot.side_run where id = p_id and owner = (select auth.uid());
  if s.id is null then raise exception 'no such side run' using errcode = 'P0002'; end if;
  select min(x.session) into first_day from (select d.session from kaibot.side_run_day d where d.side_run_id = s.id
                                              order by d.session desc limit n) x;
  return jsonb_build_object(
    'label', 'Side run: simulated, not sent to Alpaca', 'run', kaibot.side_run_json(s.id),
    'days', coalesce((select jsonb_agg(jsonb_build_object('session', d.session, 'profile_version', d.profile_version,
        'start_equity', d.start_equity, 'close_equity', d.close_equity, 'cash', d.cash, 'exposure', d.exposure,
        'costs', d.costs, 'positions', jsonb_array_length(d.positions)) order by d.session)
      from kaibot.side_run_day d where d.side_run_id = s.id and d.session >= first_day), '[]'::jsonb),
    'positions', coalesce((select d.positions from kaibot.side_run_day d where d.side_run_id = s.id
                            order by d.session desc limit 1), '[]'::jsonb),
    'ledger', coalesce((select jsonb_agg(jsonb_build_object('session', l.session, 'seq', l.seq, 'kind', l.kind,
        'symbol', l.symbol, 'side', l.side, 'qty', l.qty, 'price', l.price, 'fees', l.fees,
        'amount_usd', l.amount_usd, 'pnl_usd', l.pnl_usd, 'reason', l.reason) order by l.session, l.seq)
      from kaibot.side_run_ledger l where l.side_run_id = s.id and l.session >= first_day), '[]'::jsonb));
end $$;

-- the existing new_run command from the side run's profile (0103): the main book is sold and the run replaced, as
-- today. The side run then stops ('promoted'): the profile's main run starts fresh with the same pot.
create or replace function public.kb_side_run_promote(p_id bigint, p_idem text, p_confirm text) returns jsonb
language plpgsql volatile security definer set search_path = '' as $$
declare
  s kaibot.side_run;
  ans jsonb;
begin
  if not kaibot.is_owner() then raise exception 'not authorised' using errcode = '42501'; end if;
  s := kaibot.side_run_owned(p_id);
  if lower(btrim(coalesce(p_confirm, ''))) <> 'replace main run' then
    raise exception 'this sells the main run''s book and starts over: confirm with "replace main run"'
      using errcode = 'KB428', hint = 'replace main run';
  end if;
  if s.status = 'promoted' then
    if not exists (select 1 from kaibot.command c where c.idempotency_key = p_idem and c.kind = 'new_run'
                    and c.payload->>'profile_id' = s.profile_id::text) then
      raise exception 'this side run was already made the main run' using errcode = '55000';
    end if;
  elsif s.status <> 'active' then
    raise exception 'this side run is over' using errcode = '55000';
  elsif exists (select 1 from kaibot.command c where c.idempotency_key = p_idem) then
    raise exception 'idempotency key already used' using errcode = '23505';
  end if;
  ans := public.kb_new_run(s.amount_usd, null::text, p_idem, s.profile_id);
  update kaibot.side_run set status = 'promoted', finished_at = now(), end_reason = 'made the main run', note = null,
    note_at = null where id = s.id and status = 'active';
  return jsonb_build_object('new_run', ans, 'side_run', kaibot.side_run_json(s.id));
end $$;

-- ---------- 3) the evening job's functions (helper only) ----------
create or replace function public.kb_helper_side_runs() returns jsonb
language plpgsql volatile security definer set search_path = '' as $$
begin
  if not kaibot.is_helper() then raise exception 'not authorised' using errcode = '42501'; end if;
  insert into kaibot.side_run_runner (id, last_seen) values (1, now())
    on conflict (id) do update set last_seen = excluded.last_seen;
  return jsonb_build_object(
    'nofilter_trial', kaibot.side_run_nofilter_trial(),
    'runs', coalesce((select jsonb_agg(jsonb_build_object(
        'id', s.id, 'profile_id', s.profile_id, 'kind', p.kind, 'amount_usd', s.amount_usd,
        'created_at', s.created_at, 'last_session', s.last_session, 'state', s.state,
        'versions', (select jsonb_agg(jsonb_build_object('version', v.version, 'created_at', v.created_at,
              'settings', v.settings, 'effective', kaibot.run_profile_effective(p.kind, v.settings),
              'defaults', kaibot.run_profile_effective(p.kind, jsonb_strip_nulls(jsonb_build_object('level',
                 v.settings->'level'))),
              'nets_off', to_jsonb(v.nets_off),
              'market_filter_off', kaibot.side_run_filter_off(p.kind, v.settings)) order by v.version)
            from kaibot.run_profile_version v where v.profile_id = p.id)) order by s.id)
      from kaibot.side_run s join kaibot.run_profile p on p.id = s.profile_id
     where s.status = 'active' and s.owner is not null), '[]'::jsonb));
end $$;

create or replace function public.kb_helper_side_run_record(p_id bigint, p_prev date, p_day jsonb, p_ledger jsonb,
                                                            p_state jsonb, p_end text default null) returns jsonb
language plpgsql volatile security definer set search_path = '' as $$
declare
  s kaibot.side_run;
  p kaibot.run_profile;
  v kaibot.run_profile_version;
  d date;
  opens timestamptz;
  before numeric;
begin
  if not kaibot.is_helper() then raise exception 'not authorised' using errcode = '42501'; end if;
  if p_day is null or jsonb_typeof(p_day) <> 'object' or p_ledger is null or jsonb_typeof(p_ledger) <> 'array'
     or p_state is null or jsonb_typeof(p_state) <> 'object' then
    raise exception 'p_day and p_state are objects, p_ledger a list' using errcode = '22023';
  end if;
  if length(p_day::text) + length(p_ledger::text) + length(p_state::text) > 1048576 then
    raise exception 'one session: at most 1 MB' using errcode = '22023';
  end if;
  if p_end is not null and p_end <> 'run_end' then
    raise exception 'p_end: run_end or null' using errcode = '22023';
  end if;
  d := (p_day->>'session')::date;
  select * into s from kaibot.side_run where id = p_id for update;
  if s.id is null or d is null then raise exception 'no such side run or session' using errcode = 'P0002'; end if;
  if exists (select 1 from kaibot.side_run_day x where x.side_run_id = s.id and x.session = d) then
    return jsonb_build_object('recorded', false, 'already', true, 'session', d);  -- once per run and session
  end if;
  if s.status <> 'active' or s.owner is null then
    return jsonb_build_object('recorded', false, 'status', s.status, 'session', d);  -- stopped while it was played
  end if;
  opens := (d + time '09:30') at time zone 'America/New_York';
  if p_prev is distinct from s.last_session or (s.last_session is not null and d <= s.last_session) then
    raise exception 'out of order: the last recorded session is %', s.last_session using errcode = '22023';
  end if;
  if extract(isodow from d) > 5 or opens <= s.created_at
     or (d + time '16:00') at time zone 'America/New_York' > now() then
    raise exception '% is not a finished session of this side run', d using errcode = '22023';
  end if;
  select * into p from kaibot.run_profile where id = s.profile_id;
  if p.kind is null then raise exception 'no such profile' using errcode = 'P0002'; end if;  -- never past the gate below
  v := kaibot.side_run_version_at(p.id, opens);
  if v.version is null or v.version is distinct from (p_day->>'profile_version')::int then
    raise exception 'the profile version in force at the open of % is %', d, v.version using errcode = '22023';
  end if;
  if coalesce(p.kind, '') <> 'custom' and kaibot.side_run_filter_off(p.kind, v.settings)
     and not kaibot.side_run_nofilter_trial() then
    raise exception 'no session without the market filter before the trend_momentum~nofilter trial row'
      using errcode = '55000', hint = 'market_filter';
  end if;
  select x.close_equity into before from kaibot.side_run_day x where x.side_run_id = s.id order by x.session desc
    limit 1;
  if abs((p_day->>'start_equity')::numeric - coalesce(before, s.amount_usd)) > 0.01 then
    raise exception 'start_equity does not continue the last recorded close' using errcode = '22023';
  end if;
  insert into kaibot.side_run_day (side_run_id, session, profile_version, start_equity, close_equity, cash, exposure,
                                   costs, positions)
    values (s.id, d, v.version, (p_day->>'start_equity')::numeric, (p_day->>'close_equity')::numeric,
            (p_day->>'cash')::numeric, (p_day->>'exposure')::numeric, (p_day->>'costs')::numeric,
            p_day->'positions');
  insert into kaibot.side_run_ledger (side_run_id, session, seq, kind, symbol, side, qty, price, fees, amount_usd,
                                      pnl_usd, reason)
    select s.id, d, e.ord::int, e.x->>'kind', e.x->>'symbol', e.x->>'side', (e.x->>'qty')::numeric,
           (e.x->>'price')::numeric, (e.x->>'fees')::numeric, (e.x->>'amount_usd')::numeric,
           (e.x->>'pnl_usd')::numeric, left(e.x->>'reason', 200)
      from jsonb_array_elements(p_ledger) with ordinality e(x, ord);
  update kaibot.side_run set last_session = d, state = p_state, note = null, note_at = null,
    status = case when p_end is null then 'active' else 'ended' end,
    end_reason = p_end, finished_at = case when p_end is null then null else now() end
   where id = s.id;
  return jsonb_build_object('recorded', true, 'already', false, 'session', d);
end $$;

create or replace function public.kb_helper_side_run_note(p_id bigint, p_note text) returns jsonb
language plpgsql volatile security definer set search_path = '' as $$
begin
  if not kaibot.is_helper() then raise exception 'not authorised' using errcode = '42501'; end if;
  update kaibot.side_run set note = left(p_note, 300), note_at = now() where id = p_id and status = 'active';
  return jsonb_build_object('noted', found);
end $$;

-- ---------- 4) the capabilities: 0103's body plus `side_runs` ----------
create or replace function public.kb_profile_capabilities() returns jsonb
language plpgsql stable security definer set search_path = '' as $$
begin
  if not kaibot.is_owner() then raise exception 'not authorised' using errcode = '42501'; end if;
  return jsonb_build_object(
    'version', 1,
    'side_runs', kaibot.side_runs_live(),  -- 0108: true once the evening job runs
    'kinds', (select jsonb_agg(jsonb_build_object(
                'kind', k.kind, 'order', k.ord, 'title', k.title, 'blurb', k.blurb,
                'editable', coalesce((select jsonb_agg(f.key order by f.ord) from kaibot.run_profile_field f
                                       where k.kind = any(f.kinds)), '[]'::jsonb)) order by k.ord)
                from kaibot.run_profile_kind k),
    'fields', (select jsonb_agg(jsonb_build_object(
                 'key', f.key, 'group', f.grp, 'label', f.label, 'help', f.help, 'warning', f.warning,
                 'type', f.type, 'options', to_jsonb(f.options), 'min', f.min, 'max', f.max, 'step', f.step,
                 'unit', f.unit, 'off_ok', f.off_ok, 'is_net', f.is_net, 'default', f.default_value,
                 'by_level', f.by_level, 'kinds', to_jsonb(f.kinds), 'live', f.live,
                 'main_run_only', f.main_run_only) order by f.ord)
                 from kaibot.run_profile_field f),
    'always_on', jsonb_build_array(
      jsonb_build_object('key', 'paper_only', 'label', 'Paper only', 'help', 'Every run trades on the Alpaca paper account. No real money, ever.'),
      jsonb_build_object('key', 'one_engine', 'label', 'One engine at a time', 'help', 'Two engines can never trade the same account.'),
      jsonb_build_object('key', 'ledger', 'label', 'The ledger and its check with Alpaca', 'help', 'Every order and fill is booked and compared with the broker.'),
      jsonb_build_object('key', 'clock_skew', 'label', 'Clock check', 'help', 'Nothing is sent while the Mac''s clock is off.'),
      jsonb_build_object('key', 'point_in_time', 'label', 'Point-in-time data', 'help', 'Decisions use only data that existed at the time.'),
      jsonb_build_object('key', 'no_llm_sizing', 'label', 'No AI sets price, size, stop or exit', 'help', 'The AI may only veto or downgrade.'),
      jsonb_build_object('key', 'long_only', 'label', 'Long only, no leverage', 'help', 'Kaibo only buys with the cash in the pot.'),
      jsonb_build_object('key', 'logged', 'label', 'Every change logged', 'help', 'Each saved setting and each net switched off is recorded.'),
      jsonb_build_object('key', 'stop_and_sell', 'label', 'Stop and sell', 'help', 'Your own button works on every run, whatever its settings.')));
end $$;

revoke all on function public.kb_side_run_start(bigint, numeric, text) from public, anon, service_role;
revoke all on function public.kb_side_run_stop(bigint) from public, anon, service_role;
revoke all on function public.kb_side_run_list() from public, anon, service_role;
revoke all on function public.kb_side_run_results(bigint, int) from public, anon, service_role;
revoke all on function public.kb_side_run_promote(bigint, text, text) from public, anon, service_role;
revoke all on function public.kb_helper_side_runs() from public, anon, service_role;
revoke all on function public.kb_helper_side_run_record(bigint, date, jsonb, jsonb, jsonb, text)
  from public, anon, service_role;
revoke all on function public.kb_helper_side_run_note(bigint, text) from public, anon, service_role;
grant execute on function public.kb_side_run_start(bigint, numeric, text) to authenticated;
grant execute on function public.kb_side_run_stop(bigint) to authenticated;
grant execute on function public.kb_side_run_list() to authenticated;
grant execute on function public.kb_side_run_results(bigint, int) to authenticated;
grant execute on function public.kb_side_run_promote(bigint, text, text) to authenticated;
grant execute on function public.kb_helper_side_runs() to authenticated;
grant execute on function public.kb_helper_side_run_record(bigint, date, jsonb, jsonb, jsonb, text) to authenticated;
grant execute on function public.kb_helper_side_run_note(bigint, text) to authenticated;

commit;
