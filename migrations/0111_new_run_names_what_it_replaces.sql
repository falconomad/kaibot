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
--     "none"): KB412, hint 'run_changed', nothing queued. Null or unreadable: KB412, 'run_unreadable'. Detail
--     {expected_run, current_run}. Else today's function runs, and its command carries `expected_run`, which the engine
--     checks again. The same p_idem again gets its first answer. The outcome: 0110's kb_command_result(p_idem).
--   public.kb_profile_save: 0103's function; its level change carries `expected_run`, the profile's active run (not when
--     the newest waiting new run is this profile's own: the change is then for that one, as today). The answer also has
--     `level_command`, the key to ask kb_command_result with.
--   kaibot.new_run_check, kaibot.new_run_names   helpers, no API role.
-- No table, constraint, trigger or existing row changes. An older engine ignores the names (today's behaviour).
--
-- Changes trading behaviour only for a command that names a run. Any time (the engine reads kaibot.command every loop).
--
-- Check after applying (read-only):
--   select count(*) from pg_proc where proname in ('kb_new_run', 'kb_side_run_promote');                       -- 5
--   select has_function_privilege('anon', 'public.kb_new_run(numeric, text, text, bigint, jsonb)', 'execute'); -- false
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

do $kb_need$
begin
  if to_regprocedure('kaibot.command_run_id(jsonb)') is null or to_regclass('kaibot.side_run') is null then
    raise exception '0111 needs 0108 and 0110: apply them first';
  end if;
end
$kb_need$;

-- may a new main run replace the run the page names? {current_run, again}: `again`, the same p_idem was seen before
create or replace function kaibot.new_run_check(p_idem text, p_replaces jsonb) returns jsonb
language plpgsql stable security definer set search_path = '' as $$
declare
  none boolean := coalesce(p_replaces = '"none"'::jsonb, false);
  expected bigint := kaibot.command_run_id(p_replaces);
  cur bigint := kaibot.current_run_id();
  before kaibot.command;
begin
  select * into before from kaibot.command c where c.idempotency_key = p_idem;
  if before.id is not null then
    if before.payload ? 'refused' then
      raise exception 'the engine refused this command' using errcode = 'KB412', hint = before.payload->>'refused',
        detail = jsonb_build_object('expected_run', before.payload->'expected_run',
                                    'current_run', before.payload->'current_run')::text;
    end if;
    return jsonb_build_object('current_run', cur, 'again', true);
  end if;
  if (not none and expected is null) or (none and cur is not null) or (not none and expected is distinct from cur) then
    raise exception '%', case when not none and expected is null then 'the run to replace cannot be read'
                              else 'the current run is not the one this new run was to replace' end
      using errcode = 'KB412',
        hint = case when not none and expected is null then 'run_unreadable' else 'run_changed' end,
        detail = jsonb_build_object('expected_run', case when none then p_replaces else to_jsonb(expected) end,
                                    'current_run', cur)::text;
  end if;
  return jsonb_build_object('current_run', cur, 'again', false);
end $$;

-- writes the name on the command queued in this same transaction (the engine never sees it without)
create or replace function kaibot.new_run_names(p_idem text, p_replaces jsonb) returns void
language sql volatile security definer set search_path = '' as $$
  update kaibot.command set payload = payload || jsonb_build_object('expected_run',
      case when p_replaces = '"none"'::jsonb then p_replaces else to_jsonb(kaibot.command_run_id(p_replaces)) end)
   where idempotency_key = p_idem and kind = 'new_run' and applied_at is null;
$$;
revoke all on function kaibot.new_run_check(text, jsonb), kaibot.new_run_names(text, jsonb)
  from public, anon, authenticated, service_role;

create or replace function public.kb_new_run(p_amount numeric, p_level text, p_idem text, p_profile bigint,
                                             p_replaces jsonb) returns jsonb
language plpgsql volatile security definer set search_path = '' as $$
declare chk jsonb; ans jsonb;
begin
  if not kaibot.is_owner() then raise exception 'not authorised' using errcode = '42501'; end if;
  chk := kaibot.new_run_check(p_idem, p_replaces);
  if p_profile is null then
    if p_level is null then raise exception 'unknown level'; end if;
    ans := public.kb_new_run(p_amount, p_level, p_idem);
  else
    ans := public.kb_new_run(p_amount, p_level, p_idem, p_profile);
  end if;
  if not (chk->>'again')::boolean then perform kaibot.new_run_names(p_idem, p_replaces); end if;
  return ans || jsonb_build_object('run_checked', true, 'run_changed', false, 'current_run', chk->'current_run');
end $$;

create or replace function public.kb_side_run_promote(p_id bigint, p_idem text, p_confirm text, p_replaces jsonb)
returns jsonb
language plpgsql volatile security definer set search_path = '' as $$
declare chk jsonb; ans jsonb;
begin
  if not kaibot.is_owner() then raise exception 'not authorised' using errcode = '42501'; end if;
  chk := kaibot.new_run_check(p_idem, p_replaces);
  ans := public.kb_side_run_promote(p_id, p_idem, p_confirm);
  if not (chk->>'again')::boolean then perform kaibot.new_run_names(p_idem, p_replaces); end if;
  return ans || jsonb_build_object('run_checked', true, 'run_changed', false, 'current_run', chk->'current_run');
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
  if run_id is not null and (prev_eff->>'level') is distinct from (eff->>'level') then
    -- 0111: the change is for this run and is refused when another one is current by the time the engine takes it. Not
    -- named when the newest waiting new run is this profile's own: queued behind it, the change is for that new run.
    select c.payload->>'profile_id' into waiting from kaibot.command c
     where c.kind = 'new_run' and c.applied_at is null order by c.id desc limit 1;
    if waiting is distinct from p.id::text then named := jsonb_build_object('expected_run', run_id); end if;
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
