-- 0093: the dead-man proves its paper keys once a day; a refused key is an alarm and the Health page says so
-- (audit 6 B6-1, #1517; W6-3, #1577). After 0064 (it replaces 0064's kaibot.deadman_tick).
--
-- Status (applied or pending): docs/ops/migrations_pending.md.
-- Production migrations are the stakeholder's: the owner applies this one (it replaces the dead-man's tick).
-- Apply outside 09:30-16:00 ET.
--
-- Why. kaibot.deadman_check returns 'engine alive' before it reads Vault, so the paper key pair was used for the first
-- time only once the engine was already silent. A stale pair (the paper account reset and its keys regenerated, a
-- typo when stored, a revoked key) was then answered 401: deadman_act found no 200 answer, the pass expired, nothing
-- was cancelled, no stop was checked, no dead-man halt row was written, and Healthchecks said "acting". The tick only
-- checked that both secrets were non-empty, and kb_health's `armed` that two secrets with the right names existed.
--
-- The change (kaibot.deadman_check and kaibot.deadman_act are not changed by a byte; no new pg_cron job):
--   1. kaibot.deadman_key_probe: one row per probe, a read-only GET /v2/account with the Vault pair. It stores the
--      HTTP status and the account's `status` only (never the answer's body, never a key). RLS on, no policy; no
--      API role (service_role included) may read or write it: only the definer functions below.
--   2. kaibot.deadman_key_probe_step(now): run by the tick every minute it runs (13:00-21:59 UTC on weekdays, the
--      engine alive or not). It settles the newest pending probe (200: ok; 401/403: refused; another status, a
--      pg_net error or no answer after 10 minutes: unanswered), then queues a new probe when one is due: none yet;
--      the last one ok and older than 20 hours (once a day); the last one not ok and older than 30 minutes (a key
--      put right is seen within the half hour). A refused probe writes one kaibot.halt row of kind 'deadman' per
--      New York session ("the broker refused the dead-man's paper keys ...").
--   3. kaibot.deadman_key_state(now): the keys' verdict, read by the tick and by kb_deadman_state:
--        no keys    a secret is missing or empty;
--        refused    the newest answered probe is a 401/403;
--        ok         a probe was answered 200 within the last 4 days (a long weekend) and none refused since;
--        unproven   no 200 within 4 days and the first probe since is more than 2 hours old (never answered);
--        pending    otherwise (just applied, the first probe on its way).
--   4. kaibot.deadman_tick: 0064's, with three changes:
--        - it runs the probe step (any error skips it for that minute; it never stops the dead-man);
--        - refused or unproven keys are a /fail every minute: "kaibot dead-man cannot act: the broker refused its
--          paper keys (HTTP 401 ...)" or "... the broker has not confirmed its paper keys ...", the engine alive
--          or not, until a probe is answered 200;
--        - a pass that expired because the broker did not answer is no longer called "acting": the ping reads
--          "kaibot dead-man CANNOT ACT, the engine heartbeat is stale and the broker did not answer ...", and one
--          dead-man halt row per session says so (before, none was written: that insert needs an answer). The
--          tick's text also says "pass expired: the broker did not answer" where deadman_check's said "acted:
--          entries canceled,  stops,  closed,  sold" with blank counts (its format() of null counts is '', so its
--          own 'pass expired' fallback never showed; found while testing this file).
--   5. public.kb_deadman_state(): owner only, for the Health page's "Last-resort stop" (W6-3). The keys' verdict,
--      the two kaibot_deadman* jobs and whether each is active, the acting job's and the watch job's newest run,
--      and `ready` = keys ok AND both jobs present and active AND the newest run of either succeeded within the last
--      10 minutes. `problems` names each part that is wrong, in words. kb_health is not touched (its `armed` stays
--      as 0084 wrote it; the dashboard reads this function instead when it exists).
--
-- Guard. One transaction; it refuses (raises, nothing changed) unless kaibot.deadman_tick is 0064's generation (it
-- reads kaibot.watchdog_liveness) or this file's (a re-run).
-- Additive: one new table, new functions, `create or replace` of the tick. No drop, delete or truncate.
-- Changes no trading behaviour: the probe is a read; the dead-man acts exactly as before.
--
-- Check after applying (read-only, except the tick, which pg_cron runs anyway):
--   select kaibot.deadman_tick();                                  -- e.g. 'market closed'; queues the first probe
--   -- a minute later:
--   select kaibot.deadman_tick();
--   select kaibot.deadman_key_state()->>'verdict';                 -- ok (refused: store the right pair in Vault)
--   select state, status_code, account_status from kaibot.deadman_key_probe order by id desc limit 1;  -- ok | 200 | ACTIVE
--   select has_function_privilege('authenticated', 'public.kb_deadman_state()', 'execute');            -- true
--   select has_function_privilege('anon', 'public.kb_deadman_state()', 'execute');                     -- false
--   select has_table_privilege('service_role', 'kaibot.deadman_key_probe', 'select');                  -- false

begin;

-- #1519 (audit 6 B6-3): refuses to run over a database that already has a later migration, so re-running this
-- file can never put back older function bodies (docs/ops/migrations_pending.md, "Never").
do $kb_level$
declare lvl integer;
begin
  if to_regprocedure('public.kb_schema_level()') is not null then
    execute 'select public.kb_schema_level()' into lvl;
    if lvl > 93 then
      raise exception '0093 is older than this database (schema level %): an applied migration is never run again (#1519)', lvl;
    end if;
  end if;
end
$kb_level$;

do $guard$
declare
  s text;
begin
  select prosrc into s from pg_proc where oid = to_regprocedure('kaibot.deadman_tick(timestamptz)');
  if s is null or (s not like '%kaibot.watchdog_liveness(p_now)%' and s not like '%deadman_key_probe_step%') then
    raise exception '0093: kaibot.deadman_tick is not 0064''s (or 0093''s): apply 0064 first; nothing changed';
  end if;
end
$guard$;

create table if not exists kaibot.deadman_key_probe (
  id bigint generated always as identity primary key,
  ts timestamptz not null,                  -- when the GET was queued
  req bigint,                               -- pg_net's request id
  state text not null default 'pending' check (state in ('pending', 'ok', 'refused', 'unanswered')),
  status_code integer,                      -- the broker's HTTP status (null: no answer)
  account_status text,                      -- the account's `status` on a 200 (ACTIVE, ...); nothing else is kept
  settled_at timestamptz
);
alter table kaibot.deadman_key_probe enable row level security;
revoke all on kaibot.deadman_key_probe from public, anon, authenticated, service_role;

-- the keys' verdict (point 3 above); never raises
create or replace function kaibot.deadman_key_state(p_now timestamptz default null)
returns jsonb
language plpgsql
stable
security definer
set search_path = kaibot, pg_temp
as $$
declare
  t timestamptz := coalesce(p_now, now());
  keys int;
  last_ans kaibot.deadman_key_probe%rowtype;
  last_ok kaibot.deadman_key_probe%rowtype;
  first_since timestamptz;
begin
  select count(*) into keys from vault.decrypted_secrets
   where name in ('kaibot_alpaca_paper_key_id', 'kaibot_alpaca_paper_secret')
     and coalesce(btrim(decrypted_secret), '') <> '';
  if keys < 2 then
    return jsonb_build_object('verdict', 'no keys',
                              'msg', 'no Alpaca paper keys in Vault: the dead-man cannot act if the engine goes silent');
  end if;
  select * into last_ans from kaibot.deadman_key_probe
   where state in ('ok', 'refused') and ts <= t order by id desc limit 1;
  select * into last_ok from kaibot.deadman_key_probe where state = 'ok' and ts <= t order by id desc limit 1;
  if last_ans.state = 'refused' then
    return jsonb_build_object('verdict', 'refused', 'ts', last_ans.settled_at, 'status_code', last_ans.status_code,
                              'ok_ts', last_ok.settled_at,
                              'msg', format('the broker refused the dead-man''s paper keys (HTTP %s at %s): it cannot '
                                            'act if the engine goes silent; store the current paper pair in Vault '
                                            '(docs/ops/failsafe.md)', last_ans.status_code,
                                            to_char(last_ans.settled_at at time zone 'UTC', 'YYYY-MM-DD HH24:MI "UTC"')));
  end if;
  if last_ok.id is not null and last_ok.ts > t - interval '4 days' then
    return jsonb_build_object('verdict', 'ok', 'ts', last_ok.settled_at, 'status_code', last_ok.status_code,
                              'account_status', last_ok.account_status, 'ok_ts', last_ok.settled_at,
                              'msg', format('the broker accepted the dead-man''s paper keys at %s',
                                            to_char(last_ok.settled_at at time zone 'UTC', 'YYYY-MM-DD HH24:MI "UTC"')));
  end if;
  select min(ts) into first_since from kaibot.deadman_key_probe
   where ts <= t and (last_ok.id is null or id > last_ok.id);
  if first_since is not null and first_since < t - interval '2 hours' then
    return jsonb_build_object('verdict', 'unproven', 'ok_ts', last_ok.settled_at, 'since', first_since,
                              'msg', format('the broker has not confirmed the dead-man''s paper keys since %s (no '
                                            'answer to its account read): it may not be able to act if the engine '
                                            'goes silent (docs/ops/failsafe.md)',
                                            coalesce(to_char(last_ok.settled_at at time zone 'UTC',
                                                             'YYYY-MM-DD HH24:MI "UTC"'), 'it was set up')));
  end if;
  return jsonb_build_object('verdict', 'pending', 'ok_ts', last_ok.settled_at,
                            'msg', 'the dead-man''s paper keys are being checked with the broker');
exception when others then
  return jsonb_build_object('verdict', 'unproven', 'msg', 'the dead-man''s key check could not be read: ' || sqlerrm);
end;
$$;

-- settle the pending probe, queue the next one when due, write one halt row per session for refused keys
create or replace function kaibot.deadman_key_probe_step(p_now timestamptz default null)
returns jsonb
language plpgsql
security definer
set search_path = kaibot, pg_temp
as $$
declare
  base constant text := 'https://paper-api.alpaca.markets';
  t timestamptz := coalesce(p_now, now());
  ny timestamp := t at time zone 'America/New_York';
  p kaibot.deadman_key_probe%rowtype;
  r record;
  key_id text;
  secret text;
  due boolean;
  acct text;
  newest kaibot.deadman_key_probe%rowtype;
begin
  for p in select * from kaibot.deadman_key_probe where state = 'pending' and ts <= t order by id loop
    select x.status_code, x.content into r from net._http_response x where x.id = p.req;
    if found then
      if r.status_code = 200 then
        begin  -- the account's status only; an answer that is not JSON keeps none
          acct := left(r.content::jsonb->>'status', 40);
        exception when others then
          acct := null;
        end;
        update kaibot.deadman_key_probe set state = 'ok', status_code = 200, settled_at = t, account_status = acct
          where id = p.id;
      elsif r.status_code in (401, 403) then
        update kaibot.deadman_key_probe set state = 'refused', status_code = r.status_code, settled_at = t
          where id = p.id;
        if not exists (select 1 from kaibot.halt h where h.kind = 'deadman' and h.session = ny::date
                       and h.reason like 'the broker refused the dead-man''s paper keys%') then
          insert into kaibot.halt (ts, kind, reason, session)
          values (t, 'deadman', format('the broker refused the dead-man''s paper keys (HTTP %s to a read of the '
                                       'account): it cannot act if the engine goes silent; store the current paper '
                                       'pair in Vault (docs/ops/failsafe.md)', r.status_code), ny::date);
        end if;
      else
        update kaibot.deadman_key_probe set state = 'unanswered', status_code = r.status_code, settled_at = t
          where id = p.id;
      end if;
    elsif p.ts < t - interval '10 minutes' then
      update kaibot.deadman_key_probe set state = 'unanswered', settled_at = t where id = p.id;
    end if;
  end loop;

  select * into newest from kaibot.deadman_key_probe where ts <= t order by id desc limit 1;
  due := newest.id is null
         or (newest.state = 'ok' and newest.ts < t - interval '20 hours')
         or (newest.state in ('refused', 'unanswered') and newest.ts < t - interval '30 minutes');
  if due then
    select decrypted_secret into key_id from vault.decrypted_secrets where name = 'kaibot_alpaca_paper_key_id';
    select decrypted_secret into secret from vault.decrypted_secrets where name = 'kaibot_alpaca_paper_secret';
    if coalesce(btrim(key_id), '') <> '' and coalesce(btrim(secret), '') <> '' then
      insert into kaibot.deadman_key_probe (ts, req)
      values (t, net.http_get(url := base || '/v2/account',
                              headers := jsonb_build_object('APCA-API-KEY-ID', key_id, 'APCA-API-SECRET-KEY', secret),
                              timeout_milliseconds := 10000));
    end if;
  end if;
  return kaibot.deadman_key_state(t);
end;
$$;

-- 0064's tick, with the key probe (point 4 above)
create or replace function kaibot.deadman_tick(p_now timestamptz default null)
returns text
language plpgsql
security definer
set search_path = kaibot, pg_temp
as $$
declare
  before_id bigint;
  said text;
  err text;
  h record;
  halts text := null;
  keys int;
  unreg text := null;  -- 0055: unregistered event names written since the last alert
  mark bigint;
  top bigint;
  live jsonb := null;  -- 0057: the liveness rule, read only where 0055 pinged success
  wd jsonb := null;    -- 0064: the watchdog's heartbeat, read only while the engine is alive in a session
  kp jsonb := null;    -- 0093: the paper keys' verdict (kaibot.deadman_key_state)
  reading bigint;      -- 0093: the pass deadman_check would act on this minute
  unanswered boolean := false;  -- 0093: that pass expired because the broker did not answer
  ny date := (coalesce(p_now, now()) at time zone 'America/New_York')::date;
begin
  begin  -- 0055: never stops the dead-man; skipped for this minute on any error
    select last_id into mark from kaibot.deadman_mark where name = 'unregistered_event' for update;
    select max(e.id), string_agg(distinct coalesce(e.payload->>'name', '?'), ', ') into top, unreg
      from kaibot.event e where e.type = 'unregistered_event' and e.id > coalesce(mark, 0);
    if top is not null then
      insert into kaibot.deadman_mark (name, last_id) values ('unregistered_event', top)
        on conflict (name) do update set last_id = excluded.last_id;
      unreg := 'kaibot: the engine wrote an event its registry does not know: ' || left(unreg, 500)
               || ' (unregistered_event; add it to src/kaibot/engine/event_names.py)';
    else
      unreg := null;
    end if;
  exception when others then
    unreg := null;
  end;
  select coalesce(max(id), 0) into before_id from kaibot.halt where kind = 'deadman';
  begin  -- 0093
    select id into reading from kaibot.deadman_pass where state = 'reading' order by id desc limit 1;
  exception when others then
    reading := null;
  end;
  begin
    said := kaibot.deadman_check(false, null, p_now);
  exception when others then
    get stacked diagnostics err = message_text;
    perform kaibot.deadman_ping('fail', format('kaibot dead-man FAILED: kaibot.deadman_check raised "%s"; it did '
                                               'nothing this minute (docs/ops/failsafe.md)', err)
                                        || coalesce('; ' || unreg, ''));
    return 'failed: ' || err;
  end;
  begin  -- 0093: deadman_act found no 200 answer. deadman_check then says "acted:  entries canceled,  stops, ..."
         -- with blank counts (format() of null is '', so its 'pass expired' fallback never shows): say what happened
    if reading is not null and exists (select 1 from kaibot.deadman_pass dp where dp.id = reading
                                       and dp.state = 'expired'
                                       and dp.result->>'error' = 'the broker did not answer') then
      unanswered := true;
      said := regexp_replace(said, '^acted:  entries canceled,  stops,  closed,  sold',
                             'pass expired: the broker did not answer');
    end if;
  exception when others then
    null;
  end;
  begin  -- 0093: the key probe never stops the dead-man; skipped for this minute on any error
    kp := kaibot.deadman_key_probe_step(p_now);
  exception when others then
    kp := null;
  end;
  begin  -- 0093: a pass that expired unanswered is said once per session (deadman_check writes no row for it)
    if unanswered and not exists (select 1 from kaibot.halt x where x.kind = 'deadman'
                                                  and x.session = ny and x.reason like 'engine silent but the%') then
      insert into kaibot.halt (ts, kind, reason, session)
      values (coalesce(p_now, now()), 'deadman', 'engine silent but the dead-man could not act: the broker did not '
              'answer its account reads (refused keys or the broker down); nothing was cancelled, checked or sold',
              ny);
    end if;
  exception when others then
    null;
  end;
  for h in select reason from kaibot.halt where kind = 'deadman' and id > before_id order by id loop
    halts := coalesce(halts || '; ', '') || h.reason;
  end loop;
  select count(*) into keys from vault.decrypted_secrets
   where name in ('kaibot_alpaca_paper_key_id', 'kaibot_alpaca_paper_secret')
     and coalesce(btrim(decrypted_secret), '') <> '';
  if said in ('engine alive', 'market closed', 'weekend', 'market holiday') then
    begin  -- 0057: a failure of this read never stops the dead-man (the ping is then 0055's)
      live := kaibot.engine_liveness(p_now);
    exception when others then
      live := null;
    end;
  end if;
  if said = 'engine alive' and live->>'verdict' = 'alive' then
    begin  -- 0064: a failure of this read never stops the dead-man (the ping is then 0057's)
      wd := kaibot.watchdog_liveness(p_now);
    exception when others then
      wd := null;
    end;
  end if;
  if halts is not null then
    perform kaibot.deadman_ping('fail', 'kaibot dead-man halt: ' || halts || coalesce('; ' || unreg, ''));
  elsif keys < 2 then
    perform kaibot.deadman_ping('fail', 'kaibot dead-man: no Alpaca paper keys in Vault (kaibot_alpaca_paper_key_id, '
                                        'kaibot_alpaca_paper_secret): it cannot act if the engine goes silent'
                                        || coalesce('; ' || unreg, ''));
  elsif kp->>'verdict' in ('refused', 'unproven') then
    perform kaibot.deadman_ping('fail', 'kaibot dead-man cannot act: ' || (kp->>'msg') || ' (' || said || ')'
                                        || coalesce('; ' || unreg, ''));  -- 0093
  elsif said in ('engine alive', 'market closed', 'weekend', 'market holiday') and unreg is not null then
    perform kaibot.deadman_ping('fail', unreg);  -- 0055: one alert; the next run's success ping clears it
  elsif said in ('engine alive', 'market closed', 'weekend', 'market holiday')
        and live->>'verdict' in ('stale', 'error', 'missing') then
    perform kaibot.deadman_ping('fail', 'kaibot dead-man (' || said || '): ' || (live->>'msg'));  -- 0057
  elsif wd->>'verdict' in ('stale', 'missing') then
    perform kaibot.deadman_ping('fail', 'kaibot dead-man (engine alive): ' || (wd->>'msg'));  -- 0064
  elsif said in ('engine alive', 'market closed', 'weekend', 'market holiday') then
    perform kaibot.deadman_ping('success', 'kaibot dead-man: ' || said);
  elsif unanswered then  -- 0093: not "acting": it could not act
    perform kaibot.deadman_ping('fail', 'kaibot dead-man CANNOT ACT, the engine heartbeat is stale and the broker did '
                                        'not answer: ' || said || coalesce('; ' || unreg, ''));
  else
    perform kaibot.deadman_ping('fail', 'kaibot dead-man acting, the engine heartbeat is stale: ' || said
                                        || coalesce('; ' || unreg, ''));
  end if;
  return said || case when keys < 2 and said <> 'no keys' then '; no paper keys in Vault' else '' end
              || case when live->>'verdict' in ('stale', 'error', 'missing') then '; ' || (live->>'verdict')
                      else '' end
              || case when wd->>'verdict' in ('stale', 'missing') then '; watchdog ' || (wd->>'verdict')
                      else '' end
              || case when kp->>'verdict' in ('refused', 'unproven') then '; keys ' || (kp->>'verdict')
                      else '' end;
end;
$$;

-- W6-3: the Health page's "Last-resort stop", from what the dead-man can really do
create or replace function public.kb_deadman_state()
returns jsonb
language plpgsql
stable
security definer
set search_path = ''
as $$
declare
  kp jsonb;
  jobs jsonb;
  runs jsonb;
  n_active int;
  have_act boolean;
  have_watch boolean;
  last_status text;
  last_start timestamptz;
  problems text[] := '{}';
begin
  if not kaibot.is_owner() then raise exception 'not authorised' using errcode = '42501'; end if;
  kp := kaibot.deadman_key_state(now());
  select coalesce(jsonb_agg(jsonb_build_object('job', j.jobname, 'schedule', j.schedule, 'active', j.active)
                            order by j.jobname), '[]'::jsonb),
         count(*) filter (where j.active),
         coalesce(bool_or(j.jobname = 'kaibot_deadman' and j.active), false),
         coalesce(bool_or(j.jobname = 'kaibot_deadman_watch' and j.active), false)
    into jobs, n_active, have_act, have_watch
    from cron.job j where j.jobname in ('kaibot_deadman', 'kaibot_deadman_watch');
  select coalesce(jsonb_agg(jsonb_build_object('job', d.jobname, 'status', d.status,
                                               'message', left(d.return_message, 200), 'start', d.start_time)
                            order by d.start_time desc), '[]'::jsonb)
    into runs
    from (select j.jobname, r.status, r.return_message, r.start_time from cron.job_run_details r
            join cron.job j on j.jobid = r.jobid
           where j.jobname in ('kaibot_deadman', 'kaibot_deadman_watch')
           order by r.start_time desc limit 5) d;
  select r.status, r.start_time into last_status, last_start from cron.job_run_details r
    join cron.job j on j.jobid = r.jobid
   where j.jobname in ('kaibot_deadman', 'kaibot_deadman_watch')
   order by r.start_time desc limit 1;
  if kp->>'verdict' <> 'ok' then
    problems := problems || (case kp->>'verdict'
      when 'no keys' then 'no paper keys in Vault'
      when 'refused' then 'the broker refused its paper keys'
      when 'unproven' then 'the broker has not confirmed its paper keys'
      else 'its paper keys are not checked yet' end);
  end if;
  if not have_act then problems := problems || 'its acting schedule is off or missing'::text; end if;
  if not have_watch then
    problems := problems || 'its alarm schedule is off or missing'::text;
  end if;
  if last_start is null then
    problems := problems || 'it has not run yet'::text;
  elsif last_status is distinct from 'succeeded' then
    problems := problems || format('its last run %s', coalesce(last_status, 'has no status'));
  elsif last_start < now() - interval '10 minutes' then
    problems := problems || 'it has not run in the last 10 minutes'::text;
  end if;
  return jsonb_build_object('ready', cardinality(problems) = 0, 'problems', to_jsonb(problems), 'keys', kp,
                            'jobs', jobs, 'active_jobs', n_active, 'expected_jobs', 2, 'runs', runs,
                            'now', now());
end;
$$;

revoke all on function kaibot.deadman_key_state(timestamptz) from public, anon, authenticated;
revoke all on function kaibot.deadman_key_probe_step(timestamptz) from public, anon, authenticated;
revoke all on function kaibot.deadman_tick(timestamptz) from public, anon, authenticated;
revoke all on function public.kb_deadman_state() from public, anon;
grant execute on function public.kb_deadman_state() to authenticated;

commit;
