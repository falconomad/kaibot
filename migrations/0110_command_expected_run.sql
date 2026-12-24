-- 0110 (backend-quant, 22 Dec 2026; #1984): a command may name the run it means. After 0109. It is 0099's kb_command
-- with one block more.
--
-- Status (applied or pending): docs/ops/migrations_pending.md.
--
-- Why. Pause, Resume, "Sell everything" and the level change carried no run: they were applied to whatever run was
-- current when the engine took them, so a screen still showing the old run could sell the new one's stocks.
--
-- What changes.
--   public.kb_command          for these four kinds p_payload may hold `expected_run` (a whole number, or its digits
--                              as text). Key absent: exactly 0099's behaviour, row and answer. Key present:
--                              - resume, flatten_and_stop, set_level: refused with nothing queued when it is another
--                                run than the current one: KB412, hint 'run_changed', detail {expected_run, current_run};
--                              - null or no id: resume and set_level are refused (hint 'run_unreadable');
--                                flatten_and_stop is queued with run_checked false: selling is never refused because
--                                something could not be read (Product, 22 Dec 2026);
--                              - pause: always queued; the answer says `run_changed`;
--                              - queued: the id is stored with the command and the engine checks it again when it
--                                takes it (the run can change in between). Answer {queued, run_checked, run_changed,
--                                current_run}. The same p_idem again gets its first answer, from the stored command.
--                              With or without the key: a p_idem that already belongs to another kind, level or named
--                              run is refused (KB412, hint 'key_used', detail {kind, expected_run, current_run} of the
--                              stored command). 0099 answered `queued` and queued nothing.
--   public.kb_command_result   new, owner only, read only: what became of the command with this p_idem: {state: unknown
--                              | waiting | done | refused | failed, kind, reason, message, expected_run, current_run,
--                              run_changed, run_checked}, so a refusal by the engine reaches the page that sent the command.
--   kaibot.command_run_id, kaibot.current_run_id   helpers, no API role. The current run is read as the engine reads it
--                              (store.active_run): the newest paper run that is scheduled, running or paused.
-- No signature, table, constraint, trigger or row changes. An older engine ignores the stored id (today's behaviour).
--
-- Changes trading behaviour only for a command that names a run. Any time (the engine reads kaibot.command every loop).
--
-- Check after applying (read-only):
--   select prosrc like '%expected_run%' from pg_proc where proname = 'kb_command';                           -- true
--   select has_function_privilege('anon', 'public.kb_command(text, text, jsonb)', 'execute');                -- false
--   select has_function_privilege('anon', 'public.kb_command_result(text)', 'execute');                      -- false

begin;

-- #1519 (audit 6 B6-3): refuses to run over a database that already has a later migration, so re-running this
-- file can never put back older function bodies (docs/ops/migrations_pending.md, "Never").
do $kb_level$
declare lvl integer;
begin
  if to_regprocedure('public.kb_schema_level()') is not null then
    execute 'select public.kb_schema_level()' into lvl;
    if lvl > 110 then
      raise exception '0110 is older than this database (schema level %): an applied migration is never run again (#1519)', lvl;
    end if;
  end if;
end
$kb_level$;

-- a run id as a page or a command row holds it; null for anything that is not one
create or replace function kaibot.command_run_id(p jsonb) returns bigint
language sql immutable security definer set search_path = '' as $$
  select case when jsonb_typeof(p) in ('number', 'string') and (p #>> '{}') ~ '^[1-9][0-9]{0,17}$'
              then (p #>> '{}')::bigint end;
$$;

create or replace function kaibot.current_run_id() returns bigint
language sql stable security definer set search_path = '' as $$
  select r.id from kaibot.run r where r.kind = 'paper' and r.status in ('scheduled', 'running', 'paused')
   order by r.id desc limit 1;
$$;
revoke all on function kaibot.command_run_id(jsonb), kaibot.current_run_id()
  from public, anon, authenticated, service_role;

create or replace function public.kb_command(p_kind text, p_idem text, p_payload jsonb default '{}'::jsonb) returns jsonb
language plpgsql security definer set search_path = '' as $$
declare
  pl jsonb := '{}'::jsonb;
  reason text;
  shown jsonb;
  -- 0110: the run the page means
  named boolean := coalesce(p_kind in ('pause', 'resume', 'flatten_and_stop', 'set_level')
                            and p_payload ? 'expected_run', false);
  expected bigint;
  stored bigint;
  cur bigint;
  before kaibot.command;
begin
  if not kaibot.is_owner() then raise exception 'not authorised' using errcode = '42501'; end if;
  if p_kind not in ('pause', 'resume', 'flatten_and_stop', 'set_level', 'accept_reconcile') then raise exception 'unknown command'; end if;
  if p_kind = 'set_level' and coalesce(p_payload->>'level', '') not in ('conservative', 'balanced', 'aggressive') then
    raise exception 'unknown level';
  end if;
  if p_idem is null or length(p_idem) < 8 then raise exception 'idempotency key required'; end if;
  if p_kind = 'set_level' then
    pl := jsonb_build_object('level', p_payload->>'level');
  elsif p_kind = 'accept_reconcile' then
    reason := btrim(coalesce(p_payload->>'reason', ''));
    shown := p_payload->'shown';
    if length(reason) < 3 or length(reason) > 200 then raise exception 'a reason of 3 to 200 characters is required'; end if;
    if shown is null or jsonb_typeof(shown) <> 'array' or jsonb_array_length(shown) < 1 or jsonb_array_length(shown) > 50 then
      raise exception 'the differences shown are required';
    end if;
    if exists (
      select 1 from jsonb_array_elements(shown) x
       where jsonb_typeof(x) is distinct from 'object'
          or coalesce(x->>'kind', '') not in ('quantity', 'cash', 'unbooked', 'foreign_fill')
          or (x->>'kind' in ('quantity', 'cash') and jsonb_typeof(x->'offset') is distinct from 'number')
          or (x->>'kind' in ('quantity', 'unbooked') and coalesce(x->>'symbol', '') !~ '^[A-Z][A-Z0-9.]{0,9}$')
          or (x->>'kind' = 'cash' and jsonb_typeof(x->'symbol') is not null and jsonb_typeof(x->'symbol') <> 'null')
          or (x->>'kind' = 'unbooked' and (
                coalesce(x->>'coid', '') !~ '^kb[0-9]+-[A-Za-z0-9_.~-]{1,120}$'
             or jsonb_typeof(x->'venue') is distinct from 'number' or (x->>'venue')::numeric <= 0
             or jsonb_typeof(x->'booked') is distinct from 'number' or (x->>'booked')::numeric < 0
             or coalesce(x->>'action', '') not in ('book', 'accept')))
          or (x->>'kind' = 'foreign_fill' and (
                coalesce(x->>'activity', '') !~ '^[A-Za-z0-9:._-]{1,120}$'
             or (jsonb_typeof(x->'symbol') is not null and jsonb_typeof(x->'symbol') <> 'null'
                 and coalesce(x->>'symbol', '') !~ '^[A-Z][A-Z0-9.]{0,9}$')))
    ) then
      raise exception 'a difference shown is not one that can be accepted';
    end if;
    pl := jsonb_build_object('reason', reason, 'shown', (
      select jsonb_agg(case when x->>'kind' = 'unbooked'
               then jsonb_build_object('kind', 'unbooked', 'symbol', x->>'symbol', 'coid', x->>'coid',
                                       'venue', x->'venue', 'booked', x->'booked', 'action', x->>'action')
               when x->>'kind' = 'foreign_fill'
               then jsonb_build_object('kind', 'foreign_fill', 'symbol', x->>'symbol', 'activity', x->>'activity')
               else jsonb_build_object('kind', x->>'kind', 'symbol', x->>'symbol', 'offset', x->'offset') end)
        from jsonb_array_elements(shown) x));
  end if;
  -- 0110: a key belongs to one command. Two presses with the same key one after the other, never side by side
  perform pg_advisory_xact_lock(hashtextextended('kb_command:' || p_idem, 0));
  select * into before from kaibot.command c where c.idempotency_key = p_idem;
  stored := kaibot.command_run_id(before.payload->'expected_run');
  expected := kaibot.command_run_id(p_payload->'expected_run');
  cur := kaibot.current_run_id();
  if before.id is not null and (before.kind <> p_kind or (named and stored is distinct from expected)
       or (p_kind = 'set_level' and before.payload->>'level' is distinct from pl->>'level')) then
    raise exception 'this key belongs to another command (%): nothing new was queued', before.kind
      using errcode = 'KB412', hint = 'key_used',
        detail = jsonb_build_object('kind', before.kind, 'expected_run', stored, 'current_run', cur)::text;
  end if;
  if named then
    if before.id is not null then
      -- the same press again gets its first answer, also when the command itself has ended the run since
      if before.payload ? 'refused' then
        raise exception 'the engine refused this command'
          using errcode = 'KB412', hint = before.payload->>'refused',
            detail = jsonb_build_object('expected_run', before.payload->'expected_run',
                                        'current_run', before.payload->'current_run')::text;
      end if;
      -- what is said is what is stored, never what this retry brought
      return jsonb_build_object('queued', true,
        'run_checked', coalesce(before.payload->'run_checked', to_jsonb(stored is not null)),
        'run_changed', coalesce(before.payload->'run_changed' = 'true'::jsonb,
                                p_kind = 'pause' and stored is not null and stored is distinct from cur),
        'current_run', coalesce(before.payload->'current_run', to_jsonb(cur)));
    end if;
    -- A pause is never refused for its run: buying on after "I pressed Pause" is worse than pausing another run,
    -- which sells nothing and is undone with Resume. The answer says that it was another one.
    -- "Sell everything" is refused only for a run known to be another one, never because the id cannot be read.
    if (p_kind in ('resume', 'set_level') and expected is null)
       or (p_kind <> 'pause' and expected is not null and expected is distinct from cur) then
      raise exception '%', case when expected is null then 'the run this command is meant for cannot be read'
                                else 'this command is meant for another run than the current one' end
        using errcode = 'KB412', hint = case when expected is null then 'run_unreadable' else 'run_changed' end,
          detail = jsonb_build_object('expected_run', expected, 'current_run', cur)::text;
    end if;
    pl := pl || jsonb_build_object('expected_run', expected);
  end if;
  insert into kaibot.command (idempotency_key, kind, payload)
    values (p_idem, p_kind, pl)
    on conflict (idempotency_key) do nothing;
  if named then
    return jsonb_build_object('queued', true, 'run_checked', expected is not null, 'run_changed',
                              expected is not null and expected is distinct from cur, 'current_run', cur);
  end if;
  return jsonb_build_object('queued', true);
end $$;
revoke all on function public.kb_command(text, text, jsonb) from public, anon;
grant execute on function public.kb_command(text, text, jsonb) to authenticated;

create or replace function public.kb_command_result(p_idem text) returns jsonb
language plpgsql stable security definer set search_path = '' as $$
declare c kaibot.command;
begin
  if not kaibot.is_owner() then raise exception 'not authorised' using errcode = '42501'; end if;
  select * into c from kaibot.command x where x.idempotency_key = p_idem;
  if c.id is null then return jsonb_build_object('state', 'unknown'); end if;
  return jsonb_build_object(
    'state', case when c.applied_at is null then 'waiting' when c.payload ? 'refused' then 'refused'
                  when c.payload ? 'error' then 'failed' else 'done' end,
    'kind', c.kind, 'reason', c.payload->'refused', 'message', c.payload->'error',
    'expected_run', c.payload->'expected_run', 'current_run', c.payload->'current_run',
    'run_changed', coalesce(c.payload->'run_changed' = 'true'::jsonb, false),
    'run_checked', c.payload->'run_checked');
end $$;
revoke all on function public.kb_command_result(text) from public, anon, service_role;
grant execute on function public.kb_command_result(text) to authenticated;

commit;
