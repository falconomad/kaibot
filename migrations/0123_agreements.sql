-- 0123: the agreements a person accepts at sign-up (owner, 23 Dec 2026). After 0048 (re-creates its two triggers'
-- functions). Status (applied or pending): docs/ops/migrations_pending.md. Texts and how to publish: docs/legal/.
--
-- Why. An invited person is shown what kaibo is, agrees to the terms of use and gets an account. The database keeps
-- which text that was, word for word, and when, and refuses an account without it.
--
-- Nothing changes until terms are published. This file publishes none (the operator's name and address are not in the
-- repository): with no published terms the sign-up triggers do what 0048's do, every
-- account and open invite keeps working, kb_agreement_for_invite and kb_my_agreement answer required false, and the
-- daily clean-up returns at once.
--
-- What it adds.
-- 1) kaibot.agreement_text: one row per published version of 'terms', 'privacy' (the notice; informs, never agreed to)
--    and 'statements' (the five sentences before the form). Never updated or deleted: a change is a new version.
--    kaibot.agreement_publish(doc, version, body, changes) writes it, for the database's own role only. It refuses a
--    text with a {{placeholder}} left in it, and terms before the other two exist: publishing the terms switches the
--    requirement on.
-- 2) kaibot.agreement_record: who agreed to, declined or was shown which version, when (the database's clock), on which
--    app. Append-only: the one change allowed is filling in confirmed_at (the email was confirmed) and
--    account_deleted_at, once each. No IP address. The email is kept because the row outlives the account.
-- 3) kaibot.invite_admit: with terms published, the account needs user_metadata.agreement = {terms, privacy,
--    statements: the sha256 of the texts that were on screen, adult: true, app}. An old or missing one is refused.
--    kaibot.invite_redeem: fills in confirmed_at.
-- 4) public.kb_agreement_for_invite(code) (anon too): the current texts, for the holder of an open invite code only,
--    word for word as they will be recorded. For any other code: {required, ok: false}.
--    public.kb_legal() (anon too): the terms (their first section says who runs kaibo, with the address) and the privacy
--    notice, for the public sign-in page (owner, 23 Dec 2026). Null until terms are published.
--    public.kb_my_agreement(), kb_agreement_accept(sha, adult, app), kb_agreement_decline(sha, app): a member's own
--    agreement, and the answer to changed terms. Declining keeps the version agreed before; silence is recorded nowhere.
--    public.kb_account_delete(): a member deletes their own account, never the owner's or a helper's.
-- 5) kaibot.agreement_purge(), daily by pg_cron: what the privacy notice promises. Records go after the end of the third
--    year after the account's deletion; unused invites after 90 days; an account that never
--    became a member's, with its records, a day after its invite expired (until then its email could not be invited again).
--
-- Not changed: the invite cap, codes and seats; the owner's and the helpers' accounts (they are never asked).
-- One transaction. No drop or truncate. The deletes are in kb_account_delete and agreement_purge only. The engine
-- never reads or writes any of these tables: any time. tests/test_agreements_sql.py.
--
-- Check after applying (read-only):
--   select count(*) from kaibot.agreement_text;                                                        -- 0
--   select public.kb_agreement_for_invite('0000-0000-0000-0000');       -- {"ok": false, "docs": null, "required": false}
--   select public.kb_legal() is null;                                                                 -- true
--   select has_table_privilege('authenticated', 'kaibot.agreement_record', 'select');                 -- false
--   select has_function_privilege('authenticated', 'kaibot.agreement_publish(text, text, text, jsonb)', 'execute'); -- false
--   select has_function_privilege('anon', 'public.kb_account_delete()', 'execute');                   -- false
--   select count(*) from pg_proc where proname in ('invite_admit', 'invite_redeem') and prosrc like '%0123%'
--      and prosrc like '%admitted_id = new.id%';                                                      -- 2
--   select schedule, command from cron.job where jobname = 'kaibot_agreement_purge';                  -- 1 row

begin;

-- #1519 (audit 6 B6-3): refuses to run over a database that already has a later migration, so re-running this
-- file can never put back older function bodies (docs/ops/migrations_pending.md, "Never").
do $kb_level$
declare lvl integer;
begin
  if to_regprocedure('public.kb_schema_level()') is not null then
    execute 'select public.kb_schema_level()' into lvl;
    if lvl > 123 then
      raise exception '0123 is older than this database (schema level %): an applied migration is never run again (#1519)', lvl;
    end if;
  end if;
end
$kb_level$;

do $guard$
begin
  if (select count(*) from pg_proc where pronamespace = 'kaibot'::regnamespace
        and proname in ('invite_admit', 'invite_redeem') and prosrc like '%admitted_id = new.id%') <> 2 then
    raise exception '0123 needs 0048 (kaibot.invite_admit and invite_redeem by admitted_id): nothing changed';
  end if;
end
$guard$;

-- ---------- 1) the texts ----------
create table if not exists kaibot.agreement_text (
  id           bigint generated always as identity primary key,
  doc          text not null check (doc in ('terms', 'privacy', 'statements')),
  version      text not null check (version ~ '^[0-9]+\.[0-9]+$'),
  lang         text not null default 'en' check (lang ~ '^[a-z]{2}$'),
  body         text not null check (length(btrim(body)) > 0 and body !~ '\{\{'),
  sha256       text not null check (sha256 ~ '^[0-9a-f]{64}$'),
  changes      jsonb not null default '[]' check (jsonb_typeof(changes) = 'array'),  -- [{title, before, after}]
  published_at timestamptz not null default now(),
  unique (doc, lang, version)
);
alter table kaibot.agreement_text enable row level security;  -- no policies: only the functions below
revoke all on kaibot.agreement_text from public, anon, authenticated;

-- ---------- 2) who agreed to what ----------
create table if not exists kaibot.agreement_record (
  id                 bigint generated always as identity primary key,
  user_id            uuid not null,  -- no foreign key: written before the account's row, kept after it is deleted
  email              text not null,
  text_id            bigint not null references kaibot.agreement_text (id),
  action             text not null check (action in ('agreed', 'declined', 'shown')),
  occasion           text not null check (occasion in ('signup', 'change')),
  app                text not null check (app in ('web', 'ios', 'android', 'unknown')),
  adult              boolean,        -- the "18 or older" box, where it was asked
  at                 timestamptz not null default now(),
  confirmed_at       timestamptz,    -- the email was confirmed (at once for a change: the person is signed in)
  account_deleted_at timestamptz
);
create index if not exists agreement_record_user on kaibot.agreement_record (user_id, id desc);
alter table kaibot.agreement_record enable row level security;  -- no policies: only the functions below
revoke all on kaibot.agreement_record from public, anon, authenticated;

create or replace function kaibot.agreement_text_fixed() returns trigger
language plpgsql set search_path = '' as $$
begin
  raise exception 'a published agreement text is never changed or deleted: publish a new version' using errcode = '42501';
end $$;

create or replace function kaibot.agreement_record_fixed() returns trigger
language plpgsql set search_path = '' as $$
begin
  if tg_op = 'UPDATE' then
    if (to_jsonb(new) - array['confirmed_at', 'account_deleted_at'])
         is not distinct from (to_jsonb(old) - array['confirmed_at', 'account_deleted_at'])
       and (old.confirmed_at is null or new.confirmed_at is not distinct from old.confirmed_at)
       and (old.account_deleted_at is null or new.account_deleted_at is not distinct from old.account_deleted_at) then
      return new;
    end if;
  elsif tg_op = 'DELETE' then
    -- never confirmed: nobody who controls the address agreed to anything, so there is nothing to prove
    if old.account_deleted_at is not null
       and (old.confirmed_at is null or kaibot.agreement_keep_until(old.account_deleted_at) <= now()) then
      return old;
    end if;
  end if;
  raise exception 'an agreement record is never changed, and deleted only when its time is up' using errcode = '42501';
end $$;

-- the end of the third year after the year of the deletion (sections 195 and 199 BGB), German time
create or replace function kaibot.agreement_keep_until(p_deleted timestamptz) returns timestamptz
language sql stable set search_path = '' as $$
  select (date_trunc('year', p_deleted at time zone 'Europe/Berlin') + interval '4 years') at time zone 'Europe/Berlin';
$$;

create or replace trigger agreement_text_fixed before update or delete on kaibot.agreement_text
  for each row execute function kaibot.agreement_text_fixed();
create or replace trigger agreement_text_kept before truncate on kaibot.agreement_text
  for each statement execute function kaibot.agreement_text_fixed();
create or replace trigger agreement_record_fixed before update or delete on kaibot.agreement_record
  for each row execute function kaibot.agreement_record_fixed();
create or replace trigger agreement_record_kept before truncate on kaibot.agreement_record
  for each statement execute function kaibot.agreement_record_fixed();

create or replace function kaibot.agreement_current(p_doc text) returns kaibot.agreement_text
language sql stable security definer set search_path = '' as $$
  select t from kaibot.agreement_text t where t.doc = p_doc and t.lang = 'en' order by t.id desc limit 1;
$$;

create or replace function kaibot.agreement_publish(p_doc text, p_version text, p_body text, p_changes jsonb default '[]')
returns kaibot.agreement_text
language plpgsql security definer set search_path = '' as $$
declare
  v kaibot.agreement_text;
begin
  perform pg_advisory_xact_lock(hashtext('kaibot.invite'));  -- no sign-up between two texts
  if p_doc = 'terms' and ((kaibot.agreement_current('privacy')).id is null
                          or (kaibot.agreement_current('statements')).id is null) then
    raise exception 'publish the privacy notice and the statements first: publishing the terms makes sign-up require all three'
      using errcode = '22023';
  end if;
  insert into kaibot.agreement_text (doc, version, body, sha256, changes)
    values (p_doc, p_version, p_body, encode(sha256(convert_to(p_body, 'UTF8')), 'hex'), coalesce(p_changes, '[]'))
    returning * into v;
  return v;
end $$;

-- one row for the terms (agreed or declined) and, with an agreement, one each for the texts shown beside them
create or replace function kaibot.agreement_note(p_user uuid, p_email text, p_action text, p_occasion text, p_app text,
                                                 p_adult boolean) returns void
language sql security definer set search_path = '' as $$
  insert into kaibot.agreement_record (user_id, email, text_id, action, occasion, app, adult, confirmed_at)
  select p_user, p_email, (kaibot.agreement_current(d)).id, case when d = 'terms' then p_action else 'shown' end, p_occasion,
         case when p_app in ('web', 'ios', 'android') then p_app else 'unknown' end,
         case when d = 'terms' then p_adult end, case when p_occasion = 'change' then now() end
    from unnest(array['terms', 'privacy', 'statements']) d
   where d = 'terms' or (d = 'privacy' and p_action = 'agreed') or p_occasion = 'signup';
$$;

-- ---------- 3) sign-up: 0048's bodies, with the blocks marked 0123 ----------
create or replace function kaibot.invite_admit() returns trigger
language plpgsql security definer set search_path = '' as $$
declare
  v_email text := lower(btrim(coalesce(new.email, '')));
  v_id bigint;
  v_ag jsonb;
begin
  if coalesce(current_setting('kaibot.allow_direct_signup', true), '') = 'on' then return new; end if;
  -- a fresh project: the first account becomes the owner (kb_claim_owner)
  if not exists (select 1 from kaibot.owner) and not exists (select 1 from auth.users) then return new; end if;
  if v_email = '' then raise exception 'kaibot: sign-up is by invite only' using errcode = '42501'; end if;
  perform pg_advisory_xact_lock(hashtext('kaibot.invite'));
  if (select count(*) from auth.users) >= kaibot.invite_cap() then
    raise exception 'kaibot: the account limit is reached' using errcode = '42501';
  end if;
  -- the email AND the code (user_metadata.invite_code, sent by /register): knowing an invited address is not enough;
  -- a revoked or expired code admits nobody
  select i.id into v_id from kaibot.invite i
   where i.email = v_email and i.used_at is null and i.revoked_at is null and i.expires_at > now()
     and i.code = kaibot.invite_code_norm(new.raw_user_meta_data ->> 'invite_code');
  if v_id is null then
    raise exception 'kaibot: sign-up is by invite only' using errcode = '42501';
  end if;
  -- 0123: once terms are published, the account needs an agreement to the texts that are current now. With no terms
  -- published this block does nothing and sign-up is 0048's.
  if (kaibot.agreement_current('terms')).id is not null then
    v_ag := new.raw_user_meta_data -> 'agreement';
    if v_ag is null or (v_ag ->> 'adult') is distinct from 'true' or exists (
         select 1 from unnest(array['terms', 'privacy', 'statements']) d
          where (v_ag ->> d) is distinct from (kaibot.agreement_current(d)).sha256) then
      raise exception 'kaibot: the agreement is missing or out of date' using errcode = '42501';
    end if;
    perform kaibot.agreement_note(new.id, v_email, 'agreed', 'signup', v_ag ->> 'app', true);
  end if;
  -- 0048: the invite is held for this account; only its confirmation redeems it (kaibot.invite_redeem)
  update kaibot.invite set admitted_id = new.id where id = v_id;
  new.raw_user_meta_data := coalesce(new.raw_user_meta_data, '{}'::jsonb) - 'invite_code';  -- not kept on the account
  new.raw_user_meta_data := new.raw_user_meta_data - 'agreement';  -- 0123: the record is agreement_record's
  return new;
end $$;

create or replace function kaibot.invite_redeem() returns trigger
language plpgsql security definer set search_path = '' as $$
declare
  v_id bigint;
begin
  if new.email_confirmed_at is null or (tg_op = 'UPDATE' and old.email_confirmed_at is not null) then return null; end if;
  begin  -- 0123: the sign-up's agreement now belongs to someone who controls the address. Its own block: a failure
         -- here never blocks a sign-in, and changes nothing below
    update kaibot.agreement_record set confirmed_at = now() where user_id = new.id and confirmed_at is null;
  exception when others then
    raise warning 'kaibot.invite_redeem agreement: % (%)', sqlerrm, sqlstate;
  end;
  begin
    -- the invite the admit trigger held for THIS account (it checked the code), never one found by email alone;
    -- unused, unrevoked and unexpired: an expired invite is refused
    select i.id into v_id from kaibot.invite i
     where i.admitted_id = new.id and i.email = lower(btrim(coalesce(new.email, '')))
       and i.used_at is null and i.revoked_at is null and i.expires_at > now()
     order by i.created_at desc limit 1;
    if v_id is null then return null; end if;  -- the owner, a helper, an account made in SQL, a revoked or expired invite
    update kaibot.invite set used_at = now(), used_by = new.id where id = v_id;
  exception when others then
    raise warning 'kaibot.invite_redeem: % (%)', sqlerrm, sqlstate;  -- never block a sign-in
    return null;
  end;
  begin  -- its own block: a failure here keeps the invite used, and kb_profile_repair makes the profile at sign-in
    insert into kaibot.profile (user_id, name) values (new.id, kaibot.profile_name(new.raw_user_meta_data, new.email))
      on conflict (user_id) do nothing;
  exception when others then
    raise warning 'kaibot.invite_redeem profile: % (%)', sqlerrm, sqlstate;
  end;
  return null;
end $$;

-- ---------- 4) what the apps call ----------
create or replace function kaibot.agreement_json(t kaibot.agreement_text) returns jsonb
language sql stable set search_path = '' as $$
  select case when t.id is null then null else jsonb_build_object('version', t.version, 'published_at', t.published_at,
    'body', t.body, 'sha256', t.sha256, 'changes', t.changes) end;
$$;

create or replace function kaibot.agreement_docs() returns jsonb
language sql stable security definer set search_path = '' as $$
  select jsonb_object_agg(d, kaibot.agreement_json(kaibot.agreement_current(d)))
    from unnest(array['terms', 'privacy', 'statements']) d;
$$;

create or replace function public.kb_agreement_for_invite(p_code text) returns jsonb
language plpgsql stable security definer set search_path = '' as $$
declare
  v_on boolean := (kaibot.agreement_current('terms')).id is not null;
  v_ok boolean := (public.kb_invite_check(p_code) ->> 'ok')::boolean;
begin
  return jsonb_build_object('required', v_on, 'ok', v_ok, 'docs', case when v_on and v_ok then kaibot.agreement_docs() end);
end $$;

create or replace function public.kb_legal() returns jsonb
language sql stable security definer set search_path = '' as $$
  select case when (kaibot.agreement_current('terms')).id is not null then kaibot.agreement_docs() - 'statements' end;
$$;

-- the signed-in member, or a refusal: never the owner (who runs kaibo) or a helper (a program's account)
create or replace function kaibot.agreement_member() returns uuid
language plpgsql stable security definer set search_path = '' as $$
declare
  v_uid uuid := (select auth.uid());
begin
  if v_uid is null or not kaibot.mfa_ok()
     or not exists (select 1 from kaibot.profile p where p.user_id = v_uid)
     or exists (select 1 from kaibot.owner o where o.user_id = v_uid)
     or exists (select 1 from kaibot.helper h where h.user_id = v_uid) then
    raise exception 'not authorised' using errcode = '42501';
  end if;
  return v_uid;
end $$;

create or replace function public.kb_my_agreement() returns jsonb
language plpgsql stable security definer set search_path = '' as $$
declare
  v_uid uuid := kaibot.agreement_member();
  v_now kaibot.agreement_text := kaibot.agreement_current('terms');
  v_rec kaibot.agreement_record;
  v_text kaibot.agreement_text;
  v_priv kaibot.agreement_text;
begin
  select r.* into v_rec from kaibot.agreement_record r where r.user_id = v_uid and r.action = 'agreed'
   order by r.id desc limit 1;
  select t.* into v_text from kaibot.agreement_text t where t.id = v_rec.text_id;
  select t.* into v_priv from kaibot.agreement_record r join kaibot.agreement_text t on t.id = r.text_id
   where r.user_id = v_uid and r.action = 'shown' and t.doc = 'privacy' order by r.id desc limit 1;
  return jsonb_build_object(
    'required', v_now.id is not null,
    'ask', v_now.id is not null and v_rec.text_id is distinct from v_now.id
           and (v_rec.id is null or not exists (select 1 from kaibot.agreement_record r
                                                 where r.user_id = v_uid and r.text_id = v_now.id and r.action = 'declined')),
    'agreed', case when v_rec.id is not null then kaibot.agreement_json(v_text) || jsonb_build_object('at', v_rec.at) end,
    'privacy', kaibot.agreement_json(v_priv),
    -- what changed since the version THEY agreed to, each with the version it came in. If one of those versions names no
    -- change, the list would be incomplete: it is then empty, and the page shows the whole text
    'docs', case when v_now.id is not null then jsonb_set(kaibot.agreement_docs(), '{terms,changes}', (
       select case when count(*) = 0 or bool_or(jsonb_array_length(t.changes) = 0) then '[]'::jsonb
                   else (select jsonb_agg(c || jsonb_build_object('version', n.version) order by n.id, k)
                           from kaibot.agreement_text n, jsonb_array_elements(n.changes) with ordinality x(c, k)
                          where n.doc = 'terms' and n.lang = 'en' and n.id > v_rec.text_id) end
         from kaibot.agreement_text t where t.doc = 'terms' and t.lang = 'en' and t.id > v_rec.text_id)) end);
end $$;

create or replace function public.kb_agreement_accept(p_sha256 text, p_adult boolean default null, p_app text default null)
returns jsonb
language plpgsql security definer set search_path = '' as $$
declare
  v_uid uuid := kaibot.agreement_member();
  v_now kaibot.agreement_text;
  v_last bigint;
begin
  perform pg_advisory_xact_lock(hashtext('kaibot.invite'));  -- a second tap, or a text published this moment, waits
  v_now := kaibot.agreement_current('terms');
  if v_now.id is null or p_sha256 is distinct from v_now.sha256 then
    raise exception 'the terms have changed since this page was opened: read them again' using errcode = '22023';
  end if;
  select r.text_id into v_last from kaibot.agreement_record r where r.user_id = v_uid and r.action = 'agreed'
   order by r.id desc limit 1;
  if v_last is null and p_adult is not true then
    raise exception 'accounts are for people aged 18 or over' using errcode = '22023';
  end if;
  if v_last is distinct from v_now.id then
    perform kaibot.agreement_note(v_uid, (select lower(u.email) from auth.users u where u.id = v_uid), 'agreed', 'change',
                                  p_app, p_adult);
  end if;
  return public.kb_my_agreement();
end $$;

create or replace function public.kb_agreement_decline(p_sha256 text, p_app text default null) returns jsonb
language plpgsql security definer set search_path = '' as $$
declare
  v_uid uuid := kaibot.agreement_member();
  v_now kaibot.agreement_text;
begin
  perform pg_advisory_xact_lock(hashtext('kaibot.invite'));
  v_now := kaibot.agreement_current('terms');
  if v_now.id is null or p_sha256 is distinct from v_now.sha256 then
    raise exception 'the terms have changed since this page was opened: read them again' using errcode = '22023';
  end if;
  if not exists (select 1 from kaibot.agreement_record r where r.user_id = v_uid and r.action = 'agreed') then
    raise exception 'there is no earlier version to keep' using errcode = '22023';
  end if;
  if not exists (select 1 from kaibot.agreement_record r
                  where r.user_id = v_uid and r.text_id = v_now.id and r.action in ('agreed', 'declined')) then
    perform kaibot.agreement_note(v_uid, (select lower(u.email) from auth.users u where u.id = v_uid), 'declined', 'change',
                                  p_app, null);
  end if;
  return public.kb_my_agreement();
end $$;

create or replace function public.kb_account_delete() returns boolean
language plpgsql security definer set search_path = '' as $$
declare
  v_uid uuid := kaibot.agreement_member();
begin
  perform pg_advisory_xact_lock(hashtext('kaibot.invite'));
  update kaibot.agreement_record r set account_deleted_at = now(), confirmed_at = coalesce(r.confirmed_at, u.email_confirmed_at)
    from auth.users u where u.id = v_uid and r.user_id = v_uid and r.account_deleted_at is null;
  delete from kaibot.invite where used_by = v_uid or admitted_id = v_uid;
  delete from auth.users where id = v_uid;  -- the profile, sessions and sign-in data go with it
  return true;
end $$;

-- ---------- 5) what the privacy notice promises, once it is published ----------
create or replace function kaibot.agreement_purge() returns text
language plpgsql security definer set search_path = '' as $$
declare
  n_acc int; n_inv int; n_rec int;
begin
  if (kaibot.agreement_current('terms')).id is null then return 'no terms published'; end if;
  perform pg_advisory_xact_lock(hashtext('kaibot.invite'));
  -- a confirmation that kaibot.invite_redeem could not note, so that no member's record counts as unconfirmed below
  update kaibot.agreement_record r set confirmed_at = u.email_confirmed_at from auth.users u
   where u.id = r.user_id and r.confirmed_at is null and u.email_confirmed_at is not null;
  delete from auth.users u using kaibot.invite i
   where i.admitted_id = u.id and i.used_at is null and i.expires_at < now() - interval '1 day'  -- a link lasts an hour
     and not exists (select 1 from kaibot.profile p where p.user_id = u.id)
     and not exists (select 1 from kaibot.owner o where o.user_id = u.id)
     and not exists (select 1 from kaibot.helper h where h.user_id = u.id);
  get diagnostics n_acc = row_count;
  delete from kaibot.invite i
   where (i.used_at is null and i.created_at < now() - interval '90 days')
      or (i.used_at is not null and i.used_by is null);  -- its account was deleted
  get diagnostics n_inv = row_count;
  -- an account deleted outside kb_account_delete (the Supabase page, or just above)
  update kaibot.agreement_record r set account_deleted_at = now()
   where r.account_deleted_at is null and not exists (select 1 from auth.users u where u.id = r.user_id);
  delete from kaibot.agreement_record r
   where r.account_deleted_at is not null
     and (r.confirmed_at is null or kaibot.agreement_keep_until(r.account_deleted_at) <= now());
  get diagnostics n_rec = row_count;
  return format('unfinished accounts %s, invites %s, records %s', n_acc, n_inv, n_rec);
end $$;

select cron.schedule('kaibot_agreement_purge', '17 3 * * *', $job$select kaibot.agreement_purge()$job$);

revoke all on function kaibot.agreement_text_fixed(), kaibot.agreement_record_fixed(),
  kaibot.agreement_keep_until(timestamptz), kaibot.agreement_current(text),
  kaibot.agreement_publish(text, text, text, jsonb), kaibot.agreement_note(uuid, text, text, text, text, boolean),
  kaibot.agreement_json(kaibot.agreement_text), kaibot.agreement_docs(), kaibot.agreement_member(),
  kaibot.agreement_purge(), kaibot.invite_admit(), kaibot.invite_redeem() from public, anon, authenticated, service_role;
revoke all on function public.kb_agreement_for_invite(text), public.kb_legal(), public.kb_my_agreement(),
  public.kb_agreement_accept(text, boolean, text), public.kb_agreement_decline(text, text), public.kb_account_delete()
  from public, anon;
grant execute on function public.kb_agreement_for_invite(text), public.kb_legal() to anon, authenticated;
grant execute on function public.kb_my_agreement(), public.kb_agreement_accept(text, boolean, text),
  public.kb_agreement_decline(text, text), public.kb_account_delete() to authenticated;
revoke all on kaibot.agreement_text, kaibot.agreement_record from service_role;

commit;
