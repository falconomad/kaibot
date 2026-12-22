-- 0101: a push notification when a rule's test finishes (B7-5 backend half, #1622; audit 7). After 0074 (push
-- notifications) and 0087 (kb_helper_rule_test_finish); numbered after 0094-0100, independent of them.
--
-- Status (applied or pending): docs/ops/migrations_pending.md.
--
-- The web half (#1843) reads a waiting test again every minute. This half sends "Your rule's test is in" to the
-- owner's phone when the runner ends a test:
--   1. A new notification kind, 'rule_test', next to 0074's five. The two check constraints that list the kinds
--      (kaibot.notify_device.categories and kaibot.notify_message.category) are dropped by their found name and added
--      again, wider, under fixed names (notify_device_categories_known, notify_message_category_known). The kind is on
--      by default: the column default gains it and every device that has not got it gets it (a new kind starts on,
--      as every kind does for a new device; the owner turns it off in Settings once the web lists it). kb_notify_subscribe
--      (0074, re-created by 0098) is not changed: the app sends its own list; a call without a list still gets the five.
--   2. kaibot.notify_rule_test_text(kind, state, verdict, name, missing): the words, in one place.
--   3. An AFTER UPDATE trigger on kaibot.rule_test_request, only when a request goes from 'running' to 'done' or
--      'could_not_run' (kb_helper_rule_test_finish, 0087, is the only writer that does): one kaibot.notify_emit
--      (0074) with category 'rule_test', the link /rule/rules/<rule id>, expiring after three days, keyed per
--      request and finish time (a second finish of the same request is refused by 0087 anyway). Only a rule of the
--      owner notifies: the owner's devices never hear about another account's rule. Inside an exception block with a
--      250 ms lock timeout: any error is a WARNING, never raised, so a broken or locked notification table never fails
--      or holds the runner's finish. No HTTP in it: 0074's notify_tick pokes the sender within a minute.
--
-- Nothing here reads or writes prices, sizes, stops or exits; no trading behaviour changes. No table is dropped, no
-- row deleted. Two check constraints are replaced by wider ones (one short ACCESS EXCLUSIVE lock each on two small
-- tables; lock_timeout 5 s, so the file fails rather than waits behind a long notify_tick). Any time.
--
-- Check after applying (read-only):
--   select conname from pg_constraint where conname in ('notify_device_categories_known', 'notify_message_category_known');  -- 2 rows
--   select tgname from pg_trigger where tgrelid = 'kaibot.rule_test_request'::regclass and tgname = 'rule_test_notify';  -- 1 row
--   select count(*) from kaibot.notify_device where not ('rule_test' = any (categories));                             -- 0
--   select (kaibot.notify_rule_test_text('test', 'done', 'did_not_pass', 'R', null)).title;  -- Your rule's test is in

begin;

-- #1519 (audit 6 B6-3): refuses to run over a database that already has a later migration, so re-running this
-- file can never put back older function bodies (docs/ops/migrations_pending.md, "Never").
do $kb_level$
declare lvl integer;
begin
  if to_regprocedure('public.kb_schema_level()') is not null then
    execute 'select public.kb_schema_level()' into lvl;
    if lvl > 101 then
      raise exception '0101 is older than this database (schema level %): an applied migration is never run again (#1519)', lvl;
    end if;
  end if;
end
$kb_level$;

set local lock_timeout = '5s';

-- ---------------------------------------------------------------- 1. the kind
do $kinds$
declare c record;
begin
  for c in select conname from pg_constraint
            where conrelid = 'kaibot.notify_device'::regclass and contype = 'c'
              and conname <> 'notify_device_categories_known'
              and pg_get_constraintdef(oid) ilike '%categories%<@%' loop
    execute format('alter table kaibot.notify_device drop constraint %I', c.conname);
  end loop;
  if not exists (select 1 from pg_constraint where conname = 'notify_device_categories_known'
                    and conrelid = 'kaibot.notify_device'::regclass) then
    update kaibot.notify_device set categories = array_append(categories, 'rule_test')
     where not ('rule_test' = any (categories));
    alter table kaibot.notify_device add constraint notify_device_categories_known
      check (categories <@ array['plan', 'reminder', 'order', 'summary', 'safety', 'rule_test']::text[]);
  end if;
  for c in select conname from pg_constraint
            where conrelid = 'kaibot.notify_message'::regclass and contype = 'c'
              and conname <> 'notify_message_category_known'
              and pg_get_constraintdef(oid) ilike '%category%' and pg_get_constraintdef(oid) ilike '%''test''%' loop
    execute format('alter table kaibot.notify_message drop constraint %I', c.conname);
  end loop;
  if not exists (select 1 from pg_constraint where conname = 'notify_message_category_known'
                    and conrelid = 'kaibot.notify_message'::regclass) then
    alter table kaibot.notify_message add constraint notify_message_category_known
      check (category in ('plan', 'reminder', 'order', 'summary', 'safety', 'test', 'rule_test'));
  end if;
end
$kinds$;

alter table kaibot.notify_device alter column categories set default '{plan,reminder,order,summary,safety,rule_test}';

-- ---------------------------------------------------------------- 2. the words (docs/design/content_guide.md)
create or replace function kaibot.notify_rule_test_text(p_kind text, p_state text, p_verdict text, p_name text,
                                                         p_missing text, out title text, out body text)
language sql immutable set search_path = '' as $$
  select case when p_state = 'could_not_run' then 'Your rule''s ' || w || ' could not run'
              else 'Your rule''s ' || w || ' is in' end,
         case when p_state = 'could_not_run'
                then '“' || n || '”: ' || coalesce(nullif(btrim(p_missing), ''), 'the ' || w || ' could not run') || '.'
              when p_verdict = 'passed' then '“' || n || '” passed its ' || w || '. Open it to see the result.'
              else '“' || n || '” did not pass its ' || w || '. Open it to see why.' end
    from (select case when p_kind = 'final_check' then 'final check' else 'test' end as w,
                 coalesce(nullif(btrim(p_name), ''), 'Your rule') as n) x
$$;
revoke all on function kaibot.notify_rule_test_text(text, text, text, text, text) from public, anon, authenticated;

-- ---------------------------------------------------------------- 3. the trigger: one notification, never an error
create or replace function kaibot.notify_rule_test_finished() returns trigger
language plpgsql security definer set search_path = '' as $$
declare
  v_name text;
  v_title text;
  v_body text;
begin
  begin
    perform set_config('lock_timeout', '250ms', true);  -- undone with the block's own subtransaction on any error
    if exists (select 1 from kaibot.owner o where o.user_id = new.owner) then
      select u.name into v_name from kaibot.user_rule u where u.id = new.rule_id;
      select x.title, x.body into v_title, v_body
        from kaibot.notify_rule_test_text(new.kind, new.state, new.result->>'verdict', v_name,
                                          new.result->>'missing') x;
      perform kaibot.notify_emit('rule_test:' || new.id || ':'
                                   || extract(epoch from coalesce(new.finished_at, now()))::bigint,
                                 'rule_test', v_title, v_body, '/rule/rules/' || new.rule_id,
                                 'rule_test_' || new.rule_id, null, now() + interval '3 days');
    end if;
    perform set_config('lock_timeout', '0', true);
  exception when others then
    raise warning 'kaibot.notify_rule_test_finished: request % finished, notification not sent: %', new.id, sqlerrm;
  end;
  return null;
end $$;
revoke all on function kaibot.notify_rule_test_finished() from public, anon, authenticated;

create or replace trigger rule_test_notify after update of state on kaibot.rule_test_request for each row
  when (old.state = 'running' and new.state in ('done', 'could_not_run'))
  execute function kaibot.notify_rule_test_finished();

commit;
