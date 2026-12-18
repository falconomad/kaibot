-- 0088: kb_health lists three new health events (Backend-quant, 17 Dec 2026). After 0084 (kb_health's last
-- definition).
--
-- Status (applied or pending): docs/ops/migrations_pending.md.
--
-- public.kb_health() returns the last 80 events of a FIXED list of types. The list is generated from the engine's
-- registry (`PYTHONPATH=src python -m kaibot.engine.event_names --sql`, src/kaibot/engine/event_names.py): 0084's
-- types, then:
--   halt_feed_unknown       #1525 (audit 6 D6-4): the trade-halt feed has been unknown for 10+ minutes inside its
--                           window (warn; once per session): the halt check before buys and sales is off
--   halt_feed_ok            #1525: the feed reads again after a halt_feed_unknown (info)
--   preopen_shadow_failing  A6-4 (#1704): the shadow pre-open review has failed 3+ sessions in a row (warn;
--                           an observer: no effect on orders)
-- Nothing else changes: 0084's kb_health text with these types added at the end of the list. The heartbeat's new
-- `halts` block needs no migration (the heartbeat row's detail is jsonb).
--
-- Additive: kb_health is replaced (create or replace), then revoke/grant. No drop, delete or truncate; no row
-- written. Dashboard read only: any time, also while the engine runs. Changes no trading behaviour.
-- Not applied by the PR that adds it: Product applies it.
--
-- Check after applying (read-only):
--   select prosrc like '%halt_feed_unknown%' and prosrc like '%halt_feed_ok%'
--          and prosrc like '%preopen_shadow_failing%' from pg_proc where proname = 'kb_health';      -- true
--   select has_function_privilege('anon', 'public.kb_health()', 'execute');                         -- false

-- #1519 (audit 6 B6-3): refuses to run over a database that already has a later migration, so re-running this
-- file can never put back older function bodies (docs/ops/migrations_pending.md, "Never").
do $kb_level$
declare lvl integer;
begin
  if to_regprocedure('public.kb_schema_level()') is not null then
    execute 'select public.kb_schema_level()' into lvl;
    if lvl > 88 then
      raise exception '0088 is older than this database (schema level %): an applied migration is never run again (#1519)', lvl;
    end if;
  end if;
end
$kb_level$;

create or replace function public.kb_health() returns jsonb
language plpgsql stable security definer set search_path = '' as $$
begin
  if not kaibot.is_owner() then raise exception 'not authorised' using errcode = '42501'; end if;
  return jsonb_build_object(
    'now', now(),
    'heartbeat', coalesce((select jsonb_agg(to_jsonb(h) order by h.process) from kaibot.heartbeat h), '[]'::jsonb),
    'halts', coalesce((select jsonb_agg(jsonb_build_object('run_id', h.run_id, 'kind', h.kind, 'reason', h.reason,
        'ts', h.ts, 'session', h.session) order by h.ts desc)
      from (select * from kaibot.halt order by ts desc limit 50) h), '[]'::jsonb),
    'events', coalesce((select jsonb_agg(jsonb_build_object('type', e.type, 'ts', e.ts, 'run_id', e.run_id,
        'payload', e.payload) order by e.ts desc)
      from (select * from kaibot.event where type in (
          'engine_start', 'engine_stop', 'halt', 'halt_cleared', 'account_not_clean', 'calendar_stale', 'run_paused',
          'moc_refused', 'watchdog_flatten', 'watchdog_recovered', 'engine_error', 'shadow_error', 'session_start',
          'session_end', 'shadow_session_end', 'command_pause', 'command_resume', 'command_flatten_and_stop',
          'command_set_level', 'command_new_run', 'multi_day_book_ended', 'multi_day_retired', 'multi_day_reenabled',
          'multi_day_reenable_refused', 'multi_day_no_decision', 'multi_day_waiting', 'multi_day_error',
          'multi_day_overnight_off', 'multi_day_ca_skip', 'multi_day_ca_unread', 'spin_off_adopted',
          'symbol_change_adopted', 'corporate_action_not_adopted', 'multi_day_unfilled', 'daily_note',
          'multi_day_review_shadow', 'news_feed_unhealthy', 'news_feed_ok', 'multi_day_carry',
          'corporate_actions_error', 'ledger_mismatch', 'reconcile_blocked', 'dividend_difference',
          'venue_fee_unread', 'replica_conflict', 'stop_state_fallback', 'engine_lease_takeover', 'journal_adopted',
          'order_adopted', 'session_finalized_late', 'watchdog_protect', 'multi_day_exit_recovered',
          'multi_day_shorting_on', 'multi_day_column_missing', 'multi_day_review', 'command_accept_reconcile',
          'replica_poison', 'replica_backlog', 'clock_skew', 'calendar_expiring', 'command_waiting',
          'command_rejected', 'multi_day_book_unchecked', 'multi_day_book_unconfirmed', 'multi_day_unbooked_aged',
          'unregistered_event', 'journal_snapshot_mismatch', 'journal_snapshot_unused', 'engine_degraded_start',
          'engine_lease_confirmed', 'daily_fetch_failed', 'multi_day_data_late', 'data_entry_block',
          'data_entry_unblocked', 'engine_gap', 'multi_day_close_unknown', 'multi_day_sale_refused',
          'multi_day_decision_lost', 'multi_day_no_daily_bar', 'calendar_local', 'watchdog_close_booked',
          'multi_day_not_tradable', 'multi_day_not_a_ticker', 'account_restricted', 'daily_bars_off_session',
          'buy_skipped_halted', 'sale_held_halted', 'halt_feed_unknown', 'halt_feed_ok', 'preopen_shadow_failing')
        order by ts desc limit 80) e), '[]'::jsonb),
    'deadman', jsonb_build_object(
      'armed', (select count(*) = 2 from vault.secrets
                where name in ('kaibot_alpaca_paper_key_id', 'kaibot_alpaca_paper_secret')),
      'jobs', coalesce((select jsonb_agg(jsonb_build_object('job', j.jobname, 'schedule', j.schedule, 'active', j.active))
        from cron.job j where j.jobname like 'kaibot_deadman%'), '[]'::jsonb),
      'runs', coalesce((select jsonb_agg(jsonb_build_object('status', d.status, 'message', left(d.return_message, 200),
          'start', d.start_time) order by d.start_time desc)
        from (select r.* from cron.job_run_details r join cron.job j on j.jobid = r.jobid
              where j.jobname like 'kaibot_deadman%' order by r.start_time desc limit 5) d), '[]'::jsonb)),
    'pending_commands', coalesce((select jsonb_agg(jsonb_build_object('kind', c.kind, 'ts', c.ts) order by c.ts)
      from kaibot.command c where c.applied_at is null), '[]'::jsonb)
  );
end $$;

revoke all on function public.kb_health() from public, anon;
grant execute on function public.kb_health() to authenticated;
