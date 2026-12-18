-- 0090: the service key writes only the tables the engine and the night jobs write (#1518, audit 6 B6-2).
--
-- Status (applied or pending): docs/ops/migrations_pending.md.
-- Production migrations are the stakeholder's (or Product on his word). After 0086-0089 (it closes every kaibot
-- table they create that the key does not write). Any time outside 09:30-16:00 ET (the engine writes with this key;
-- a wrong list would refuse one of its writes).
--
-- Why. 0004's default privilege gave service_role select, insert, update and delete on every table `postgres`
-- creates in `kaibot`, so the narrower grants later files wrote (`grant select` on level_limit, config, the theme
-- and universe tables, the registry; `select, insert` on the gate tables) narrowed nothing: the key could write 61
-- of 67 tables. With it one REST call could raise `level_limit`, insert an `applied` config that never went
-- through `config_check`, write a passed verdict on a `rule_test_request`, add a `notify_device`, an `invite` or a
-- `monitor_key`, or add a `market_calendar_exception` for today so the dead-man answers "holiday" all day.
--
-- What changes (service_role only; select stays on every table; anon and authenticated are untouched):
-- 1) insert, update, delete and truncate are revoked on every table and view of `kaibot`, then granted back only
--    where the inventory of writes with this key finds one (src/ and scripts/, every `insert/upsert/update/delete`
--    call of the PostgREST store, the journal's replicated tables, and the notify-send Edge Function, which only
--    calls definer functions). Every kaibot function that writes is SECURITY DEFINER (owned by postgres), so the
--    kb_* functions and the dead-man are not affected (tests/test_service_role_rights_sql.py checks both).
--      insert, update:          command, daily_close, daily_result, gate_run, headline, heartbeat, history_request,
--                               ledger, ledger_day, ledger_position, market_notice, order, replay_job, room_session,
--                               run, segment, signal, ticker_check, trade, fill, halt, news_item, trial
--      insert, update, delete:  news_cluster (the news desk removes a cluster whose first item failed, #360)
--      insert:                  event, gate_random, gate_report (append-only by trigger), trial_registry (0015)
--      nothing but select:      every other table, among them level_limit, config, config_draft, config_theme,
--                               config_universe, strategy_registry, market_calendar_exception, deadman_pass,
--                               deadman_mark, invite, profile, monitor_key, user_rule, rule_test_request,
--                               rule_experiment, rule_draft, the notify_* tables, the rule preview tables,
--                               planned_stop, earnings_calendar, llm_call, budget_day, summary_call
--    engine_lease, owner, helper and change_log keep what 0013/0058/0077 left them (select, or nothing).
-- 2) 0004's default for new tables becomes select only: a table a later migration creates is closed to writes with
--    this key until that migration grants them (`grant insert, update on kaibot.<t> to service_role`).
--
-- Revoke and grant only: no table, row or function is created, changed or dropped. Changes no trading behaviour.
-- If the engine ever refuses a write after this (`StoreError ... 403` / `permission denied for table`), that table
-- is missing from the list: grant it back in a new migration (and add it to the test).
--
-- Check after applying (read-only):
--   select has_table_privilege('service_role', 'kaibot.level_limit', 'update');                    -- false
--   select has_table_privilege('service_role', 'kaibot.market_calendar_exception', 'insert');      -- false
--   select has_table_privilege('service_role', 'kaibot.ledger_position', 'update');                -- true
--   select has_table_privilege('service_role', 'kaibot.config', 'select');                         -- true
--   select defaclacl from pg_default_acl where defaclnamespace = 'kaibot'::regnamespace and defaclobjtype = 'r';
--                                                                                  -- {service_role=r/postgres}

begin;

-- #1519 (audit 6 B6-3): refuses to run over a database that already has a later migration, so re-running this
-- file can never put back older function bodies (docs/ops/migrations_pending.md, "Never").
do $kb_level$
declare lvl integer;
begin
  if to_regprocedure('public.kb_schema_level()') is not null then
    execute 'select public.kb_schema_level()' into lvl;
    if lvl > 90 then
      raise exception '0090 is older than this database (schema level %): an applied migration is never run again (#1519)', lvl;
    end if;
  end if;
end
$kb_level$;

revoke insert, update, delete, truncate on all tables in schema kaibot from service_role;

grant insert, update on
  kaibot.command, kaibot.daily_close, kaibot.daily_result, kaibot.gate_run, kaibot.headline, kaibot.heartbeat,
  kaibot.history_request, kaibot.ledger, kaibot.ledger_day, kaibot.ledger_position, kaibot.market_notice,
  kaibot."order", kaibot.replay_job, kaibot.room_session, kaibot.run, kaibot.segment, kaibot.signal,
  kaibot.ticker_check, kaibot.trade, kaibot.fill, kaibot.halt, kaibot.news_item, kaibot.trial
  to service_role;
grant insert, update, delete on kaibot.news_cluster to service_role;
grant insert on kaibot.event, kaibot.gate_random, kaibot.gate_report, kaibot.trial_registry to service_role;

alter default privileges for role postgres in schema kaibot revoke insert, update, delete, truncate on tables
  from service_role;

commit;
