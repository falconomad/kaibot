-- 0134 (frontend, 28 Dec 2026; audit loop, R46-WEB-1): no reminder for the orders of a run that its own end line has ended.
--
-- Status (applied or pending): docs/ops/migrations_pending.md.
-- After 0133 (refused without it). Any time, also while the engine runs (it calls none of this), and in any order with the website and the
-- apps: no key is new.
--
-- What changes. When a run reaches its own end line (12% and so on by level, or a Custom rule's own), the engine sells everything, writes
-- `multi_day_book_ended` and takes no trade of the run any more, but the run's row stays 'running'. `kaibot.notify_run_state` (0124's body)
-- read only that row: with the end between a decision and 15:40 New York of its order day, the reminder still said "Orders go out in 10
-- minutes: 1 sell. Sell MSFT", four hours after MSFT was sold. Now such an end, as new as the decision or newer, answers 'over', as a
-- stopped run does. So neither the reminder nor "Orders are due and kaibo is not running" nor "No orders went out" is sent for it; the end
-- itself was said when it happened. One function; its signature and rights stay. No table, index or column.
--
-- On a database with rows of today: nothing is said again, and nothing that was said changes.
-- Changes no order, size, price or stop. Creates no trial.
--
-- Check after applying (read-only):
--   select prosrc like '%multi_day_book_ended%' from pg_proc where proname = 'notify_run_state';                 -- true
--   select has_function_privilege('authenticated', 'kaibot.notify_run_state(bigint)', 'execute');                -- false

begin;

do $kb_level$
declare lvl integer;
begin
  if to_regprocedure('public.kb_schema_level()') is not null then
    execute 'select public.kb_schema_level()' into lvl;
    if lvl > 134 then
      raise exception '0134 is older than this database (schema level %): an applied migration is never run again (#1519)', lvl;
    end if;
  end if;
end
$kb_level$;

do $kb_need$
begin
  if to_regprocedure('kaibot.plan_limits(bigint, jsonb, boolean)') is null then
    raise exception '0134 needs 0133: apply it first';
  end if;
end
$kb_need$;

set local lock_timeout = '5s';  -- as every file: behind a long reader it fails instead, nothing changed

-- the run of a decision, and whether its orders can still go out: running, paused, or over
create or replace function kaibot.notify_run_state(p_event bigint, out run_id bigint, out state text)
language plpgsql stable security definer set search_path = '' as $$
declare st text;
begin
  select e.run_id, r.status into run_id, st from kaibot.event e left join kaibot.run r on r.id = e.run_id where e.id = p_event;
  state := case when st in ('stopped', 'ended') then 'over'
                -- its own end line since the decision: the engine takes no trade of this run any more, though the run's row stays open
                when exists (select 1 from kaibot.event b join kaibot.event d on d.id = p_event
                              where b.type = 'multi_day_book_ended' and b.run_id = d.run_id and b.ts >= d.ts) then 'over'
                -- told to sell everything (or to start anew, which sells too), and not done yet
                when exists (select 1 from kaibot.command c where c.applied_at is null and c.kind in ('flatten_and_stop', 'new_run')) then 'over'
                when st = 'paused' then 'paused' else 'running' end;
end $$;

revoke all on function kaibot.notify_run_state(bigint) from public, anon, authenticated;

commit;
