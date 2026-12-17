-- Old bloodbath tables in public (decision 10): RLS on with no policies, and no grants for anon/authenticated,
-- so the dashboard's public key can neither read nor discover them. Nothing is deleted.

-- #1519 (audit 6 B6-3): refuses to run over a database that already has a later migration, so re-running this
-- file can never put back older function bodies (docs/ops/migrations_pending.md, "Never").
do $kb_level$
declare lvl integer;
begin
  if to_regprocedure('public.kb_schema_level()') is not null then
    execute 'select public.kb_schema_level()' into lvl;
    if lvl > 3 then
      raise exception '0003 is older than this database (schema level %): an applied migration is never run again (#1519)', lvl;
    end if;
  end if;
end
$kb_level$;

alter table public.agent_goal_snapshots enable row level security;
alter table public.decision_engine_meta enable row level security;
alter table public.decision_memory enable row level security;
alter table public.manual_ticker_checks enable row level security;
alter table public.portfolio enable row level security;
alter table public.position_snapshots enable row level security;
alter table public.recommendation_signals enable row level security;
alter table public.recommendation_trace enable row level security;
alter table public.trade_decisions enable row level security;
alter table public.transactions enable row level security;
alter table public.worker_runs enable row level security;
revoke all on table public.agent_goal_snapshots, public.decision_engine_meta, public.decision_memory,
  public.manual_ticker_checks, public.portfolio, public.position_snapshots, public.recommendation_signals,
  public.recommendation_trace, public.trade_decisions, public.transactions, public.worker_runs
  from anon, authenticated;
