# Closing pg_net's `net` schema to `anon` and `authenticated`: the plan (#892, third audit O-16)

**Status: a plan for review. Nothing here is applied.** The steps that change production are Product's or the
owner's. They are marked, and each comes after a read-only check.

## Where it stands (30 Nov 2026)

Migration 0059 was applied at 12:44 UTC. Its default privileges took, but its `net` revoke did not. `anon` still has
USAGE on schema `net` and EXECUTE on 12 of its functions (Product's check after applying). The migration foresaw this.
In Supabase, `net` and its functions belong to `supabase_admin`, and the grants to `anon` and `authenticated` were
made by `supabase_admin`. A `revoke` run as `postgres`, which is all a migration or the Supabase connection can be,
removes nothing: Postgres lets only the grantor, or a member of the grantor's role, take back a grant.

**How much this matters: defence in depth, not an open door.** The Data API exposes only the schemas named in its
settings (`public` and `graphql_public` by default). `net` is not one of them, so neither the publishable key nor a
signed-in user can call `net.http_post` over HTTP. They could reach it only through a function in an exposed schema
that calls it and that they may execute, and no such function exists. The functions that call pg_net are the
dead-man's (`kaibot.deadman_check`, `deadman_act`, `deadman_ping`). They are `security definer`, owned by
`postgres`, and closed to `anon` and `authenticated` (0019, 0044, 0051). The guard below keeps it that way.

## What must keep working

The dead-man's two pg_cron jobs, `kaibot_deadman` (`* 13-21 * * 1-5`) and `kaibot_deadman_watch` (`* * * * *`), run
as `postgres`. They reach pg_net through `postgres`'s own USAGE on `net` and EXECUTE on its functions. No step below
touches `postgres`'s rights, and none drops the extension (`drop extension pg_net` would delete `net._http_response`
and the queue, and the dead-man reads that table while it acts).

## The plan

### Step 1: read-only, whoever has the Supabase connection

This step confirms who granted the rights, and that nothing exposed calls `net`:

```sql
-- who granted USAGE on net to whom (the grantor should be supabase_admin)
select grantor::regrole, grantee::regrole, privilege_type
  from pg_namespace n, aclexplode(n.nspacl) a where n.nspname = 'net' order by 2;
-- the functions anon can execute in net, and their owner
select p.oid::regprocedure, p.proowner::regrole from pg_proc p join pg_namespace n on n.oid = p.pronamespace
 where n.nspname = 'net' and has_function_privilege('anon', p.oid, 'execute') order by 1;
-- Supabase's own event trigger that grants pg_net access when the extension is (re)created
select evtname, evtfoid::regproc, evtenabled from pg_event_trigger order by 1;
-- the guard: no function anon or authenticated may execute in an exposed schema calls net
select p.oid::regprocedure from pg_proc p join pg_namespace n on n.oid = p.pronamespace
 where n.nspname in ('public', 'graphql_public')
   and (has_function_privilege('anon', p.oid, 'execute') or has_function_privilege('authenticated', p.oid, 'execute'))
   and p.prosrc ~* '\mnet\.' ;                                                                       -- 0 rows
```

**Expected:** the grantor is `supabase_admin`, and an event trigger such as `issue_pg_net_access` is listed (Supabase
grants pg_net to `anon` and `authenticated` on every `create extension pg_net`). The guard query returns 0 rows. If
the grantor is `postgres`, the 0059 revoke would have worked, so stop and tell QA-Ops.

### Step 2: the owner, once, about 5 minutes. This is the only step that closes `net`

Ask Supabase support to run, as `supabase_admin`, on project `dosdkdlxejqynbgkjhup`:

```sql
revoke usage on schema net from anon, authenticated;
revoke execute on all functions in schema net from anon, authenticated;
```

Open the request from the dashboard: Help > Contact support (free plan; category "Database"). Give the reason
"defence in depth: no API role needs pg_net (audit finding)". `postgres` and `service_role` keep their rights, and
the dead-man is not affected.

### Step 3: read-only, after support answers

```sql
select has_schema_privilege('anon', 'net', 'usage'), has_schema_privilege('authenticated', 'net', 'usage');  -- f, f
select count(*) from pg_proc p join pg_namespace n on n.oid = p.pronamespace where n.nspname = 'net'
   and (has_function_privilege('anon', p.oid, 'execute') or has_function_privilege('authenticated', p.oid, 'execute')); -- 0
select has_function_privilege('postgres', 'net.http_post(text,jsonb,jsonb,jsonb,integer)', 'execute');    -- t
```

Then check that the dead-man still pings. Within two minutes `select count(*) from net._http_response where
created > now() - interval '5 minutes';` is above 0, when the Healthchecks URL is in Vault. Then
`select kaibot.deadman_watch();` gives a verdict and no `failed:`. Record the time in `docs/ops/hygiene.md`.

### Until then, and after: keep it unreachable

- **Never add `net` to the Data API's exposed schemas** (Dashboard > Project Settings > Data API). This is the gate
  that keeps the grants harmless.
- **CI guards the other path.** `tests/test_default_rights_sql.py::test_nothing_anon_or_authenticated_runs_calls_net`
  checks that no function `anon` or `authenticated` may execute in `public` or `kaibot` mentions `net.`, and that
  the dead-man's pg_net callers stay `postgres`-owned definers closed to both roles. A migration that breaks either
  fails the pull request.

## What was considered and not proposed

- **A migration that revokes again.** It would run as `postgres` and change nothing, as 0059 showed. There is no
  safe migration for this.
- **Drop pg_net and create it again in schema `extensions`** (the lint 0014 move in `hygiene.md`). It does not close
  `net`: Supabase's event trigger grants `anon` and `authenticated` again on `create extension`. It also deletes
  `net._http_response` and any request in flight. With `kaibot_deadman_watch` running every minute at all hours,
  the dead-man would miss pings during the window. It stays a separate, optional step for the advisor note only, at
  a weekend with the engine stopped, followed by the drill of `failsafe.md`.
- **Revoking `postgres`'s own rights, or moving the dead-man off pg_net.** The dead-man's alerts and its broker calls
  need pg_net, so that is out of scope.
