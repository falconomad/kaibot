-- 0081: kb_notify_claim's one-row update gets a WHERE clause (#1465 follow-up, 14 Dec 2026).
--
-- The first live call of the notify-send Edge Function failed with
-- `kb_notify_claim: HTTP 400 ... "UPDATE requires a WHERE clause"` (code 21000): Supabase's API loads pg-safeupdate,
-- which refuses an UPDATE with no WHERE for API callers, and 0074's `update kaibot.notify_config set last_claim_at = t;`
-- had none. The fix is `where true` on that one statement; the body is otherwise 0074's, word for word.
--
-- Additive: create or replace function only (owner, rights and search_path unchanged). No delete, drop or truncate.
-- Any time, also while the engine runs (the engine never calls it).
-- Check: select pg_get_functiondef('public.kb_notify_claim(integer)'::regprocedure) like '%last_claim_at = t where true%';  -- true
begin;

-- #1519 (audit 6 B6-3): refuses to run over a database that already has a later migration, so re-running this
-- file can never put back older function bodies (docs/ops/migrations_pending.md, "Never").
do $kb_level$
declare lvl integer;
begin
  if to_regprocedure('public.kb_schema_level()') is not null then
    execute 'select public.kb_schema_level()' into lvl;
    if lvl > 81 then
      raise exception '0081 is older than this database (schema level %): an applied migration is never run again (#1519)', lvl;
    end if;
  end if;
end
$kb_level$;
CREATE OR REPLACE FUNCTION public.kb_notify_claim(p_limit integer DEFAULT 100)
 RETURNS jsonb
 LANGUAGE plpgsql
 SECURITY DEFINER
 SET search_path TO ''
AS $function$
declare
  t timestamptz := now();
  out jsonb;
begin
  update kaibot.notify_config set last_claim_at = t where true;
  update kaibot.notify_delivery dl set status = 'expired', done_at = t
    from kaibot.notify_message m
   where m.id = dl.message_id and dl.status in ('pending', 'sending') and m.expires_at < t;
  update kaibot.notify_delivery set status = 'pending'
   where status = 'sending' and claimed_at < t - interval '5 minutes' and attempts < 5;
  with picked as (
    select dl.id from kaibot.notify_delivery dl
     where dl.status = 'pending' and dl.not_before <= t and dl.attempts < 5
     order by dl.not_before, dl.id limit greatest(1, least(coalesce(p_limit, 100), 500))
     for update skip locked),
  upd as (
    update kaibot.notify_delivery dl set status = 'sending', attempts = dl.attempts + 1, claimed_at = t
      from picked where dl.id = picked.id returning dl.id, dl.message_id, dl.device_id)
  select coalesce(jsonb_agg(jsonb_build_object(
           'id', u.id, 'channel', d.channel, 'endpoint', d.endpoint, 'p256dh', d.p256dh, 'auth', d.auth,
           'title', m.title, 'body', m.body, 'url', m.url, 'tag', m.tag, 'category', m.category,
           'ttl', greatest(60, least(86400, coalesce(extract(epoch from (m.expires_at - t))::int, 86400))),
           'urgency', case when m.category in ('safety', 'test', 'reminder') then 'high' else 'normal' end)
           order by u.id), '[]'::jsonb) into out
    from upd u join kaibot.notify_message m on m.id = u.message_id join kaibot.notify_device d on d.id = u.device_id;
  return out;
end $function$;
commit;
