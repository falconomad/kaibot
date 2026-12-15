# Code hygiene: dependencies, types, import rules (#122)

## One locked dependency set

- `pyproject.toml` says what Kaibot needs: the engine set (`dependencies`), `research` (scipy) and the `dev` group.
- `uv.lock` pins every package for every platform and Python 3.12+. It is the only lock.
- `requirements-engine.txt` and `requirements-research.txt` are hash-pinned exports of `uv.lock` for plain pip,
  because the Mac scripts and the Dockerfile use pip. Never edit them by hand.

| Who | Installs |
|---|---|
| CI | `uv sync --locked` (engine + research + dev), after `scripts/lock_deps.sh --check` |
| Docker image | `pip install --require-hashes -r requirements-engine.txt` |
| `run_engine.sh`, `fetch_daily.sh`, `fetch_history.sh`, `fetch_earnings_dates.sh` | same, into `.venv` |
| `run_experiments.sh`, replay and report scripts | `pip install --require-hashes -r requirements-research.txt` (engine + scipy) |

Change a dependency: edit `pyproject.toml`, run `./scripts/lock_deps.sh` (or `uv lock --upgrade-package X` first),
commit `pyproject.toml`, `uv.lock` and both requirements files. CI fails if they disagree. The Docker base image is
pinned by tag and digest in `Dockerfile`; bump it on purpose, like a package.

Removed in #122 because nothing imports them: uvicorn, pydantic-settings, httpx, websockets, sqlalchemy, psycopg,
alembic, apscheduler, duckdb, datasketch, structlog, tenacity, feedparser, plus fastapi (only the deleted `apps/api`
used it), the `nlp` extra (transformers, torch) and the dev packages pytest-asyncio, respx and freezegun.
(httpx still arrives as a dependency of anthropic.)

## Dependency updates, audits and the browser policy (audit 2 7.3, #713)

- **Dependabot** (`.github/dependabot.yml`): every Monday, one grouped pull request per set: Python (`uv`, the
  root `uv.lock`), the audit tools (`.github/audit`), the web app (`npm`, runtime and dev tools apart) and the
  GitHub Actions (still pinned by commit; Dependabot moves the sha and the tag comment). The Python ecosystem is
  `uv`, not `pip`: `pip` would rewrite the requirements exports without `uv.lock`. A Python update's PR is red on
  `lock_deps.sh --check` until `./scripts/lock_deps.sh` is run on its branch and the three exports are pushed. Its
  alerts and security updates (Settings > Code security) are repository settings: the owner's.
- **A week's wait, and the owner's review (audit 3 O-21, #839).** On 26 Nov 2026 four update pull requests were
  merged the day they were opened, and the engine installed the Python ones at its next start. Now:
  - every entry of `dependabot.yml` has `cooldown: {default-days: 7}`: Dependabot proposes no version younger than
    seven days. Security updates are not delayed (the cooldown covers version updates only);
  - `.github/CODEOWNERS` names `uv.lock`, `pyproject.toml`, `requirements-*.txt`, `apps/web/package.json`,
    `apps/web/package-lock.json`, `Dockerfile` and `.github/` (the audit tools' lock included): such a change needs
    the owner's review once main's ruleset requires code-owner review;
  - `supply-chain.yml` job `dependabot-alerts` (Mondays, and Actions > supply-chain > Run workflow) fails when the
    alerts endpoint does not answer 200 (alerts off) or a high or critical alert is open, and lists the open ones in
    the job summary. It does not run on pull requests: a setting no branch can change must not turn them red;
  - the engine gets a dependency change only through a promoted release (`KAIBOT_FOLLOW_MAIN=0`, `release.sh`).
- **Owner steps for #839** (repository settings; no file can change them):
  1. Settings > Advanced Security (Code security): **Dependabot alerts: Enable**, **Dependabot security updates:
     Enable** (and "Grouped security updates" if offered).
  2. Actions > supply-chain > Run workflow (branch `main`): the `dependabot-alerts` job is green. Check from any
     machine: `gh api repos/falconomad/kaibot --jq .security_and_analysis.dependabot_security_updates.status` prints
     `enabled`, and `gh api repos/falconomad/kaibot/dependabot/alerts --jq length` prints a number.
  3. Settings > Rules > the `main` ruleset (#681): **Require review from Code Owners**. It can only bind once the
     agents open pull requests under their own account (audit 3 O-6): GitHub does not let an author approve their
     own pull request, so with today's single account it would block every merge.
  4. Optional, free on a public repository: Secret scanning > non-provider patterns and validity checks.
- **npm audit** (`ci.yml`, job `web`): `npm audit --omit=dev --audit-level=high` blocks, so nothing with a high or
  critical advisory ships to the browser. The same audit of the dev tools blocks too since audit 3 O-23 (#892): it
  waited for vitest 4.1.11 or later, and vitest is 5.x since #756 (0 vulnerabilities on 29 Nov 2026). The dev tools
  run in CI and in Vercel's production build, which holds the production secrets.
- **Content-Security-Policy** (`apps/web/vercel.json`, every path): ENFORCED (`Content-Security-Policy`) since the
  fourth audit's O-11 (#1271, 15 Dec 2026); it was `Content-Security-Policy-Report-Only` from #713. It names what the
  browser uses: our files; the Inter sheet's inline `onload` and the theme script by hash; Google Fonts; the logo
  hosts (tickerlogos, Finnhub, FMP); the Supabase project over https and wss; GitHub's public API (#1255); and, in
  connect-src, cdn.tickerlogos.com, because the service worker fetches each logo itself under sw.js's own copy of the
  policy (without it, enforcing broke every logo and no report or console line in the page showed it). Alpaca is not
  listed: only the functions in `api/` call it. `apps/web/src/csp.test.ts` keeps the policy and the code in step (a
  new logo host, inline handler or project fails it), and `npm run check:csp` (`scripts/csp_check.py`, nightly in
  web-nightly.yml) opens every route in Chromium with the policy enforced, every outside host answered locally from
  the design audit's mock, and fails on a violation, a blocked logo through the worker or a price stream not opened.
  A new outside host goes into the policy in the same PR as the code that uses it.

### Security settings only the owner can change

The live Supabase advisors (second engine audit, 25 Nov 2026) raise two notes that no pull request can clear:

| Advisor note | Why it stays for now | What the owner does |
|---|---|---|
| Leaked-password protection off (Auth) | Supabase offers it on the Pro plan and above; the project is on the free plan. Sign-up is by invite only (0045) and the owner's account is the only one that trades | Nothing on the free plan. On a paid plan: Authentication > Providers > Email > "Prevent use of leaked passwords" on |
| `pg_net` installed in schema `public` (lint 0014) | pg_net cannot be moved with `alter extension ... set schema`: it must be dropped and created again, which drops `net._http_response` and any request in flight. The dead-man (0019) reads that table every minute 13:00-21:59 UTC on weekdays | In a planned window outside 13:00-22:00 UTC on a weekday (or at a weekend): `drop extension pg_net; create extension pg_net with schema extensions;`, then the dead-man drill of `failsafe.md` (`select kaibot.deadman_check(force => true);` twice a minute apart, engine stopped) and the advisor again. This move does **not** close `net` to `anon` and `authenticated` (Supabase grants them again on `create extension`): that plan is [pg_net_close.md](pg_net_close.md) |

## Hygiene of the third audit (#892: O-10, O-16, O-23, O-24)

- **Deployments for `main` only (O-24).** Every push to a side branch created a Vercel deployment, even when
  `vercel_ignore.sh` skipped the build (a cancelled deployment still counts), and busy days hit the free plan's 100
  a day. `apps/web/vercel.json` now has `"deploymentEnabled": {"main": true, "preview/**": true, "**": false}`:
  Vercel deploys a branch when any matching pattern is true. **A preview on request:** push the commit to a branch
  under `preview/` (`git push origin HEAD:preview/<name>`), and delete that branch afterwards.
  `tests/test_ci_and_deploy_hygiene.py` checks the patterns against the branch names in use. Keep the Vercel status
  out of the required checks.
- **Runner (O-10).** `fetch_minute_pit.py --per-min` may be queued at 1-40 only (it allowed 99); the `alpaca`
  budget of `config/sources.yaml` is per process, so 40 is the rate beside the engine, as for `fetch_daily.py`.
  Per-job logs `data/runner/logs/<id>.log` older than 90 days are deleted at each tick (`prune_job_logs`).
- **Default rights (O-16).** `tests/test_default_rights_sql.py` builds a scratch database with Supabase's default
  grants (EXECUTE on new functions in `public` for `anon` and `authenticated`; pg_net's `net` usable by both),
  applies every migration, and checks that `anon` can run only `public.kb_invite_check` and, since 0057 (#852),
  `public.kb_monitor_engine` in `public` and `kaibot`, reaches no table, and has no usage on `kaibot`, `vault` or
  `cron`. Since migration 0059: `net` is closed to `anon` and `authenticated`, and a function a later migration
  adds is executable by neither, nor by PUBLIC, until the migration grants it (`service_role` keeps new `public`
  and `kaibot` functions). In production the `net` part may be a no-op, because its objects are
  `supabase_admin`'s; 0059's NOTICE says which, and moving pg_net out of `public` is then the route.
  **Production, 30 Nov 2026 (0059 applied 12:44 UTC):** the default privileges took; `net` did not (`anon` keeps
  USAGE on `net` and EXECUTE on 12 functions). Closing it is a separate, reviewed plan (#892).
- **Owner steps** (settings no pull request can change):
  1. Settings > General > Pull Requests: tick "Automatically delete head branches" (477 branches on 28 Nov 2026).
  2. Actions > the workflow `ci-experiment-221` (still active from a branch of 16 Nov) > "..." > Disable workflow.
  3. Supabase > Authentication > Users: delete the unconfirmed account of 24 Nov 2026 if it is not the helper
     about to be set up (it takes one of the five seats).
  4. Supabase > Authentication > Multi-Factor: enable TOTP and enrol the owner's account (O-26). Leaked-password
     protection: see the table above (Pro plan).
- **CSP reports (O-16, #892).** The policy (enforced since O-11) sends its violations to `/api/csp-report`
  (`apps/web/api/csp-report.ts`; `report-uri` and the Reporting API's `report-to csp`). Each violation is one line
  in Vercel's function logs, `csp-report: <directive> blocked <origin>`, with nothing else (no path, query, page,
  sample or address). It accepts POST only, the two report formats only, at most 8 KB, under a per-instance rate
  limit. Read those lines before switching the policy to enforcing.
- **Dead policies (O-16).** The owner-select policies on `kaibot.headline` and `kaibot.earnings_calendar` could never
  apply (no USAGE on `kaibot` for `authenticated`). Migration 0060 drops them (QA-Ops, handed over by Product on
  30 Nov 2026). RLS stays on with no `authenticated` policy, so a grant added by mistake would show no row.

## Types and import rules (non-blocking)

CI job `hygiene` runs `mypy` (config in `pyproject.toml`, `[tool.mypy]`) and `lint-imports` (`[tool.importlinter]`).
It is `continue-on-error`; the counts appear in the job summary. Make it blocking once the counts reach zero.

Import rules: live code (`engine`, `risk`, `broker`, `agents`, `strategies`, `features`, `news`) must not import
`kaibot.replay`, and `kaibot.replay` must not import `kaibot.engine`. `evaluation`, `ingest` and `common` are shared.

Baseline on 12 Nov 2026 (branch of #122, main @ the PR's base):

| Check | Count |
|---|---|
| mypy | 254 errors in 44 of 104 files |
| live must not import research | broken: 19 import chains (for example `strategies.orb`, `strategies.news_continuation`, `strategies.spy_momentum` -> `replay.data` / `replay.features`; `engine.shadow` -> `replay.sim`) |
| research must not import live engine | broken: 1 (`replay.config_replay` -> `engine.userconfig`) |

## Migration record (#361)

`tests/test_migrations_pending_hygiene.py` (repo only, no database or network) fails when `docs/ops/migrations_pending.md` and `migrations/` disagree: file numbers must be unique and run 0001, 0002, ... without gaps; every file has exactly one `- NNNN: applied ...` or `- NNNN: pending ...` entry; the "Last checked against main on <date> (<set> applied; <set> pending)" summary matches the list (`none pending` when nothing is); every pending migration has a step, steps run 1, 2, ... and name real files, and an entry's "step N" is its own row; no migration header claims a status (no `-- APPLIED` or `-- NOT APPLIED` line; a header cannot be updated when a file is applied, so the status lives only in `docs/ops/migrations_pending.md`, #368). No other runbook in `docs/ops/` may call a migration file (backticked, `NNNN_name.sql`) `not applied` or `pending` while the list says applied (#686: `failsafe.md` said so of 0017 and 0019 for two weeks). CI runs the file in the suite and again as its own job `migrations-record`, so it can be required on `main` by name. So a new migration's PR adds its file, its list entry, its step and the summary together.

## Dead code

Removed in #122 (no caller): `src/kaibot/engine/run.py`, `docker/` (superseded by the root `Dockerfile` and
`compose.yaml`), `apps/api` and its test, `src/kaibot/store/`, `src/kaibot/features/bloodbath.py` and its 307
indicator parity cases, and 13 `.env.example` keys nothing reads.

Kept (each has a caller or belongs to another team's open work): `strategies/dip_reversal.py` (still every level's
live rule in `profiles.yaml`), `broker/base.py` (`tests/unit/test_broker_protocol.py`), `engine/alpaca.parse_movers`
(movers parity test; engine code), `shadow_costs.max_fill_qty`, `core.new_idempotency_key`,
`scripts/make_bloodbath_fixtures.py` (still records the movers fixture), the unused tables `kaibot.universe_daily`,
`kaibot.macro_event` and column `daily_result.cash_ret` (dropping them is a production migration).

## CI speed (#221)

The suite runs in two disjoint parts on two runners, each with 4 pytest-xdist workers (dev group):
`KAIBOT_TEST_SHARD=1/2` and `2/2` (hook in `tests/conftest.py`, helpers in `tests/ci_shard.py`). Every test lands in
exactly one part (CRC32 of its node id), so the two jobs together run exactly what one plain `pytest -q` runs;
`tests/unit/test_ci_shard.py` checks that. No test was skipped, removed or weakened; the collected count did not fall
and every Hypothesis `max_examples` is unchanged.

Jobs: `python-tests (1/2)` and `python-tests (2/2)` run lock check, ruff and their part; `python` waits for both and
fails unless both passed (it runs even when they fail, so it is never "skipped"). `python` stays the check to require.

Measured on PR #227 (`ubuntu-latest`, public repo: 4 vCPU, 16 GB):

| Setup | pytest | Notes |
|---|---|---|
| before: one job, serial `pytest -q` | 837 s (job 14 min 10 s) | |
| one job, `-n 4 --dist loadscope` | 262 s | big modules pin one worker |
| one job, `-n 4 --dist worksteal` | 194 to 384 s | runner CPU decides: about 250 s on Xeon 6975P / EPYC 9V74, about 380 s on EPYC 7763; peak memory 7 to 8.9 GB of 16 GB |
| two parts, `-n 4 --dist worksteal` each | 127 to 222 s per part | chosen: push to green `python` 3 min 56 s, 3 min 06 s, 2 min 51 s on three runs in a row (slowest part ran on EPYC 7763); peak memory 4.3 to 7.0 GB per runner |

Tried and dropped: `OMP_NUM_THREADS=1` (no change), 6 workers (no change: a 4 vCPU runner is 2 cores with SMT),
turning off the warnings plugin (no change; the ~124,000 pandas `Series.values` deprecation warnings come from
`src/` and are left to their owners). Caching does not help: install and lint take under 10 s, pytest is the rest.

Run the same thing locally: `uv sync`, then `uv run pytest -q -n auto --dist worksteal`, or one part with
`KAIBOT_TEST_SHARD=1/2 uv run pytest -q -n auto`. Plain `pytest -q` still works and runs everything serially.
Every CI log ends with the 30 slowest tests (`--durations=30`) and the job summary shows peak memory and CPU model.
If the repo turns private (2 vCPU, 7 GB runners), use `-n 2`.

### Only what a pull request needs (audit 4 T-8, #1216)

12 Dec 2026: 61 pull-request `ci` runs, median 47 minutes, 30 of them cancelled by hand. Since #1216:

- **Concurrency.** `ci`, `replay`, `stateful` and `supply-chain` (like `dst`) cancel an older run of the same pull
  request when a newer push arrives. On main every commit is its own group (its sha): never cancelled, never queued
  behind another, so each commit of main finishes its own tests.
- **Changes job.** `changes` reads the files of the merge commit (`git diff HEAD^1 HEAD`) and
  `.github/scripts/ci_changes.py` decides; the job summary says what it chose. A push to main, a merge group, a run by
  hand and any change outside `docs/` and `apps/web/` run everything. A docs-only change runs no `web` and no
  `image`, and only the test files that read docs (they name `docs` or a changed file's base name); a web-only change
  runs `web` and the test files that read `apps/` (vercel.json, the CSP, ci.yml's web steps). `web` also runs when a
  file the web code or its tests read changes (docs/design/brand, src/kaibot/engine/config.py, config/...).
- **Required checks still report success.** `python`, `python-tests (1/2)`, `python-tests (2/2)` and `web` always
  run; what a change does not need is skipped step by step inside them, never by a job-level `if` (a skipped job
  reports `skipped`, which km2.sh and the ruleset do not take as success). `tests/unit/test_ci_changes.py` holds
  ci.yml to this.
- Any miss of the rules above is caught on main, which always runs everything.

Owner or Product steps, not done here: a merge queue on main (ruleset setting; `ci` already listens to
`merge_group`, `dst` does not yet, and km2.sh merges by REST and would have to enqueue instead); four test shards
(the required check names `python-tests (k/2)` are in the ruleset and in km2.sh, so both change in the same step);
DST `seeds` as a required check.
