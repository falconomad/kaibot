-- 0079: the Gate C tracking report of 4 Dec 2026 (docs/research/results/tracking/trend_momentum.json, run
-- 1283812969414991, trend_momentum) as rows of kaibot.tracking_day (#1363), so kb_tracking and the dashboard's
-- "Against the test" show it. After 0078; independent of everything else. Status (applied or pending):
-- docs/ops/migrations_pending.md.
--
-- Written by `python -m kaibot.evaluation.tracking_load docs/research/results/tracking/trend_momentum.json --ledger
-- <the run's ledger_day rows to 4 Dec>` (that report predates the per-session returns, so the live return of each
-- session is read from kaibot.ledger_day as the report read it and the replay return is the live return less the
-- report's difference; the loader refuses to print unless both give the report's own segment returns).
-- 3 Dec is compared as the report of 4 Dec compared it (its return spans 2 Dec, which has no ledger row; reports
-- after #1250 leave such a session out). The next weekly report is loaded the same way, with a newer computed_at.
--
-- Additive: one `insert ... on conflict do nothing` into the table 0078 creates; nothing else. Any time, also while
-- the engine runs (the engine never reads the table). Changes no trading behaviour.
--
-- Check after applying (read-only):
--   select count(*), min(session), max(session) from kaibot.tracking_day where computed_at = '2026-12-04T00:00:00Z';
--                                                                             -- 13, 2026-11-16, 2026-12-04
--   as the owner: select public.kb_tracking(1283812969414991)->>'verdict';   -- not_judged ("3 of 20 sessions so far
--                                                                             -- since the stock list changed.")

-- #1519 (audit 6 B6-3): refuses to run over a database that already has a later migration, so re-running this
-- file can never put back older function bodies (docs/ops/migrations_pending.md, "Never").
do $kb_level$
declare lvl integer;
begin
  if to_regprocedure('public.kb_schema_level()') is not null then
    execute 'select public.kb_schema_level()' into lvl;
    if lvl > 79 then
      raise exception '0079 is older than this database (schema level %): an applied migration is never run again (#1519)', lvl;
    end if;
  end if;
end
$kb_level$;

-- (only where the run exists: a scratch database of the tests has no such run)
insert into kaibot.tracking_day (run_id, rule, computed_at, session, segment, universe, live_ret, replay_ret, diff_bp, rolling_bp, targets_match, cause)
select v.run_id, v.rule, v.computed_at::timestamptz, v.session::date, v.segment, v.universe, v.live_ret, v.replay_ret,
       v.diff_bp, v.rolling_bp::double precision, v.targets_match::boolean, v.cause::jsonb
  from (values
  (1283812969414991, 'trend_momentum', '2026-12-04T00:00:00Z', '2026-11-16', 1, 'the 288 plain keys (before #817)', 0.0, 0.0, 0.0, null, null, null),
  (1283812969414991, 'trend_momentum', '2026-12-04T00:00:00Z', '2026-11-17', 1, 'the 288 plain keys (before #817)', 0.0, 0.0, 0.0, null, false, null),
  (1283812969414991, 'trend_momentum', '2026-12-04T00:00:00Z', '2026-11-18', 1, 'the 288 plain keys (before #817)', -4.1052631578830656e-05, -0.00014805263157883065, 1.07, null, null, null),
  (1283812969414991, 'trend_momentum', '2026-12-04T00:00:00Z', '2026-11-19', 1, 'the 288 plain keys (before #817)', -0.0019620805485698334, -0.014151080548569834, 121.89, null, null, null),
  (1283812969414991, 'trend_momentum', '2026-12-04T00:00:00Z', '2026-11-20', 1, 'the 288 plain keys (before #817)', -0.00045607142981463067, -0.004757071429814631, 43.01, null, null, null),
  (1283812969414991, 'trend_momentum', '2026-12-04T00:00:00Z', '2026-11-23', 1, 'the 288 plain keys (before #817)', 0.0005787912117019012, 0.006748791211701901, -61.7, null, null, null),
  (1283812969414991, 'trend_momentum', '2026-12-04T00:00:00Z', '2026-11-24', 1, 'the 288 plain keys (before #817)', 0.004189036811552471, 0.019073036811552473, -148.84, null, false, null),
  (1283812969414991, 'trend_momentum', '2026-12-04T00:00:00Z', '2026-11-25', 1, 'the 288 plain keys (before #817)', -0.0006115406318496497, -0.00010054063184964962, -5.11, null, null, null),
  (1283812969414991, 'trend_momentum', '2026-12-04T00:00:00Z', '2026-11-27', 1, 'the 288 plain keys (before #817)', 0.000670657826845833, 0.003451657826845833, -27.81, null, null, null),
  (1283812969414991, 'trend_momentum', '2026-12-04T00:00:00Z', '2026-11-30', 1, 'the 288 plain keys (before #817)', -0.00033825463548509127, -0.0020052546354850913, 16.67, null, null, null),
  (1283812969414991, 'trend_momentum', '2026-12-04T00:00:00Z', '2026-12-01', 2, 'every point-in-time member', -0.0011701624644363529, -0.005655162464436353, 44.85, null, false, null),
  (1283812969414991, 'trend_momentum', '2026-12-04T00:00:00Z', '2026-12-03', 2, 'every point-in-time member', 0.00644906022810976, -0.0016949397718902404, 81.44, null, null, null),
  (1283812969414991, 'trend_momentum', '2026-12-04T00:00:00Z', '2026-12-04', 2, 'every point-in-time member', 0.0008798907347087326, 0.009487890734708732, -86.08, null, null, null)
  ) v (run_id, rule, computed_at, session, segment, universe, live_ret, replay_ret, diff_bp, rolling_bp, targets_match, cause)
 where exists (select 1 from kaibot.run r where r.id = v.run_id)
on conflict (run_id, rule, computed_at, session) do nothing;
