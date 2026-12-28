-- 0142 (frontend, 28 Dec 2026; audit loop, round 66): a plan notification held by quiet hours says what holds when they end.
--
-- Status (applied or pending): docs/ops/migrations_pending.md.
-- After 0141 (refused without it). Any time, also while the engine runs (it calls none of this), and in any order with the website and the apps.
--
-- What changes. `kaibot.notify_tick` (0120's body, R66-PHONE-1): the plan's notification is written when the engine decides, and quiet hours
-- hold it until the morning. Paused, resumed or told to sell everything in between, it still said the night's words. Just before it is first
-- sent it is now worked out once more and takes the words of that moment; nothing pressed, nothing changes. One sent at once keeps its words.
-- One function; its signature and rights stay. No table, index or column. No key is new.
-- Changes no order, size, price or stop. Creates no trial.
--
-- Check after applying (read-only; the fingerprints of scripts/migration_body_check.py say the same):
--   select prosrc like '%only the words%' from pg_proc where proname = 'notify_tick';  -- true

begin;

do $kb_level$
declare lvl integer;
begin
  if to_regprocedure('public.kb_schema_level()') is not null then
    execute 'select public.kb_schema_level()' into lvl;
    if lvl > 142 then
      raise exception '0142 is older than this database (schema level %): an applied migration is never run again (#1519)', lvl;
    end if;
  end if;
end
$kb_level$;

do $kb_need$
begin
  if not exists (select 1 from pg_proc p join pg_namespace n on n.oid = p.pronamespace
                  where n.nspname = 'kaibot' and p.proname = 'notify_order_text' and p.prosrc like '%cost := cost / by_;%') then
    raise exception '0142 needs 0141: apply it first';
  end if;
end
$kb_need$;

set local lock_timeout = '5s';  -- as every file: behind a long reader it fails instead, nothing changed

create or replace function kaibot.notify_tick(p_now timestamptz default null) returns jsonb
language plpgsql security definer set search_path = '' as $$
declare
  t timestamptz := coalesce(p_now, now());
  r record;
  said text;
  new_title text;  -- 0142
  new_body text;   -- 0142
  handled int := 0;
  failed int := 0;
  due int := 0;
  poked boolean := false;
begin
  -- 0142 (R66-PHONE-1): a plan that quiet hours held back is said as things stand when they end, not as they stood in the night (paused,
  -- resumed or told to sell everything since). It is worked out once more, that work undone, and only the words kept
  for r in select m.id, m.key, m.title, m.body, m.source_event_id as event_id from kaibot.notify_message m
            where m.key like 'plan:%' and m.source_event_id is not null and m.expires_at > t
              and exists (select 1 from kaibot.notify_delivery x where x.message_id = m.id and x.status = 'pending' and x.attempts = 0
                                                                  and x.not_before <= t and x.not_before > m.created_at) loop
    new_title := null;
    begin
      update kaibot.notify_message set key = 'before:' || key where id = r.id;
      perform kaibot.notify_handle(r.event_id, t);
      select m.title, m.body into new_title, new_body from kaibot.notify_message m where m.key = r.key;
      raise exception 'only the words';
    exception when others then
      if sqlerrm <> 'only the words' then raise warning 'kaibot.notify_tick: the plan message % keeps its words: %', r.id, sqlerrm; end if;
    end;
    if (new_title, new_body) is distinct from (r.title, r.body) and new_title is not null then
      update kaibot.notify_message set title = new_title, body = new_body where id = r.id;
    end if;
  end loop;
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
