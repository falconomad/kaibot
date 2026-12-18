-- 0034 (#384; Backend-quant, 20 Nov 2026): the minute ledger row says what the multi-day book holds.
--
-- Status (applied or pending): docs/ops/migrations_pending.md (step 21). Numbered 0034 because 0033 is PR #401's
-- (the health-events function); the two do not depend on each other.
--
-- What changes. One nullable jsonb column on kaibot.ledger (the engine's one row a minute). The engine fills it with
-- the multi-day book: the ledger's cash, and per sleeve (rule, symbol) its shares and the price this row's equity
-- counts it at, with that price's time and source (contract: issue #384, docs/ops/ledger.md "The minute row").
-- `positions` keeps its meaning (day positions only), so the dashboard never sees a multi-day holding twice.
-- kb_overview (0007) already returns the whole row (`to_jsonb(l)`): no function changes.
--
-- The engine does not depend on it: until it is applied the replicator sends the minute rows without `multi_day`
-- (the local journal keeps the full row), reports it once (event `multi_day_column_missing`) and tries the column
-- again about once an hour, so it switches by itself after the apply, no restart.
--
-- Additive: `add column if not exists` only. No delete, drop or truncate; old rows get null. Any time, also while
-- the engine runs: dashboard only.
--
-- Check after applying (read-only):
--   select data_type, is_nullable from information_schema.columns
--    where table_schema = 'kaibot' and table_name = 'ledger' and column_name = 'multi_day';   -- jsonb | YES

-- #1519 (audit 6 B6-3): refuses to run over a database that already has a later migration, so re-running this
-- file can never put back older function bodies (docs/ops/migrations_pending.md, "Never").
do $kb_level$
declare lvl integer;
begin
  if to_regprocedure('public.kb_schema_level()') is not null then
    execute 'select public.kb_schema_level()' into lvl;
    if lvl > 34 then
      raise exception '0034 is older than this database (schema level %): an applied migration is never run again (#1519)', lvl;
    end if;
  end if;
end
$kb_level$;

alter table kaibot.ledger add column if not exists multi_day jsonb;

comment on column kaibot.ledger.multi_day is
  '#384: the multi-day book in this minute: {v, cash_ledger, invested, settling[], positions[{rule, symbol, qty, '
  'avg_cost, mark, mark_ts, mark_from, value}]}. Never part of `positions` (day positions only). Null on old rows '
  'and for an engine without the daily path that holds no multi-day sleeve.';
