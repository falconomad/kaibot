-- 0111 (backend-quant, 22 Dec 2026; #1999): a new main run names the run it replaces, and a profile's level change names
-- its run. After 0110 (its helpers and kb_command_result), 0103 (kb_new_run, kb_profile_save) and 0108
-- (kb_side_run_promote). Refused without 0110.
--
-- Status (applied or pending): docs/ops/migrations_pending.md.
--
-- Why. A new main run, also a promoted side run, sells and ends whatever run is current when the engine takes the
-- command, so a stale screen could end a run nobody meant. And a level change queued by a profile save did not say which
-- run it was for.
--
-- What changes.
--   public.kb_new_run(..., p_profile, p_replaces) and public.kb_side_run_promote(..., p_replaces): one more overload each,
--     beside today's, which are unchanged. The new argument has no default, so today's calls stay unambiguous.
--     p_replaces is the run on the page (a whole number, or its digits) or "none". Another run is current (or any, for
--     "none"): KB412, hint 'run_changed', nothing queued; a named run that is over with no run current is accepted, as the
--     engine does. Another new run already waits: 'run_waiting' (a promoted side run then stays active). Null or unreadable: KB412, 'run_unreadable'. Detail
--     {expected_run, current_run}. Else today's function runs, and its command carries `expected_run`, which the engine
--     checks again. The same p_idem again gets its first answer, from the stored command; with other content or
--     another run it is refused (hint 'key_used'). The outcome: 0110's kb_command_result(p_idem).
--   public.kb_profile_save: 0103's function; its level change carries `expected_run`, the profile's active run (not when
--     the newest waiting new run is this profile's own: the change is then for that one, as in 0103). The answer also has
--     `level_command`, the key to ask kb_command_result with.
--   Trigger command_promotion_refused on kaibot.command: the engine refuses a named promotion because of the run, so the
--     side run is active again, with its book and days as they were (the command carries `side_run_id`).
--   Trigger side_run_place on kaibot.side_run: a side run whose promotion waits still counts for the limits (one per
--     profile, five in all), so that coming back never breaks them.
--   kaibot.new_run_check, new_run_stored, new_run_names   helpers, no API role.
-- No table, constraint or existing row changes. An older engine ignores the names (today's behaviour).
--
-- Changes trading behaviour only for a command that names a run. Any time (the engine reads kaibot.command every loop).
--
-- Check after applying (read-only):
--   select count(*) from pg_proc where proname in ('kb_new_run', 'kb_side_run_promote');                       -- 5
--   select has_function_privilege('anon', 'public.kb_new_run(numeric, text, text, bigint, jsonb)', 'execute'); -- false
--   select count(*) from pg_trigger where tgname in ('command_promotion_refused', 'side_run_place');           -- 2
--   select prosrc like '%level_command%' from pg_proc where proname = 'kb_profile_save';                       -- true

begin;

-- #1519 (audit 6 B6-3): refuses to run over a database that already has a later migration, so re-running this
-- file can never put back older function bodies (docs/ops/migrations_pending.md, "Never").
do $kb_level$
declare lvl integer;
begin
  if to_regprocedure('public.kb_schema_level()') is not null then
    execute 'select public.kb_schema_level()' into lvl;
    if lvl > 111 then
      raise exception '0111 is older than this database (schema level %): an applied migration is never run again (#1519)', lvl;
    end if;
  end if;
end
$kb_level$;

set local lock_timeout = '5s';  -- audit 8 O8-9 (#2040): the triggers lock kaibot.command and kaibot.side_run.
-- Behind a long reader every later read would queue: after 5 s the file fails, nothing changed; run it again

do $kb_need$
begin
  if to_regprocedure('kaibot.command_run_id(jsonb)') is null or to_regclass('kaibot.side_run') is null then
    raise exception '0111 needs 0108 and 0110: apply them first';
  end if;
end
$kb_need$;

-- may a new main run replace the run the page names? {again, run_checked, run_changed, current_run, stored}: `again`, this
-- p_idem has its command already (`stored`, its payload) with the same content (p_same) and name; else it is refused
create or replace function kaibot.new_run_check(p_idem text, p_replaces jsonb, p_same jsonb) returns jsonb
language plpgsql volatile security definer set search_path = '' as $$
declare
  none boolean := coalesce(p_replaces = '"none"'::jsonb, false);
  expected jsonb := case when none then p_replaces else to_jsonb(kaibot.command_run_id(p_replaces)) end;
  stored jsonb;
  cur bigint;
  over boolean;
  before kaibot.command;
begin
  perform pg_advisory_xact_lock(hashtextextended('kb_command:' || p_idem, 0));  -- 0110's: one press at a time per key
  perform pg_advisory_xact_lock(hashtext('kaibot.new_run'));  -- and of two named starts the second sees the first
  cur := kaibot.current_run_id();
  select * into before from kaibot.command c where c.idempotency_key = p_idem;
  if before.id is not null then
    stored := nullif(before.payload->'expected_run', 'null'::jsonb);
    if before.kind <> 'new_run' or stored is distinct from expected
       or exists (select 1 from jsonb_each(p_same) e
                   where coalesce(before.payload->e.key, 'null'::jsonb) is distinct from e.value) then
      raise exception 'this key belongs to another command (%): nothing new was queued', before.kind
        using errcode = 'KB412', hint = 'key_used',
          detail = jsonb_build_object('kind', before.kind, 'expected_run', stored, 'current_run', cur)::text;
    end if;
    if before.payload ? 'refused' then
      raise exception 'the engine refused this command' using errcode = 'KB412', hint = before.payload->>'refused',
        detail = jsonb_build_object('expected_run', stored, 'current_run', before.payload->'current_run')::text;
    end if;
    return jsonb_build_object('again', true, 'stored', before.payload,
      'run_checked', coalesce(before.payload->'run_checked', to_jsonb(stored is not null)),
      'run_changed', coalesce(before.payload->'run_changed' = 'true'::jsonb, false),
      'current_run', coalesce(before.payload->'current_run', to_jsonb(cur)));
  end if;
  if expected is null then
    raise exception 'the run to replace cannot be read' using errcode = 'KB412', hint = 'run_unreadable',
      detail = jsonb_build_object('expected_run', null, 'current_run', cur)::text;
  end if;
  -- the engine takes the waiting one first, and this one would then name a run that is over
  if exists (select 1 from kaibot.command c where c.kind = 'new_run' and c.applied_at is null) then
    raise exception 'another new run is waiting to start: nothing new was queued' using errcode = 'KB412',
      hint = 'run_waiting', detail = jsonb_build_object('expected_run', expected, 'current_run', cur)::text;
  end if;
  -- the engine's rule: the named run is over and no other is current, so nothing is sold that was not meant
  over := cur is null and not none and exists (
    select 1 from kaibot.run r where r.id = kaibot.command_run_id(p_replaces) and r.status in ('ended', 'stopped'));
  if not over and expected is distinct from coalesce(to_jsonb(cur), '"none"'::jsonb) then
    raise exception 'the current run is not the one this new run was to replace' using errcode = 'KB412',
      hint = 'run_changed', detail = jsonb_build_object('expected_run', expected, 'current_run', cur)::text;
  end if;
  return jsonb_build_object('again', false, 'run_checked', true, 'run_changed', false, 'current_run', cur);
end $$;

-- the answer to a repeated press, from the stored command, in the words of today's kb_new_run
create or replace function kaibot.new_run_stored(p_stored jsonb) returns jsonb
language sql immutable security definer set search_path = '' as $$
  select jsonb_build_object('queued', true) || case when p_stored->>'profile_id' is null then '{}'::jsonb else
    jsonb_build_object('profile_id', p_stored->'profile_id', 'profile_version', p_stored->'profile_version',
                       'level', p_stored->'level') end;
$$;

-- writes the name (and the side run it promotes) on the command queued in this same transaction: the engine never sees
-- it without
create or replace function kaibot.new_run_names(p_idem text, p_replaces jsonb, p_side bigint) returns void
language sql volatile security definer set search_path = '' as $$
  update kaibot.command set payload = payload || jsonb_build_object('expected_run',
      case when p_replaces = '"none"'::jsonb then p_replaces else to_jsonb(kaibot.command_run_id(p_replaces)) end)
      || case when p_side is null then '{}'::jsonb else jsonb_build_object('side_run_id', p_side) end
   where idempotency_key = p_idem and kind = 'new_run' and applied_at is null;
$$;
revoke all on function kaibot.new_run_check(text, jsonb, jsonb), kaibot.new_run_stored(jsonb),
  kaibot.new_run_names(text, jsonb, bigint)
  from public, anon, authenticated, service_role;

-- The engine refused a promotion because of the run (run_changed, run_unreadable) or because the command had waited too
-- long (too_old, a coming engine release): it checks that before it begins,
-- so nothing was sold or started, and the side run goes on. Its book, its days and its last session were never touched;
-- the evening job plays the sessions it missed, in order, as after any missed evening. No row of kaibot.run is made or
-- changed. A command that failed or was refused for something else changes nothing here, as before.
-- An error in here never keeps the engine from marking its command (a command left pending would block buys).
create or replace function kaibot.side_run_promotion_refused() returns trigger
language plpgsql security definer set search_path = '' as $$
begin
  begin
    update kaibot.side_run s set status = 'active', finished_at = null, end_reason = null, note_at = now(),
        note = case new.payload->>'refused' when 'too_old' then 'not made the main run: the request had waited too long'
               else 'not made the main run: the main run had changed' end
     where s.id = (old.payload->>'side_run_id')::bigint and s.status = 'promoted';
  exception when others then
    raise warning 'side run % could not be given back: %', old.payload->>'side_run_id', sqlerrm;
  end;
  return null;
end $$;
create or replace trigger command_promotion_refused after update of applied_at on kaibot.command
  for each row when (old.kind = 'new_run' and old.applied_at is null and new.applied_at is not null
                     and old.payload ? 'side_run_id' and new.payload->>'refused' in ('run_changed', 'run_unreadable', 'too_old'))
  execute function kaibot.side_run_promotion_refused();

-- while its promotion waits a side run keeps its place: it can come back, and then neither as a second side run of its
-- profile nor as a sixth. The same two limits as kb_side_run_start, which counts the active ones only
create or replace function kaibot.side_run_place() returns trigger
language plpgsql security definer set search_path = '' as $$
declare same int; every int;
begin
  select count(*) filter (where s.profile_id = new.profile_id), count(*) filter (where s.owner = new.owner)
    into same, every from kaibot.side_run s
   where s.status = 'active' or (s.status = 'promoted' and exists (
     select 1 from kaibot.command c where c.kind = 'new_run' and c.applied_at is null
        and c.payload->>'side_run_id' = s.id::text));
  if same > 0 then
    raise exception 'this profile''s side run is active or waits to become the main run' using errcode = '55000',
      hint = 'profile';
  elsif every >= 5 then
    raise exception 'at most 5 side runs at once, with one that waits to become the main run' using errcode = '54000';
  end if;
  return new;
end $$;
create or replace trigger side_run_place before insert on kaibot.side_run
  for each row execute function kaibot.side_run_place();
revoke all on function kaibot.side_run_promotion_refused(), kaibot.side_run_place()
  from public, anon, authenticated, service_role;

create or replace function public.kb_new_run(p_amount numeric, p_level text, p_idem text, p_profile bigint,
                                             p_replaces jsonb) returns jsonb
language plpgsql volatile security definer set search_path = '' as $$
declare chk jsonb; ans jsonb;
begin
  if not kaibot.is_owner() then raise exception 'not authorised' using errcode = '42501'; end if;
  chk := kaibot.new_run_check(p_idem, p_replaces, jsonb_build_object('amount_usd', p_amount, 'profile_id', p_profile)
    || case when p_level is null then '{}'::jsonb else jsonb_build_object('level', p_level) end);
  if (chk->>'again')::boolean then
    return kaibot.new_run_stored(chk->'stored') || (chk - 'again' - 'stored');
  end if;
  if p_profile is null then
    if p_level is null then raise exception 'unknown level'; end if;
    ans := public.kb_new_run(p_amount, p_level, p_idem);
  else
    ans := public.kb_new_run(p_amount, p_level, p_idem, p_profile);
  end if;
  perform kaibot.new_run_names(p_idem, p_replaces, null);
  return ans || (chk - 'again');
end $$;

create or replace function public.kb_side_run_promote(p_id bigint, p_idem text, p_confirm text, p_replaces jsonb)
returns jsonb
language plpgsql volatile security definer set search_path = '' as $$
declare chk jsonb; ans jsonb;
begin
  if not kaibot.is_owner() then raise exception 'not authorised' using errcode = '42501'; end if;
  chk := kaibot.new_run_check(p_idem, p_replaces, '{}'::jsonb);  -- the side run itself: checked by the call below
  ans := public.kb_side_run_promote(p_id, p_idem, p_confirm);
  if (chk->>'again')::boolean then
    ans := ans || jsonb_build_object('new_run', kaibot.new_run_stored(chk->'stored'));
  else
    perform kaibot.new_run_names(p_idem, p_replaces, p_id);
  end if;
  return ans || (chk - 'again' - 'stored');
end $$;

-- 0103's kb_profile_save; only the queued level change differs
create or replace function public.kb_profile_save(p_id bigint, p_kind text, p_name text, p_settings jsonb, p_idem text,
                                                  p_base_version integer default null, p_confirm text default null)
returns jsonb
language plpgsql security definer set search_path = '' as $$
declare
  uid uuid := (select auth.uid());
  p kaibot.run_profile;
  prev kaibot.run_profile_version;
  nm text := btrim(coalesce(p_name, ''));
  s jsonb;
  off text[];
  prev_off text[];
  prev_eff jsonb;
  eff jsonb;
  ver int;
  changed boolean := false;
  queued boolean := false;
  run_id bigint;
  waiting text;
  for_run boolean;
  named jsonb := '{}'::jsonb;
  f record;
begin
  if not kaibot.is_owner() then raise exception 'not authorised' using errcode = '42501'; end if;
  if p_idem is null or length(p_idem) < 8 or length(p_idem) > 100 then
    perform kaibot.run_profile_bad('idem', 'idempotency key required');
  end if;
  -- the same click again: answer what it saved
  select v.* into prev from kaibot.run_profile_version v join kaibot.run_profile rp on rp.id = v.profile_id
   where v.idem = p_idem and rp.owner = uid;
  if prev.profile_id is not null then
    return kaibot.run_profile_json(prev.profile_id) || jsonb_build_object('saved', false, 'level_change_queued', false);
  end if;
  if length(nm) < 1 or length(nm) > 40 then perform kaibot.run_profile_bad('name', 'a name of 1 to 40 characters'); end if;
  s := kaibot.run_profile_check(p_kind, p_settings, uid);
  off := kaibot.run_profile_nets_off(p_kind, s);
  if cardinality(off) > 0 and lower(btrim(coalesce(p_confirm, ''))) <> 'turn off' then
    raise exception 'type "turn off" to save with a safety net off' using errcode = 'KB428',
      hint = array_to_string(off, ',');
  end if;
  if exists (select 1 from kaibot.run_profile o where o.owner = uid and o.archived_at is null
              and lower(o.name) = lower(nm) and o.id is distinct from p_id) then
    raise exception 'another profile has this name' using errcode = '23505', hint = 'name';
  end if;

  if p_id is null then
    if (select count(*) from kaibot.run_profile o where o.owner = uid and o.archived_at is null) >= 20 then
      raise exception 'at most 20 profiles' using errcode = '54000';
    end if;
    insert into kaibot.run_profile (owner, kind, name) values (uid, p_kind, nm) returning * into p;
    prev_eff := kaibot.run_profile_effective(p_kind, '{}'::jsonb);
    ver := 1;
    changed := true;
  else
    select * into p from kaibot.run_profile where id = p_id and owner = uid and archived_at is null for update;
    if p.id is null then raise exception 'no such profile' using errcode = 'P0002'; end if;
    if p.kind <> p_kind then
      raise exception 'the kind of a profile never changes: save a new profile' using errcode = '55000';
    end if;
    prev := kaibot.run_profile_latest(p.id);
    if p_base_version is not null and p_base_version <> prev.version then
      raise exception 'the profile changed since you read it; read it again' using errcode = 'KB409',
        hint = prev.version::text;
    end if;
    prev_eff := kaibot.run_profile_effective(p.kind, prev.settings);
    ver := prev.version + 1;
    -- audit 8, E8-4: nor is the filter switched off under a run of this profile (or one waiting to start) before it
    if kaibot.run_profile_active_run(p.id) is not null or exists (select 1 from kaibot.command c
         where c.kind = 'new_run' and c.applied_at is null and c.payload->>'profile_id' = p.id::text) then
      perform kaibot.run_profile_filter_gate(p.kind, s);
    end if;
    changed := prev.settings <> s;
    if p.name <> nm then
      update kaibot.run_profile set name = nm, updated_at = now() where id = p.id returning * into p;
      if not changed then
        return kaibot.run_profile_json(p.id) || jsonb_build_object('saved', true, 'level_change_queued', false);
      end if;
    elsif not changed then
      return kaibot.run_profile_json(p.id) || jsonb_build_object('saved', false, 'level_change_queued', false);
    end if;
  end if;

  eff := kaibot.run_profile_effective(p.kind, s);
  insert into kaibot.run_profile_version (profile_id, version, settings, nets_off, idem)
    values (p.id, ver, s, off, p_idem);
  update kaibot.run_profile set updated_at = now() where id = p.id;
  insert into kaibot.run_profile_event (profile_id, version, type, detail)
    values (p.id, ver, 'profile_saved', jsonb_build_object('name', p.name, 'before', case when ver = 1 then null else prev.settings end,
                                                           'after', s));
  prev_off := case when ver = 1 then '{}'::text[] else prev.nets_off end;
  for f in select fl.key from kaibot.run_profile_field fl where fl.is_net order by fl.ord loop
    if f.key = any(off) and not (f.key = any(prev_off)) then
      insert into kaibot.run_profile_event (profile_id, version, type, detail)
        values (p.id, ver, 'safety_net_off', jsonb_build_object('key', f.key, 'before', prev_eff->f.key, 'after', eff->f.key));
    elsif f.key = any(prev_off) and not (f.key = any(off)) then
      insert into kaibot.run_profile_event (profile_id, version, type, detail)
        values (p.id, ver, 'safety_net_on', jsonb_build_object('key', f.key, 'before', prev_eff->f.key, 'after', eff->f.key));
    end if;
  end loop;

  -- Guided end to end today: the profile's active run changes level through the existing command (next session)
  run_id := kaibot.run_profile_active_run(p.id);
  -- audit 8 round 4: while a new run waits (the old book is being sold), the engine keeps every later command behind it,
  -- so a level change queued now reaches THAT run. It is queued when the newest waiting new run is this profile's own
  -- (its command froze the level before this save), and not when it is another's: that run would get this level.
  select c.payload->>'profile_id' into waiting from kaibot.command c
   where c.kind = 'new_run' and c.applied_at is null order by c.id desc limit 1;
  if found then for_run := waiting is not distinct from p.id::text; else for_run := run_id is not null; end if;
  -- 0111: otherwise the change is for the active run and names it, so that the engine refuses it when another run is
  -- current by then. Another profile's waiting new run may itself be refused: today's run then goes on, with the change.
  if run_id is not null and waiting is distinct from p.id::text then
    for_run := true;
    named := jsonb_build_object('expected_run', run_id);
  end if;
  if for_run and (prev_eff->>'level') is distinct from (eff->>'level') then
    insert into kaibot.command (idempotency_key, kind, payload)
      values ('profile:' || p_idem, 'set_level', jsonb_build_object('level', eff->>'level') || named)
      on conflict (idempotency_key) do nothing;
    queued := true;
  end if;
  return kaibot.run_profile_json(p.id) || jsonb_build_object('saved', true, 'level_change_queued', queued)
    || case when queued then jsonb_build_object('level_command', 'profile:' || p_idem) else '{}'::jsonb end;
end $$;

revoke all on function public.kb_new_run(numeric, text, text, bigint, jsonb) from public, anon, service_role;
revoke all on function public.kb_side_run_promote(bigint, text, text, jsonb) from public, anon, service_role;
grant execute on function public.kb_new_run(numeric, text, text, bigint, jsonb) to authenticated;
grant execute on function public.kb_side_run_promote(bigint, text, text, jsonb) to authenticated;

commit;
