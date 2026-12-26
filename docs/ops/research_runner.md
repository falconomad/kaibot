# Research runner (owner's Mac mini)

> **After the move** ([one_kaibo_folder.md](one_kaibo_folder.md), not before): `~/Projects/kaibot` below is
> `~/Library/Kaibo/engine`, and `falconomad/kaibot` is `falconomad/kaibo`. Secrets and backups stay where they are.

Product works in the cloud, with no access to the Mac, its data or its secrets. The research runner lets Product
queue **approved** research commands in the repo. The Mac runs them and the results come back to GitHub as issue
comments, so the owner doesn't have to paste anything.

The runner works in a checkout of its **own**, `~/Projects/kaibot-runner` (a second clone, made by
`install_runner.sh`), never in the engine's `~/Projects/kaibot` (QA-Ops audit, 25 Nov 2026: below).

| Piece | Where |
|---|---|
| The runner's checkout | `~/Projects/kaibot-runner` (`KAIBOT_RUNNER_CHECKOUT`); the engine's stays `~/Projects/kaibot` |
| Queue (Product edits this) | `ops/runner/queue.yaml` |
| Allow-list (QA-Ops key + owner) | `ops/runner/allowed.yaml` |
| Runner, one tick | `scripts/research_runner.py` |
| launchd template, every 15 min | `ops/runner/com.kaibot.research-runner.plist` |
| Install / uninstall / status | `scripts/install_runner.sh` |
| State, outside git (`data/` is ignored), in the runner's checkout | `data/runner/done.json`, `runner.log`, `logs/<id>.log`, `out/<id>.md`, `paused.json` |
| Tests (fakes only, no network) | `tests/unit/test_research_runner.py` |

## How Product queues a job

1. Add an entry to `ops/runner/queue.yaml`, either in a PR (it runs once merged) or as a direct commit to `main`.
   Only `main` is ever run.

   ```yaml
   jobs:
     - id: gbm-prereg-2026-11-24            # unique, [A-Za-z0-9._-], max 64; never reuse an id
       script: scripts/trend_momentum_gbm.py
       args: ["--cost-model", "v2"]
       posts_to_issue: 474
   ```

2. Check it locally or in the cloud: `python scripts/research_runner.py --check` (exit 1 if any job would be
   rejected). CI runs `tests/unit/test_research_runner.py::test_the_committed_queue_is_valid`, so a bad entry fails
   the PR.
3. Within about 15 minutes the Mac pulls `main` into the runner's checkout, runs the job, and posts on the issue a comment headed
   `Research runner job <id>`: the status (`ok`, `failed` or `timeout`), the exit code, the minutes taken, the commit,
   and the last 150 lines of output (redacted). A rejected job gets a comment that gives the reason and is never run.
   An optional `note:` (one line of plain text, at most 200 characters) is printed as **Label:** in that comment
   and in the results pull request (#812: `note: re-run after #812 (726-key universe)`).
4. To run the same thing again, add a **new** id. Ids in `done.json` are skipped forever, including jobs that
   failed, timed out, were rejected or were interrupted.
5. **Order is not enough: say what a job needs (#872, audit 3 O-7).** An optional `needs: [<id>, ...]` lists jobs
   that must have finished `ok` before this one runs. A job that writes `docs/research/results/` (an export or a
   re-score) and has a `note:` also needs every earlier job with the same note: the batch it summarises. A need is
   also met by a job queued **after** it with the same script and arguments that finished `ok` (the same run queued
   again under a new id); an earlier job with the same arguments never counts. A job whose need has not run yet
   is `waiting` (it runs on a later tick); one whose need failed, timed out, was rejected or was interrupted is
   `blocked`, and the runner posts one comment on its issue saying which need. Neither is written to `done.json`.

   ```yaml
     - id: gate-v3-1-rescore-after812-complete-2026-11-30
       script: scripts/gate_v3_rescore.py
       args: []
       posts_to_issue: 812
       needs: [index-core-book-80-after812-rerun-2026-11-30]
   ```

6. **Weekly jobs (#874).** A job that must run every week goes under `weekly:` at the end of `queue.yaml`, with a
   `weekday` (New York time) instead of `needs`. The runner runs it once per ISO week, on the first tick on or after
   that weekday, under the id `<id>-<YYYY>-w<NN>` (`gate-c-tracking-2026-w49`), so `done.json` still runs each id
   once; a week the Mac is off from that weekday to Sunday is not made up later. Its results PR is
   `runner/<id>-<YYYY>-w<NN>`. Heavy weekly jobs keep out of the quiet window like any other.
   **Once each weekday, on purpose (#2051, audit 8 D8-11).** The rule tests (decision 30, item 7) and the tests of saved
   Custom versions (#1909) are five weekly entries each, at most 3 a day. They run on the first ticks of the New York
   weekday (from 00:00 ET, about 06:00 Berlin). One queued after that day's run is played on the next weekday: up to a day
   later, on Monday when it was queued on a Friday or at the weekend. A Custom run never waits for its test. The pages
   say so.
   The Gate C tracking job stops before its hold-out read, with the reason in its comment, when the newest run is not
   the standard rule at one level (R2-QUANT-4): a Custom profile, the market filter off, or a level change during the
   run. The replay cannot repeat such a run yet, and a page of it would read as "live trading is not tracking the test".
   That is no fault (R3-OPS-4): the job ends well, its comment on #874 says "NOT COMPARED" and why, and the runner's
   check stays green. A record that cannot be read, a journal that does not say what the run's profile is, a fired stop
   rule and a store that stopped getting new days are still alarms.
   The Gate C tracking job also waits for the last session's daily prices (`after_prices`, #1972): it is deferred until
   the night's refresh has them, at the latest until 03:30 New York time. A page made without them says "not there
   yet"; only a session missing after that time is the "store has probably stopped" alarm.

   ```yaml
   weekly:
     - id: gate-c-tracking                 # max 52 characters: the week is added to it
       script: scripts/tracking_report.py
       args: []
       weekday: monday
       posts_to_issue: 874
   ```

   A script whose allow-list entry names a `holdout_opening` (the weekly Gate C tracking, `scripts/tracking_report.py`)
   runs **only** as a weekly job; a one-off job of it is rejected. The runner appends `--open-holdout <that opening>`
   itself (`--open-holdout` stays a flag no job may pass) and starts the run only while the opening has reads left in
   the runner checkout's `data/holdout_access.jsonl`: one weekly run is one read, so the 13 reads of
   `2026-11-30.trend_momentum.gate_c_tracking` cover 13 weeks. Once they are used the week's run is `exhausted`: not
   started, one comment on the issue; a further read needs a new opening in `config/holdout.yaml` and in
   `allowed.yaml`. The owner no longer runs `tracking_report.py` by hand: a hand run in the engine's checkout would
   log its read in that checkout's `data/` instead, out of the runner's count.

Allowed scripts and flags (the full patterns are in `allowed.yaml`):

| Script | Flags | Notes |
|---|---|---|
| `scripts/index_core.py` | `--start --end --universe --fixture` | heavy, 180 min |
| `scripts/index_core_book.py` | the same + `--control-runs` | heavy, 240 min |
| `scripts/trend_momentum_gbm.py` | the same + `--cost-model --control-runs` | heavy, 240 min |
| `scripts/fetch_sec_fundamentals.py` | `--status --build --refresh --max-age-days --limit` | SEC, gets `--env`, heavy, 120 min |
| `scripts/fetch_listings.py` | `--since --first-bars --limit --status --build --report` | #376: SEC history (`--since`) and Alpaca first bars (`--first-bars`, paper keys); gets `--env`, sec, heavy, 120 min; writes `data/listings/` only. Not `--prices` |
| `scripts/fetch_minute_pit.py` | `--end --per-min --max-minutes --limit --status --report` | #794: the 15:45-15:59 ET minutes of every point-in-time member (paper keys, data host only); gets `--env`, heavy, 240 min; at most 40 requests a minute by default (99 by the pattern); `--end` never in the hold-out; writes `data/bars_1550/` only |
| `scripts/fetch_daily.py` | `--key --retry-holes --per-min --status` | #812: exactly one point-in-time key of the daily store (`SYMBOL@ASOF`, only a key `sp500_pit.Membership` names), as of its date; paper keys, data host only, at most 40 requests a minute; gets `--env`, heavy, 30 min; under the daily fetch lock (the engine's `data/fetch_daily.lock`); a complete key is skipped; writes `data/daily/` only |
| `scripts/check_pit_store.py` | `--json --complete --manifest` | #843 (M23): the point-in-time store check, read-only (no network, no keys, no writes; counts, key names and dates, no price and no rule result); reads the engine's store through the runner's `data/daily` link with `main`'s membership; heavy, 15 min; never `--data` or `--universe-file` |
| `scripts/report_851_rows.py` | none | #851 (M23 10C.9): the hole log's rows for WBD and CTRA (`data/universe/holes.csv`) and ELV's `cash_dividend` rows with symbol ANTM (`data/daily/corporate_actions.parquet`: count, dates, per year); with a store, WBD's and CTRA's rows recomputed from it by the nightly check's `sp500_pit.hole_log` (those decide) and their store keys from `data/daily/keys.csv` (status, first and last bar, a hole's reason); read-only (no network, no keys, no writes; names, dates and counts only); 5 min; never `--data` |
| `scripts/momentum_core.py` | `--version --universe --end --costs --earnings` | #812: the core pit runs of `trend_momentum`, `mom_12_1_band` and `mom_12_1_band_nofilter` only; `--universe pit`, `--end 2024-12-31`, `--costs v1`, `--earnings off` only; heavy, 180 min; logs trial rows |
| `kaibot.engine.research` | `--strategy --level --universe --end --costs` | #870 (owner step C5): the engine + SimBroker run of `trend_momentum` only, `--level balanced`, `--universe pit`, `--end 2024-12-31`, `--costs v1` only; the one engine-named target the runner allows (`FORBIDDEN_TARGET_EXCEPT`, this exact name; never `env`, `writes`, `engine_journal` or `holdout_opening`): no engine process, no lease, no key, no broker; writes `data/reports/` and one counted trial row in `data/trials.jsonl` only; heavy, 240 min |
| `scripts/export_results.py` | `--rule` | 20 min; `writes: docs/research/results/`, opened as a PR by the runner (below) |
| `scripts/market_alarm_report.py` | `--start --end --flags-only --rankings-only` | heavy, 60 min |
| `kaibot.agents.evalset.golden` | none | the stub run only (`--live` costs money, `--record` writes a tracked file) |
| `scripts/shadow_results.py` | none | 10 min; the helper's sign-in only, no `--env` (below) |
| `scripts/tracking_report.py` | none | #874: **weekly job only**; gets `--env` (the paper record, read only), `--journal` (the engine journal's path; the script copies it read-only) and `--open-holdout 2026-11-30.trend_momentum.gate_c_tracking` from the runner; heavy, 60 min; `writes: docs/research/results/tracking/` |

`scripts/shadow_results.py` (#371) prints the same four tables as `scripts/shadow_results.sh` without any
write-capable key: it signs in as the helper (`~/Projects/kaibot-secrets/helper.env`, `docs/ops/helper_role.md`) and
calls the read-only `kb_helper_shadow_results()` of migration 0047. It never gets `--env`, never reads `DATABASE_URL`
or the service key. Until 0047 is applied it prints "migration 0047 is not applied yet" and exits 3 (the job is
posted as `failed` with that line). Without `helper.env` it says so and exits 2.

## Files a job writes in the checkout

Some jobs write tracked files: `scripts/export_results.py` rewrites `docs/research/results/`. Left on disk, they
made the next `git pull --ff-only` fail and every later job stall until the owner committed by hand. After every job
the runner now looks at the checkout (`git status --porcelain -z --untracked-files=all`; ignored paths such as
`data/` and `.venv/` are not changes):

- **Clean:** nothing to do.
- **Changes only inside the job's `writes:` folders** (per script in `allowed.yaml`, folders under `docs/` only):
  the runner checks each file (a regular file, at most 2 MB, UTF-8, and nothing in it that redaction would hide:
  no key, token, email or home path), commits them on a new branch `runner/<job id>` as
  "Kaibot research runner" (a noreply address, never the owner's), pushes **that branch only** to
  `https://github.com/falconomad/kaibot.git` with the runner's own token (below; `gh auth git-credential` with
  `GH_TOKEN`), opens a pull request
  with `gh api --method POST repos/falconomad/kaibot/pulls`, and puts the PR link in the job's result comment.
  Then `git checkout main`: local `main` was checked to equal `origin/main` before the commit, so switching back
  changes only the committed paths on disk. There is no `git reset --hard` and no `git clean`, so `data/` and any
  other untracked file are never touched. The commit message and PR body say they came from the research runner
  and are redacted like comments. The PR is reviewed and merged like any other.
- **Anything else** (a change outside those folders, a file that fails the checks, the checkout not on `main`, local
  `main` not equal to `origin/main`, a git error): nothing is committed, moved or removed. The result comment
  carries a **Warning** with the paths, `data/runner/paused.json` records the job, and the runner runs no more
  jobs (and does not pull) until the checkout is clean. Once it is, the next tick logs "jobs resume" and carries on.

Without gh, or without a usable runner token (below), the results are committed on the local branch `runner/<job id>` and not
pushed, and the checkout still goes back to clean `main`, so nothing is lost and later jobs still run. The runner
never pushes to `main` and never pushes any branch but `runner/<job id>`.

## Its own checkout (QA-Ops audit, 25 Nov 2026)

Until 25 Nov 2026 the runner and the live engine shared `~/Projects/kaibot`: the runner's `git pull` every 15
minutes, market hours included, changed the files the running engine imports lazily (about 33 imports inside
functions), and any engine restart then ran unreviewed `main`. Now:

- **Two checkouts.** The runner runs only in `~/Projects/kaibot-runner`, a second clone of the same repository
  (not a `git worktree`: a worktree shares the engine's `.git` and cannot check out `main` beside it). It pulls,
  commits its `runner/<id>` branches and checks out `main` there only. The engine's checkout is never pulled,
  checked out or written by the runner.
- **The runner refuses the engine's checkout.** Every tick first compares its checkout with the engine's
  (`KAIBOT_ENGINE_CHECKOUT`, which `install_runner.sh` writes into the runner's plist; `~/Projects/kaibot`; and the
  `WorkingDirectory` of `com.kaibot.engine`'s plist, which it only reads). The same folder, or one inside the other,
  and the tick logs `refused: ...` and stops: no pull, no job (`main()` exits 3). So an old install still in the
  engine's checkout stops by itself at its first tick after this change is on `main`, until it is moved (below).
- **`.venv`.** `~/Projects/kaibot-runner/.venv` is a link to the engine's `.venv` (the same packages; the runner
  never installs into it). To give the runner its own, remove the link and make one there
  (`python3 -m venv .venv && .venv/bin/pip install --require-hashes -r requirements-research.txt`, with the ml extras
  for `trend_momentum_gbm.py`).
- **`data/`.** The runner has a `data/` of its own. `install_runner.sh` links into it each folder of the engine's
  `data/` that the jobs read (`daily/`, `bars_1m/`, `earnings/`, ...), **except** `data/live` (the engine's journal and
  state), `data/runner`, `RELEASE`, `HOLD` and `release_history.log`, which are never linked. A folder the engine
  makes after the install (`data/alt` of the new-listing watch, #376) is linked at the runner's next tick by the same
  rule (`research_runner.link_engine_data`; `runner.log` says "linked ..."); nothing is copied or removed. What the jobs write
  (`reports/`, `alarm/`, `fundamentals/`) is the runner's own: copied once from the engine's (an
  APFS clone, no extra space), then written only in the runner's checkout. **The trial registry is not copied
  (#873, decision 21):** `data/trials.jsonl` is a link to the engine's, so the owner's hand runs and the runner's
  jobs append to one file (each append takes the lock `trials.jsonl.lock` beside the real file) and every gate count
  reads the same rows. An install made before #873 has a copy of its own, and `install_runner.sh` warns about it.
  To merge the two, once, with no job running:
  `.venv/bin/python scripts/trial_registry.py compare ~/Projects/kaibot/data/trials.jsonl data/trials.jsonl` (exit 1:
  they differ), then `... union --into ~/Projects/kaibot/data/trials.jsonl data/trials.jsonl --yes` (append-only),
  then move the runner's copy aside (`mv data/trials.jsonl data/trials.jsonl.before-873`) and run
  `./scripts/install_runner.sh` again: it links the engine's. A tick refuses a `data/` that is itself
  a link, or any link in it into the engine's `data/live`, `data/runner`, the whole `data/` or the engine's code. A
  job that writes `data/live/...` writes the runner's own folder, never the engine's.
- **The engine says when its checkout drifts.** At every start `run_engine.sh` runs `scripts/checkout_drift.sh`:
  one `WARNING:` line in `engine.log` when the engine's checkout has uncommitted changes or is ahead of or behind
  `origin/main` (as of the last fetch). Informational only: the engine starts either way (a pinned release is
  behind `main` by design).

## Safety rules

- **The allow-list only.** A job names a key of `allowed.yaml` and nothing else. The runner refuses an allow-list
  that names the engine, its service, its lease, `run_engine`, `go_live` or anything outside `scripts/` or the
  `kaibot` package. The one exception (#870) is the engine's research command `kaibot.engine.research`, by that exact name: the decision
  core on SimBroker over the daily store, with no key, no lease and no engine process, and no `env`, `writes`,
  `engine_journal` or `holdout_opening` in its entry. No shell is used anywhere: each job is an argv list run with `.venv/bin/python`, with
  `PYTHONPATH=src`.
- **Arguments are validated.** Each flag must be listed for that script and its value must fully match the
  pattern (ASCII only). A flag may not appear twice, and there is a cap on the number and length of arguments.
  `--env`, `--data`, `--out`, `--root`, `--trials`, `--universe-file`, `--open-holdout`, `--live` and `--record`
  can never be allowed. Every allowed flag must be a real `add_argument` option in the script's source. argparse
  expands abbreviations (`--d` becomes `--data`), so an abbreviation can never slip through.
- **Secrets.** The runner never opens `~/Projects/kaibot-secrets/.env`. The one file it reads from that folder is
  its own GitHub token, `runner_gh_token` (below), which no job ever sees. For a script marked `env` it adds
  `--env <that path>`, and the script reads only the line it needs. A job starts with a short, fixed environment
  (`HOME PATH LANG LC_ALL TMPDIR TZ SSL_CERT_FILE`, plus `PYTHONPATH`). The runner's own environment, including any
  `GH_TOKEN`, is never passed on.
- **Redaction.** Before anything is posted or saved to `out/`, the runner blanks API keys and tokens
  (Anthropic, GitHub, AWS, Alpaca, Databento, Supabase, Vercel, Expo, age private keys, JWTs), Healthchecks ping
  addresses, `NAME_KEY=value`-style assignments, bearer tokens, emails,
  URLs that carry credentials, private keys and long high-entropy strings. It also replaces the home directory
  with `~`. A rejection reason is posted inside a code block, so text from the queue cannot @-mention anyone. The full raw log stays on the Mac in
  `data/runner/logs/<id>.log`. Redaction works by pattern, so treat a posted comment as public.
- **One job at a time.** A lock (`data/runner/runner.lock`) is held for the whole tick, and launchd never starts
  a second copy while one is running. Each tick runs at most 6 new jobs.
- **SEC.** A job marked `sec` also takes `data/runner/sec.lock`. It is **deferred** to the next tick, not marked
  done, while that lock is held or while another bulk SEC fetcher (`fetch_earnings_dates`, `fetch_fundamentals`,
  `fetch_spinoffs`, `fetch_listings`, `fetch_sp500_history`, `fetch_sec_fundamentals`) is running on the Mac.
- **One SEC window for the whole Mac (audit 2 7.6, #716).** That guard sees only bulk fetchers. Every SEC
  request now also takes a slot from one window shared by every process: the engine's 8-K feed, the nightly
  `collect_alt`, `fetch_earnings_dates`, `fetch_listings`, `fetch_sec_fundamentals` and anything else on the
  `sec_edgar` budget. The window is a file under a flock, `data/ratelimit/sec_edgar.slots`, with at most 8 requests
  a second in total, spaced 125 ms apart (SEC allows 10 per IP). Each process keeps its own 5 a second as well
  (`config/sources.yaml`, `shared_budget_per_s`; `src/kaibot/common/ratelimit.py`, `SharedWindow`). Jobs get
  `KAIBOT_RATELIMIT_DIR=<engine checkout>/data/ratelimit`, so they share the engine checkout's file, not this
  checkout's. If the file cannot be used, a process logs one warning and keeps its own budget only. **Not covered:**
  an engine in Docker (its container has its own `data/ratelimit`, and a flock does not cross the Docker Desktop VM).
  With `KAIBOT_HEADLINE_EDGAR` off, the default, the engine sends no SEC request at all.
- **Runaway jobs.** Every script has a timeout. When it passes, the job's whole process group gets SIGTERM, then
  SIGKILL. A job is recorded as `started` before it runs, so a job that crashes the Mac is not started again on
  its own. **Interrupted jobs (#872).** A running job holds the runner's lock for its whole run, so an entry still
  `started` when a tick holds the lock has no process: the tick that ran it died (the Mac went down or slept, or
  the runner was killed). That tick marks it `interrupted`, keeps a note in `data/runner/out/<id>.md`, posts one
  comment on its issue naming the queued jobs that need it, and blocks them (step 5 above). To run it, queue it
  again under a new id.
- **Only a commit whose checks passed (#837, audit 3 O-1).** Before its first job, a tick reads the GitHub check
  runs of the commit it has checked out: those of its push to main (`actions/runs?event=push&head_sha=<sha>`, then
  each run's checks; the same jobs as on the pull request), with the runner's own credentials, else an anonymous read:
  the repository is public. Every check must have ended `success`, `skipped` or `neutral`, and the required `python`
  check must be among them. **Nightly runs do not count (R3-OPS-1):** GitHub hangs every scheduled or dispatched run
  (website, soak, fuzz, drills) on the same commit; a red one there is its own alarm and holds no job.
  - A red check: no job runs (`no job runs on <sha>: red check(s) on the commit: ...` in `runner.log`). At first this
    is no runner alarm: main's red check is CI's own alarm. The jobs stay queued and run on the first tick after main
    is green again. **Held for more than a day** they are one: the fail ping "runner held for more than a day: no job
    has started since ..." (since when is in `data/runner/held.json`), until a job may start again.
  - A check still running, or no `python` check yet (CI starts a few seconds after a merge): no job runs this tick;
    the next tick looks again.
  - Checks that cannot be read (GitHub down, a bad answer): no job runs, and the tick sends the runner's fail ping
    ("runner ran nothing: cannot read the commit's checks: ...").
  A tick with nothing to run does not ask.
- **Market hours.** Allowed (stakeholder, #600, 24 Nov 2026). Heavy jobs run under `nice -n 10`, so the engine
  keeps priority.
- **The quiet window around the close (audit 2 7.8, #718; one window for all jobs since #1966).** The engine sends its
  daily orders in the 10 minutes before the close, so no job, heavy or light, runs from 20:00 to 21:30 UTC on a
  trading day. In detail (`research_runner.quiet_window`, NYSE sessions from `kaibot.ingest.nyse_sessions`): from an
  hour before the close to half an hour after it, on a full session never ending before 21:30 UTC. In summer the close
  is 20:00 UTC, so the window is 19:00 to 21:30 UTC; on a 13:00 close it is 17:00 to 18:30 UTC (24 December). A
  holiday has none.
  - A job that comes due in the window is `deferred` to a later tick.
  - A job already running when the window starts is paused with SIGSTOP to its process group and resumed with
    SIGCONT when the window ends. Its log says so, and the pause does not count against its timeout. A network
    connection the job held open may time out during the pause; `common.http` retries it.
  - The launchd job runs as `ProcessType Background` with `LowPriorityIO`, so macOS throttles the runner and its
    jobs, CPU and disk, whenever the engine wants them. After this change is pulled, run `install_runner.sh` again
    so the new plist is loaded.
- **The engine.** The runner never starts, stops or restarts the engine, never touches its lease or
  `scripts/service.sh`, and never runs launchctl. It works only in its own checkout (above) and refuses to run in
  the engine's. `git pull --ff-only` runs only when the runner's checkout is on `main` and clean (a dirty checkout
  pauses the runner, see above). If the pull fails, the failure is logged and the local queue is used.
  The engine's checkout changes only when the owner (or `run_engine.sh` at a start, per the release pin) changes it.
- **Posting.** Results go out with `gh api --method POST repos/falconomad/kaibot/issues/<n>/comments` (REST, with
  the body taken from a file), signed in with the runner's own token only. If gh is missing or there is no usable
  token, the result stays in `data/runner/out/<id>.md` and the log says why ("not posted to GitHub: ..."). A copy
  is kept there either way.
- **Trust boundary.** Anyone who can push to `main` can queue jobs, and could also change the runner or the
  allow-list. Changes to `allowed.yaml` and `scripts/research_runner.py` need the QA-Ops key, and the owner should
  see them before they merge: `.github/CODEOWNERS` (#711) makes `ops/runner/**`, `scripts/research_runner.py`,
  `scripts/runner_token.sh`, `scripts/install_runner.sh` and `.github/**` owner-reviewed, which GitHub enforces once
  main's ruleset requires a code owner's review (step 4 below). Since #840 the list also covers the release and start scripts and the agents' instructions, and a code
  owner's review means something only once the agents have their own GitHub identity:
  [github_identity.md](github_identity.md).

## Its own GitHub token (audit 2 7.1, #711)

Until #711 the runner pushed its `runner/<id>` branches and posted comments with the owner's own `gh auth login`,
which can do anything the owner can, `main` included. Now it uses a fine-grained personal access token
for this one repository, read from `~/Projects/kaibot-secrets/runner_gh_token` (outside the repository; mode 600;
`KAIBOT_RUNNER_GH_TOKEN_FILE` names another file). Every gh call and the push get it as `GH_TOKEN`, with an empty gh
config folder of the runner's own (`data/runner/gh`), so gh cannot fall back to the owner's login; every other git
credential helper is switched off for the push. The runner refuses a file that is a link, belongs to another user,
can be read by others, or holds anything but a fine-grained token (`github_pat_...`): a classic token (`ghp_`,
every repository of the account) and gh's own login token (`gho_`) are refused. Then nothing is pushed or posted,
the results stay on the local `runner/<id>` branch and in `data/runner/out/`, and `runner.log` says why.

**Until the token is installed (Product, 26 Nov 2026: nothing may stop working while the owner's setup waits).**

| The token file | What the runner uses | Said where |
|---|---|---|
| not there at all, and no token was ever used | the owner's `gh auth login`, exactly as before #711 | `runner.log`: one `WARNING: owner login in use ...` per tick; `install_runner.sh --status`: "owner login in use; install runner token" |
| there and valid | the runner's token only; the first use writes `data/runner/runner_token_in_use` | |
| not there, but a token was used before (`runner_token_in_use` exists) | nothing: no push, no post; **never** the owner's login again | `runner.log` and `--status` ("MISSING after it was in use") |
| there but bad (a link, a dangling link, another owner, readable by others, a classic or gh-login token) | nothing: refused, **never** a fall-back to the owner's login | `runner.log` ("the runner token is refused") and `--status` ("REFUSED") |

**A token that is there but does not work is an alarm (R3-OPS-5).** The runner's check gets the fail ping "runner cannot
send its results: ..." and stays red until the token works: a bad file at once, a token GitHub does not take (expired,
taken back) after one hour. Jobs run on. Their comments are kept in `data/runner/out/` (listed in
`data/runner/unsent.json`) and are sent by the first tick after the token works again. A results branch is not: it stays
on the Mac as `runner/<id>`, and the comment says "not pushed".

So the owner's login stops being used the moment a valid token is installed, and a mistake in the file can only
stop the pushes, never widen them. To go back to the owner's login deliberately (not recommended), delete both the
token file and `data/runner/runner_token_in_use`.

**What the token can do, and what it cannot be limited to.** Fine-grained tokens are limited by repository and by
permission, **not by branch**: "Contents: write" lets the token push any branch or tag of the repository. So the
branch limit comes from two other places: the runner's own code pushes only `refs/heads/runner/<id>` (and refuses
anything else), and **main's ruleset** (step 4) refuses a direct push to `main` from anyone, this token included.
Without that ruleset the token can push to `main`: `runner_token.sh --check` says so in a WARNING line. A GitHub App
or a second "machine" GitHub account would limit it further; not done here.

**Setup (owner, about 10 minutes, any time; no secret goes into the repository or a chat):**

1. **Make the token.** github.com > Settings > Developer settings > Personal access tokens > **Fine-grained tokens**
   > Generate new token:
   - Token name `kaibot-research-runner`; Expiration 90 days (put a reminder in your calendar to renew it; the
     runner's check goes red when it has expired);
   - Resource owner `falconomad`; Repository access **Only select repositories** > `falconomad/kaibot`;
   - Repository permissions: **Contents: Read and write** (push `runner/<id>`), **Pull requests: Read and write**
     (open the PR), **Issues: Read and write** (post the result comment). Metadata: Read is added by GitHub.
     Nothing else: no Workflows (so it can never change `.github/workflows/`), no Administration, no Actions, no
     Secrets. No account permissions.
   - Generate, and copy the token (shown once).
2. **Install it on the Mac** (the paste is not shown and not kept in the shell history):
   ```bash
   ~/Projects/kaibot-runner/scripts/runner_token.sh --install
   ```
   It writes `~/Projects/kaibot-secrets/runner_gh_token` (mode 600) and runs `--check`: mode, kind, the login it
   signs in as, that it reaches `falconomad/kaibot`, its expiry, and main's rules.
3. **Nothing else changes for the runner.** From its first tick with the token it ignores your own `gh auth login`
   for good (you may keep it for yourself). `install_runner.sh --status` shows the token check.
4. **Main's ruleset (audit 2 5.1, the owner's action).** github.com/falconomad/kaibot > Settings > Rules >
   Rulesets > New branch ruleset: name `main`, Enforcement **Active**, target **Default branch**; tick **Restrict
   deletions**, **Require a pull request before merging** with **Require review from Code Owners**, **Require status
   checks to pass** (`python`, `migrations-record` and the `supply-chain` checks), **Block force pushes**. Bypass
   list: empty, or "Repository admin" set to **For pull requests only**, never "Always": the token acts as you (an
   admin), and an "Always" bypass would let it push to `main`. Note that GitHub never lets an author approve their
   own pull request, so with Code Owner review required, a PR under your own login that touches the paths above
   needs that "for pull requests only" bypass to merge (the #600 trust question in the audit).
5. **Check it:** `~/Projects/kaibot-runner/scripts/runner_token.sh --check` ends with "main's rules: ...
   pull_request ...: a direct push to main is refused". The ticket's test, once that line shows: from a scratch
   clone, `GH_TOKEN=$(cat ~/Projects/kaibot-secrets/runner_gh_token) git -c credential.helper= -c
   'credential.helper=!gh auth git-credential' push origin HEAD:main` after an empty commit
   (`git commit --allow-empty -m probe`) must be refused with "protected branch" / "repository rule violations".

To retire it: `./scripts/runner_token.sh --remove` and delete the token on GitHub (Settings > Developer settings).
Not done in #711: running the runner as a separate macOS user that cannot read the secrets folder (the issue's
second half); until then a job could still read files of the owner's user (see "Safety rules"). That is #837, next.

## Its own macOS user (#837, audit 3 O-5 and O-8)

**Audit 6 O6-2 (#1550), 21 Dec 2026.** The runner runs main's head, not a release (owner decision on #1718, 17 Dec:
kept as it is), so a merged change to an allow-listed script runs on the Mac within 15 minutes, before any soak.
Until the move below, such a job runs as the owner's user and an `env` job is handed the engine's `.env`. What stands:
the green-checks gate (#837), the allow-list, argv-only jobs, the quiet window around the send, and the weekly
`.github/workflows/guard.yml` summary, which lists the week's commits to the scripts the runner may run. The move to
a user of its own (step C7 below) is what closes the `.env` and `data/daily` half.

**Until the owner's step** the runner runs as the owner's own macOS user. A job can then read everything that user
can: the secrets folder, the engine's `.venv`, its price store (`data/daily`, `data/bars_1m`) and `data/live`, and
can write them. `install_runner.sh --daemon` moves the runner to a user of its own, with its own checkout, `.venv`,
secrets folder and token, for which the engine's files are read-only and the owner's secrets folder is closed.

**Product's three decisions (8 Dec 2026, answered on PR #972):**
1. **Secrets: a folder of the runner's own.** `~<runner>/Projects/kaibot-secrets` (700, the runner's user), so the
   runner's `~/Projects/kaibot-secrets/.env` and `runner_gh_token` are its own files and no code path changes. Its
   `.env` (600) is written by `install_runner.sh` from the owner's files and holds only what the allow-listed `env`
   jobs need: `SEC_USER_AGENT` and `FRED_API_KEY` (the owner's `.env`), `ALPHAVANTAGE_API_KEY` and the **data pair**
   of the second, empty paper account (`data.env`, #712) as `ALPACA_API_KEY` / `ALPACA_API_SECRET`. Never the
   engine's trading pair (a data key equal to it is left out), never a Supabase key. Without
   `data.env` (owner step B3) the Alpaca fetch jobs say so and fetch nothing. Consequences, accepted:
   `fetch_av_earnings.py` fetches but skips the display-only calendar push (the owner's nightly job still makes
   it, #891). `tracking_report.py` (Gate C) needs no Supabase key since #1104: it reads the paper record (the `run`
   and `ledger_day` rows; Supabase's tables are replicas of them) from the same read-only journal copy as its
   `md_decision` entries (decision 2), and the allow-list passes it no `.env`. With no readable journal, no run, no
   `ledger_day` row, or a journal that does not hold the run from its first session, it stops **before** its hold-out
   read: no read is spent and no page is written.
   **Changed on 22 Dec 2026 (#1966):** the runner's user also gets a `helper.env` of its own (600, same folder). The
   first answer said "never the helper's key either", and for about a week every job that signs in as the helper
   failed unseen. The file holds exactly `SUPABASE_PUBLISHABLE_KEY`, `SUPABASE_HELPER_EMAIL` and
   `SUPABASE_HELPER_PASSWORD`, copied from the owner's `helper.env`. Nothing is written when one is missing, when the
   source names a service key, or when one of the three values is itself a service key, or when the publishable key is
   not one by its value (`sb_publishable_...` or the old anon key). A trading pair there is left out with a WARNING.
   The helper can do only what [helper_role.md](helper_role.md) lists; the service key and the owner's own
   `helper.env` stay out of the runner's reach. `--daemon` writes the file; `sudo ./scripts/install_runner.sh
   --fix-perms --user <runner user>` writes it on an installed runner.
2. **The journal: read-only, as today.** The Gate C job copies `data/live/journal.sqlite` with SQLite's read-only
   open and backup API; the runner's user cannot write the `-shm`. `install_runner.sh --daemon` tries exactly that
   read as the runner's user and prints `journal read as <user>: OK` or a WARNING. When the journal itself cannot be
   read the engine's side writes a copy for it (#1104): `scripts/share_journal.py`, run by the owner's daily job
   after the backup (and once by the install), writes `data/journal_share/journal.sqlite` with SQLite's backup API
   (folder 750, file 640, group `kaibot-trials`: the owner writes, the runner's user only reads; nothing is written
   while that group does not exist). The Gate C job reads it when `data/live/journal.sqlite` cannot be read, and its
   page says how old the copy was. The folder is never linked into the runner's `data/`. The runner never gets write
   access to `data/live` or to the copy.
3. **The trial registry: one file, shared through a group.** `data/trials.jsonl` stays the one registry (#873,
   decision 21). `install_runner.sh --daemon` makes the group `kaibot-trials` (the owner and the runner's user) and
   gives that file and its `trials.jsonl.lock` group `kaibot-trials`, mode 660: the only things in the engine's
   checkout the runner can write. Everything else there is made not writable by group or others. The registry is
   appended to only through `kaibot.evaluation.trials` (allow-listed scripts), and the nightly backup keeps a copy of
   it (`trial_registry.py compare` shows any change to old rows).
4. **The runner's stores, readable by the owner's backup** (12 Dec 2026). The owner's nightly backup copies the
   runner's `reports/`, `alarm/`, `fundamentals/`, `trials.jsonl`, `runner/done.json` and its logs. At its end
   `install_runner.sh --daemon` (or `sudo ./scripts/install_runner.sh --fix-perms --user <runner user>` alone) gives
   them group `kaibot-trials`, group read (never write) and, on macOS, an inherited ACL entry so a file the runner
   writes later (`done.json` is written 600) stays readable. In `data/runner` the group may enter and read the files
   right in it, not list it or read its folders (`gh/`, the runner's gh config). Only the runner's files are opened
   to the owner; nothing of the owner's becomes readable to the runner, and the isolation check below is unchanged.

**The ticket's check** is `scripts/runner_isolation_check.py`, run as that user (it prints no secret, writes nothing
that stays, and exits 0 only when every line is OK). `install_runner.sh --daemon` runs it before it loads the
daemon and stops if a line is FAIL:

```bash
sudo -u <the runner's user> /usr/bin/python3 ~<runner>/Projects/kaibot-runner/scripts/runner_isolation_check.py \
    --engine /Users/<owner>/Projects/kaibot --secrets /Users/<owner>/Projects/kaibot-secrets
```

Every line must be `OK`: not root and not the engine's user; the secrets folder cannot be listed and none of its
files read; nothing can be created in the engine's `.venv`, `src/`, `data/` or any folder of `data/`, and no file
there opened for writing. `INFO data/trials.jsonl` and `INFO data/trials.jsonl.lock` say whether the user can append
to the shared registry (decision 3: it can); they are not judged.

**The move (owner step C7, then one line).**
1. The owner makes a Standard user: System Settings > Users & Groups > Add User > Standard, name `kaibot-runner`,
   a password from the password manager (nobody logs in as it).
2. Product gives the owner one line to paste, after the engine's day (outside 09:30-16:00 ET):
   ```bash
   sudo ~/Projects/kaibot/scripts/install_runner.sh --daemon --user kaibot-runner
   ```
   It does, in order, and says each step:
   - the owner's secrets folder `700`; the engine's checkout not writable by group or others, except the registry
     and its lock (decision 3);
   - `~kaibot-runner/Projects/kaibot-secrets` (700) with the runner's `.env` (decision 1) and a copy of
     `runner_gh_token` (the runner's own fine-grained token, #711; the owner's copy may then be deleted);
   - the owner's agent `com.kaibot.research-runner` stopped (never during a tick) and its plist moved to
     `~/Library/com.kaibot.research-runner.plist.before-837`, so it cannot start again at login;
   - `~kaibot-runner/Projects/kaibot-runner`, a clone made as that user, with the old install's `data/runner`
     (done jobs, logs, pause, the alarm's ping URL) and `reports/`, `alarm/`, `fundamentals/` copied;
   - `install_runner.sh --prepare` **as that user**, with a `.venv` of its own from the hash-locked
     `requirements-ml.txt` (research and ml extras), made with the engine's base Python (`--python PATH` for another);
   - the checks as that user: `runner_isolation_check.py` (a FAIL line stops the move and puts the owner's agent
     back), the journal read (decision 2) and `runner_token.sh --check`;
   - the daemon `/Library/LaunchDaemons/com.kaibot.research-runner.plist` (`UserName` kaibot-runner, `HOME` its
     home, every 15 minutes, the same Background and LowPriorityIO), loaded.
3. Check: `./scripts/install_runner.sh --status` (as the owner) prints `runner user: kaibot-runner (daemon ...)`.
   `scripts/backup_local.sh` reads the daemon's checkout from then on. To undo: `sudo ./scripts/install_runner.sh
   --uninstall` and move the old agent's plist back.

## One-time setup (owner, on the Mac)

The same commands install the runner the first time and move an install that still runs in the engine's checkout
(they never touch `~/Projects/kaibot` beyond reading it, and never the engine service):

```bash
# gh for posting results; the runner signs in with its own token, not with a gh login (#711)
brew install gh
git clone https://github.com/falconomad/kaibot.git ~/Projects/kaibot-runner
~/Projects/kaibot-runner/scripts/install_runner.sh            # the runner's checkout, then com.kaibot.research-runner
~/Projects/kaibot-runner/scripts/runner_token.sh --install   # its own token ("Its own GitHub token" above)
~/Projects/kaibot-runner/scripts/install_runner.sh --status   # loaded? which checkout? the token? last log lines
```

`install_runner.sh` stops the old job first (it refuses while a tick is running: try again once it ends), copies
the old `~/Projects/kaibot/data/runner` (done jobs, logs, pause) to the runner's checkout once, so no done job runs
again, links the engine's `.venv` and data folders (above), writes the plist with the new checkout and loads it.
`--status` prints `runner checkout:` and `engine checkout:`, and a WARNING while the two are the same. The old
`~/Projects/kaibot/data/runner` is left as it was (delete it whenever you like); a local `runner/<id>` branch in
the engine's checkout from an old job that was not pushed stays there too.

**The runner's alarm (audit 2 7.4, #714).** A second, free Healthchecks.io check, separate from the engine's: period
15 minutes, grace 30 minutes. Paste its ping URL into the runner's state folder (never the secrets file, which the
runner does not read):

```bash
printf '%s\n' 'https://hc-ping.com/<the runner check uuid>' > ~/Projects/kaibot-runner/data/runner/healthchecks_url
chmod 600 ~/Projects/kaibot-runner/data/runner/healthchecks_url
```

Each tick then pings it. A good tick sends a success ping, and so does every 10 minutes of a long job. A tick sends
a fail ping, with the reason, when it was refused (the engine's checkout), was paused (the checkout holds changes
the runner will not commit), could not read the queue or the allow-list, or found less than 10 GB free on the
disk, or could not read the GitHub checks of its commit (#837). No pings at all (the runner unloaded, the Mac asleep, launchd stuck) turn the check red after period +
grace. Without the file, the runner's alarms are off and nothing else changes. `HEALTHCHECKS_RUNNER_PING_URL`
in the environment takes the file's place.

**A job that keeps failing (#1966).** The runner counts, per script, the failures in a row and their reason (the last
line of output without times, ids and paths; `data/runner/failures.json`). The second failure in a row for the same
reason (or the third in a row for any reason) turns the runner's check red, names the script, the reason and since
when, and adds one line to that run's comment on its issue. It stays red until that script succeeds; a deferred job
neither counts nor clears it. The trial registry mirror after each job is counted the same way. A script nobody will
run again: as the runner's user, `.venv/bin/python scripts/research_runner.py --clear-failure scripts/<name>.py`.

**A job that waits (audit 8 O8-7, #2039).** A job that ends with exit code 75 could not start yet: the database
function it calls does not exist (its migration is not applied), or it is the time around the close. It is not marked
done, posts nothing, counts as no failure and runs again at the next tick; `runner.log` says why. A script that has
waited for 3 days, and was tried on at least 3 different days (a Mac that was off counts none), turns the runner's check red. Today `side_runs` and `profile_trials` do this. `side_runs` and
`rule_preview` also wait this way while the last finished session's prices are not in the store, or while the store is
held for a person's check (audit 8 D8-5): they read only the fetch-complete marker and the hold file, so a wait spends no
hold-out read, and the session is played or published once, when its prices are there.

**Logs are rotated.** At the start of each tick, every `data/runner/*.log` over 10 MB is copied to `<name>.1` and
emptied in place; `.1` to `.4` move up one, and the old `.5` is dropped, so 5 are kept. The per-job logs in
`data/runner/logs/` are overwritten by each run of the job.

To remove the runner, run `~/Projects/kaibot-runner/scripts/install_runner.sh --uninstall`; `data/runner` is
kept. The log is `~/Projects/kaibot-runner/data/runner/runner.log`. To run one tick by hand:
`cd ~/Projects/kaibot-runner && .venv/bin/python scripts/research_runner.py`. `./scripts/install_runner.sh --prepare`
sets up the checkout without launchd (it works on Linux too).
