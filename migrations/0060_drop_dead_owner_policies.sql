-- 0060: drop the two owner-select policies that can never apply (third audit O-16, ticket 14.5, #892; handed to
-- QA-Ops by Product on 30 Nov 2026 instead of Backend-quant).
--
-- Status (applied or pending): docs/ops/migrations_pending.md.
-- Production migrations are the stakeholder's (or Product on his word). After 0043 and 0054. Any time, also while the
-- engine runs. Changes no trading behaviour and nothing anyone can read today.
--
-- Why. `kaibot.headline` (0043) and `kaibot.earnings_calendar` (0054) each have a policy "owner reads ..." for select
-- to `authenticated`. It never applies: `authenticated` has no USAGE on schema `kaibot` and no privilege on either
-- table (both files revoke everything from it), and the dashboard reads both through owner-checked definer functions
-- (`kb_headlines`, `kb_upcoming_earnings`; decision 10). A policy a reader cannot reach only misleads: it suggests
-- the owner reads the table directly (the third audit's advisor note).
--
-- After this the second lock is stricter, not weaker. RLS stays on, and `authenticated` has no policy at all, so a
-- table grant added by mistake would show it no row, the owner included. Before, it showed the owner's rows. The
-- definer functions are owned by `postgres`, the tables' owner, which RLS does not restrict, so they read as before.
-- The service_role policies stay as they are (service_role bypasses RLS; they state the writer's intent).
--
-- Check after applying (read-only):
--   select tablename, policyname, roles from pg_policies
--    where schemaname = 'kaibot' and tablename in ('headline', 'earnings_calendar') order by 1, 2;
--     -- two rows, both {service_role}: "engine writes headlines", "runner writes earnings calendar"
--   select relname, relrowsecurity from pg_class where oid in ('kaibot.headline'::regclass,
--     'kaibot.earnings_calendar'::regclass);                                                   -- both true

drop policy if exists "owner reads headlines" on kaibot.headline;
drop policy if exists "owner reads earnings calendar" on kaibot.earnings_calendar;
