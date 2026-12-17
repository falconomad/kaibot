-- 0091: the dashboard's "Send a test notification" pokes the sender at once, and says when it could not (#1588, audit 6
-- B6-6).
--
-- Status (applied or pending): docs/ops/migrations_pending.md.
-- Production migrations are the stakeholder's (or Product on his word). After 0074 (it replaces 0074's
-- `kaibot.notify_poke(timestamptz)` and `public.kb_notify_test(text)`); independent of 0081 and 0090. Any time, also
-- while the engine runs (the engine never calls either).
--
-- Why. Supabase's API loads pg-safeupdate, which refuses an UPDATE without WHERE (0081 fixed `kb_notify_claim` for
-- that). `kaibot.notify_poke` has the same one-row update of `kaibot.notify_config`; called from the dashboard
-- (`kb_notify_test`) it fails, its handler returns null, and the rollback of the block also drops the HTTP call
-- just queued. The owner's test then waits for the next cron minute (cron does not load the extension), or for ever
-- when cron is not running, while the function answered `{"ok": true}`.
--
-- What changes: the update gets `where true` (the table has one row); `kb_notify_test` adds `poked` (false when the
-- poke could not be queued) to its answer. Both bodies are otherwise 0074's; owner, rights, search_path unchanged
-- (`create or replace` keeps the grants). No row, table or delete, drop or truncate. Changes no trading behaviour.
--
-- Check after applying (read-only):
--   select prosrc like '%last_poke_at = coalesce(p_now, now()) where true%' from pg_proc where proname = 'notify_poke'; -- true
--   select prosrc like '%''poked'', poked%' from pg_proc where proname = 'kb_notify_test';                              -- true
--   select has_function_privilege('anon', 'public.kb_notify_test(text)', 'execute');                                     -- false

begin;

-- #1519 (audit 6 B6-3): refuses to run over a database that already has a later migration, so re-running this
-- file can never put back older function bodies (docs/ops/migrations_pending.md, "Never").
do $kb_level$
declare lvl integer;
begin
  if to_regprocedure('public.kb_schema_level()') is not null then
    execute 'select public.kb_schema_level()' into lvl;
    if lvl > 91 then
      raise exception '0091 is older than this database (schema level %): an applied migration is never run again (#1519)', lvl;
    end if;
  end if;
end
$kb_level$;

create or replace function kaibot.notify_poke(p_now timestamptz default null) returns bigint
language plpgsql security definer set search_path = '' as $$
declare
  url text := (select c.sender_url from kaibot.notify_config c);
  rid bigint;
begin
  if url is null or url !~ '^https://[^[:space:]]+$' then
    return null;
  end if;
  rid := net.http_post(url := url, body := '{}'::jsonb, headers := '{"Content-Type": "application/json"}'::jsonb,
                       timeout_milliseconds := 30000);
  update kaibot.notify_config set last_poke_at = coalesce(p_now, now()) where true;  -- pg-safeupdate (0081)
  return rid;
exception when others then
  return null;  -- a poke that cannot be queued is tried again at the next tick
end $$;

create or replace function public.kb_notify_test(p_endpoint text default null) returns jsonb
language plpgsql security definer set search_path = '' as $$
declare
  dev bigint;
  mid bigint;
  n int := 0;
  poked boolean := false;
begin
  if not kaibot.is_owner() then raise exception 'not authorised' using errcode = '42501'; end if;
  if exists (select 1 from kaibot.notify_message m where m.category = 'test' and m.created_at > now() - interval '15 seconds') then
    raise exception 'one test every 15 seconds' using errcode = '22023';
  end if;
  for dev in select d.id from kaibot.notify_device d where d.user_id = (select auth.uid()) and d.active
               and (p_endpoint is null or d.endpoint = p_endpoint) loop
    mid := kaibot.notify_emit('test:' || gen_random_uuid(), 'test', 'Test from kaibo',
             'Notifications reach this device. Tap to open Settings.', '/settings', 'test', null,
             now() + interval '1 hour', now(), dev);
    n := n + 1;
  end loop;
  if n > 0 then
    poked := kaibot.notify_poke() is not null;
  end if;
  return jsonb_build_object('ok', n > 0, 'devices', n, 'poked', poked);
end $$;

commit;
