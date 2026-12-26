# Auto-release: proven releases reach the Mac by themselves

> **After the move** ([one_kaibo_folder.md](one_kaibo_folder.md), not before): `~/Projects/kaibot` below is
> `~/Library/Kaibo/engine`, and `falconomad/kaibot` is `falconomad/kaibo`. Secrets and backups stay where they are.

Until now a fix reached the engine only when the owner ran `./scripts/release.sh <tag>` and
`./scripts/service.sh restart` by hand. Now two pieces do it, and the owner installs the second one once:

1. **CI makes a release only from a proven commit** (`.github/workflows/release.yml`).
2. **The Mac pins and starts it in a quiet window, and rolls it back if it does not start healthy**
   (`com.kaibot.auto-release`, `scripts/auto_release.py`, installed by `scripts/install_auto_release.sh`).

Audit 3: O-2 (the engine trades a release, not `main`), T-2 (the soak gates nothing), T-3 (releases never cut),
#841 (a release requires a green simulation).

## 1. The release workflow

Runs twice a day (13:47 and 20:17 UTC, after the nightly soak, which GitHub starts hours after its 02:41 cron) and
on demand (Actions > release > Run workflow on `main`). A `rel-YYYYMMDD-N` annotated tag is made **only** when:

| Gate | Read from |
|---|---|
| The newest completed nightly soak on `main` (dst.yml, a schedule or dispatch run) is green, at most 48 hours old | the Actions API: the run and its `nightly-soak` job |
| Its `soak.json` (the four `soak-shards` added up by `nightly-soak`, T-2 of audit 4) names the same commit, at least 1,000 seeds (#1154), **0 failed**, every drill passed | the run's `dst-soak` artifact (`tests/dst/soak.py --json`) |
| The commit is on `main` | the compare API |
| The newest completed scheduled or dispatched `fuzz` run on `main` (T-4, audit 4) is green and at most 48 hours old, or every open "Nightly fuzzing found an input" issue is a key of `KNOWN` in `tests/fuzz/targets.py` at the commit (CI holds each to a strict xfail naming its issue; #1154) | the Actions, issues and contents APIs |
| Every required check passed on it: main's ruleset's list (today `python`, `python-tests (1/2)`, `python-tests (2/2)`, `web`), the same fixed list, and DST's `seeds`; and the `ci` and `supply-chain` runs of its push to main | the check-runs and workflow-runs APIs |
| No release yet today (UTC), and the commit is newer than (a descendant of) the newest release | the tags |

Anything else: no tag, and the run's summary says which gate refused (`No release: ...`). The tag's message is the
record the Mac checks:

```
kaibot release rel-20261202-1

commit: <full commit>
soak-run: <run id> (<url>)
soak-seeds: 1302 (0 failed)
checks: every required check of main and DST seeds passed; ci and supply-chain passed
made-by: release workflow run <id> (<url>)
```

`./scripts/release.sh --verify <tag>` accepts these tags (annotated, on main). The workflow's `candidate` job only
reads; the `tag` job holds the only write token and runs no repository code (`tests/unit/test_ci_supply_chain.py`).

For the soak to be read at all, DST's concurrency changed: only a pull request's runs cancel each other; every push
to `main` runs to the end in its own group, and the nightly soak has a group no push can cancel (T-2: two of six
soaks and 48% of main's DST runs had been cancelled by merges).

### Proposal: a tag ruleset for `rel-*` (the owner sets it up)

So that only the workflow can create a release tag, and nobody can move or delete one. Settings > Rules > Rulesets >
New tag ruleset, or one command:

```
gh api repos/falconomad/kaibot/rulesets --method POST --input - <<'EOF'
{
  "name": "release tags",
  "target": "tag",
  "enforcement": "active",
  "conditions": {"ref_name": {"include": ["refs/tags/rel-*"], "exclude": []}},
  "rules": [{"type": "creation"}, {"type": "update"}, {"type": "deletion"}, {"type": "non_fast_forward"}],
  "bypass_actors": [{"actor_id": 15368, "actor_type": "Integration", "bypass_mode": "always"}]
}
EOF
```

`15368` is the GitHub Actions app: its token (the workflow's) may create `rel-*` tags; a person, an agent session or
any other token is refused (`git push origin rel-x` answers "refusing to allow ... tag creation"). Check after
setting it up: run the release workflow once (it must still tag, or say `No release:` for a gate), and try
`git tag -a rel-20990101-1 -m x && git push origin rel-20990101-1` from a scratch clone: it must be refused. If the
workflow's tag is refused too, the app id differs on this account: `gh api repos/falconomad/kaibot/rulesets/<id>`
and set the bypass to "Repository admin" for now. The hand-made `rel-20261130-1` stays valid.

**Still not set up on 17 Dec 2026** (audit 4 O-1, #1252; audit 6 O6-5, #1553: `GET /repos/falconomad/kaibot/rulesets` lists only the
branch ruleset; an agent's token may not create one). Until it is, and after it as a second check, the Mac does not
take a tag's message on trust: before it pins a tag, `auto_release.py` asks GitHub's REST API (public, no token)
whether the `made-by` run is a green `release.yml` run on main whose `tag` job succeeded on the tag's date, whether
the `soak-run` is a green nightly soak of exactly the tag's commit that started before it, that the soak ran at
least 1,000 seeds, and that GitHub Actions' bot is the tagger (`provenance()`). GitHub unreachable: the tag waits for
the next run. A pin by hand (`./scripts/release.sh <tag>`) needs the same answer and is refused without it. Two
exceptions, each said on the screen: a tag this Mac pinned before on the same commit (the history is looked at first
and GitHub is then not asked, so going back never waits for it; a tag that only `--force` ever pinned passes this way
only while GitHub cannot be read, and needs `--force` again when GitHub says no), and `--force`, for an emergency (the history then says `not confirmed by GitHub`). `--verify-origin
<tag>` only asks. Since audit 6
O6-5 (#1553) `./scripts/release.sh --latest`, an unpinned engine start (`release.sh --apply` pins the newest
release) and `./scripts/build_image.sh` (`--latest` or a tag) ask the same, and refuse when GitHub cannot be read
(fail closed: they never fall back to an older tag then); `--show` and `--status` still read only the disk. The audit's
hand-made tag (`soak-run: 1`, `soak-seeds: 1 (0 failed)`) passes `--verify` and fails `--verify-origin`
(`tests/unit/test_release_provenance.py`). Audit 6 O6-6 (#1554): the message's own text (tagger, seeds,
`required-migration`) could name the day's real release run from a second tag. Now the workflow's `tag` job writes a
notice annotation `release-tag: <tag> <tag object> <commit>` on its own check run, and `provenance()` requires it to
name exactly the tag object on disk (runs whose release.yml does not write it yet: the tag must be the only
`rel-<day>-*` tag on GitHub). Audit 6 O6-13: before it acts the job also compares its clock with the `Date` of a
GitHub answer and waits when they differ by more than 2 minutes (or GitHub gives none).
Later (audit 4's third step): a signed attestation from the workflow.

## 2. The Mac's job, `com.kaibot.auto-release`

Every 30 minutes launchd runs the **installed copy** of `scripts/auto_release.py` (in
`~/Library/Application Support/kaibot/auto-release/`, with `healthcheck.py` and the NYSE calendar): never the code
of the checkout it moves. It **acts only when all of these hold**, and otherwise does nothing:

- **Switched on**: no `data/AUTO_RELEASE_OFF` in `~/Projects/kaibot`, and `KAIBOT_AUTO_RELEASE` is not `0`/`off`
  (the job's environment, else that one line of the `.env`; any other value is off: a kill switch fails safe).
- **The window**, New York time: a weekday 16:30-21:00 or a weekend; never 09:00-16:15 on a trading day and never
  within 15 minutes of the engine's send window (the repo's NYSE calendar: holidays, early closes; daylight saving
  through the time zone, so the weeks Berlin and New York change clocks on different dates are right). A weekday
  holiday has a weekday's window. The whole promotion and a possible roll-back (about 30 minutes) must fit before
  the window closes.
- **Nothing else going on**: no other auto-release run (its lock, `data/auto_release/lock`), no daily bar fetch
  (`data/fetch_daily.lock`), no hold (`data/HOLD`), and the engine service running steadily on the pinned release
  (`launchctl`: running; `data/live/running_commit` is the checkout's HEAD; the start is at least 5 minutes old).
- **The engine's checkout**: `com.kaibot.engine`'s WorkingDirectory, and apart from the research runner's checkout
  (`~/Projects/kaibot-runner`): neither inside the other, `data/` not a link. The runner never links the job's
  state or switch (`install_runner.sh`, `PRIVATE`).
- **A release is pinned** (`data/RELEASE` names a `rel-` tag): the job moves from one release to the next only.

Then it fetches the tags (`git fetch --tags`: refs only, the working tree is not touched) and picks the **newest**
tag that is: named `rel-YYYYMMDD-N` and newer than the pin, a descendant of its commit; annotated, with the
workflow's record (above) for its own commit; accepted by `./scripts/release.sh --verify` (on main); not refused
(below). Lightweight, hand-made, older and off-main tags are skipped (the dry run says why for each).

**The promotion**: `./scripts/release.sh <tag>`, `./scripts/service.sh restart`, then up to 10 minutes
(`KAIBOT_AUTO_RELEASE_HEALTH_MIN`) for a healthy pinned start, read from local files only: `engine.log` since the
restart says `Release: <tag>@<sha>`, `engine up (code <tag>@<sha>)` (the `code_sha` of every heartbeat) and
the lease taken: `engine lease confirmed and journal verified` (said at every start from the release after
rel-20261205-1 on) or `engine lease taken (host ...` (older releases); the lease is renewed by every heartbeat, `data/live/running_commit` is
the tag's commit, and a minute later the service is still running with no `engine exited with code N`, refused
start or `REFUSED:` line (run_engine.sh's exit codes as `service_run.sh` logs them).

**5 Dec 2026 (QA-Ops)**: until then the job asked for `engine lease confirmed and journal verified`, which only a
*degraded* start's confirmation said; a normal start says `engine lease taken (host ...)` and verifies the journal
silently. So no normal start could ever look healthy: rel-20261205-1 was promoted at 18:04 UTC and rolled back at
18:14 UTC, and it is in `data/auto_release/refused` (it stays there; the next, newer tag is not affected). Since then
the engine says the line at every normal start too (the copy installed on 4 Dec reads it and passes), and the job
accepts both lines. Tests: `tests/unit/test_auto_release_start_lines.py` runs the 4 Dec copy against today's start.

**The job updates itself**: after a healthy promotion, and at any later run that finds the engine steady on its pin,
it replaces its installed copy (`auto_release.py`, `healthcheck.py`, the calendar; from the pinned tag's commit) and
writes `SOURCE` (`<tag> <commit> <time> self-update`); `data/release_history.log` says `the job updated itself from
... to ...`. A copy too old to do this is replaced by the daily job (`service_run.sh daily`, `auto_release.py
--refresh-install`: only when the job is installed and the engine runs steadily on its verified pin). Re-running
`install_auto_release.sh` is needed only if its launchd plist changes.

**The installed copy checks the new one first** (audit 6 O6-1, #1549; no person reviews a change to this job while
merges stay autonomous, owner decision #1274). Before it replaces itself, the installed copy imports the new copy in a
separate interpreter and asks: does it still refuse 09:00-16:15 New York and the send window on the next three weeks'
sessions, still refuse a tag with no release-workflow record, a tagger that is not GitHub Actions or fewer than 1,000
soak seeds (with every GitHub answer green), still call `provenance` in `candidates`, and keep `MIN_SOAK_SEEDS` at
1,000? A copy that fails is not installed: `auto_release.log` says `self-update refused: ...` and the job's check gets
one `/fail` per refused copy (`data/auto_release/vet`). The engine's promotions are not affected; the old copy keeps
running. To accept such a copy on purpose, re-run `install_auto_release.sh`. This catches a gate removed by mistake;
it is not a review (a change written to pass it would pass). Tests: `tests/unit/test_self_update_vet_o6_1.py`.

**When it does not start healthy**: the job re-pins the previous release, restarts, waits for it the same way, adds
the tag to `data/auto_release/refused` with its cause and sends a **fail ping**
through its own Healthchecks.io check, `HEALTHCHECKS_RELEASE_URL` ([always_on.md](always_on.md)), else the engine's
(`kaibot auto_release: rel-... did not start healthy (...); rolled back to rel-...: healthy`).

**When the check is green** (R3-OPS-2). Healthchecks.io tells the phone only when a check changes, so the job's own check
also gets a success: after a healthy promotion, and about once a day from a run that finds nothing wrong (the engine
steady on its release, on hold, or auto-release switched off). After a fail ping it stays red for at least 20 hours, also
when an older release is installed meanwhile; the success that ends it says `not installed: rel-... (refused ...)` while
that release is refused. No success while a release could not be pinned three runs in a row. The time of the last one is
in `data/auto_release/pinged`. Without a check of its own the job sends a `log` ping to the engine's check instead: a
success there could hide a stopped engine. Tests: `tests/unit/test_auto_release_well_r3_ops_2.py`.

**Outside causes are tried again (audit v1 safety, finding 3; QA-Ops 12 Dec 2026).** Each line of `refused` is
`<tag> <UTC time> cause=<code|outside> <why>`. `cause=outside` when nothing says the new code is at fault: the
engine exited with code 3 (the lease could not be checked: Supabase unreachable, or another engine held it), a
degraded start (`Starting REDUCING ONLY`) whose lease was never confirmed in the wait, a restart that timed out
(`Still running after 90 s`), or a pip or Docker failure before the engine ran. Such a tag is skipped for the rest of
the window it failed in and tried again at the next window, at most **3 tries** in all; the third outside failure
refuses it for good. `cause=code` (a traceback, any other exit code, a crash loop, a refused journal, a start that
said nothing) and every line written before this change (no `cause=`) are refused for good, as before: delete the
tag's lines to allow it. The roll-back is unchanged. An older installed copy reads only the first word of each line,
so it keeps refusing every listed tag until the job updates itself.

**A pin that could not be made for a reason outside the release** (audit loop R1-OPERATIONS-3): the Mac slept into
09:30-16:00 New York, the pin file could not be written, or `release.sh` took too long. Nothing was changed, the tag
gets no `refused` line and the next run tries again; one fail ping after three such runs in a row. A file changed by
hand in the engine's folder (`Local changes in ...`) counts as `cause=outside`. Tests:
`tests/unit/test_auto_release_pin_r1_ops.py`.

**An install that was cut off** (audit loop R1-OPERATIONS-2): the Mac restarted, lost power or the job was killed
between the pin and the verdict. The job writes `data/auto_release/promoting` (`<new> <previous> <UTC time> <install
number>`) before the pin and removes it after the verdict. The next run in the window that finds it finishes that
install before it looks at anything newer:

- the engine runs the new release steadily and its lease is confirmed: healthy, no restart (also when its verdict was
  "failed" and it came up later);
- the verdict was "failed" already (a `refused` line with the same time): only the roll-back is left; it is done and told;
- anything else: the release is installed again and judged as usual. Cut off a second time: rolled back,
  `cause=outside`, so it is tried again at the next window.

It waits outside the window, on hold, switched off, while bars are fetched, or while the lease is not confirmed. A
person who pinned another release since is left alone. A roll-back that 09:30-16:00 forbids (the Mac slept) is told and
done in the next window. A damaged file is ignored, and a fault while finishing sends one fail ping and forgets the
install, so no later release waits for it. To forget one by hand: `rm data/auto_release/promoting`. The run that
installs the release with this change is still the older job, which writes no such file. Tests:
`tests/unit/test_auto_release_cut_off_r1_ops.py`.

**GitHub gone between the check and the pin.** `release.sh <tag>` asks GitHub again and ends with exit code 3 when it
could not read the answer (1: refused). The job takes that, and a pin that needs more than 3 minutes, as no verdict:
no line in `refused`, no alarm, one line in the history, and the next run tries again.

**Pre-check: the running engine's lease.** No promotion starts unless the running engine's own lease is confirmed
now: the last lease line of `engine.log` (or, when the daily job has emptied it, of its rotated copies
`engine.log.N.gz`, newest first) must be `engine lease confirmed and journal verified`, `engine lease taken (host`
or `engine lease renewed again`, not `engine lease renewal failed`, a reducing-only start or a lost lease. While it is
not, the job waits and says why once in `auto_release.log`. If no lease line is found at all (more than
`KAIBOT_LOG_KEEP` days since the engine's last start and no lease change since), it waits too: a restart of the
engine by hand outside market hours writes one.

**#1175: the lease state file comes first.** The engine (releases after #1175) writes its lease's state to
`data/live/lease_state.json` at every change and at least once a minute while it renews:
`{"state": "confirmed"|"failing"|"reducing_only"|"lost"|"released", "epoch", "ts", "host", "pid"}`, written atomically.
The job reads it before `engine.log`: fresh (`ts` within `KAIBOT_LEASE_STATE_MAX_AGE_MIN` minutes, default 10) and
`confirmed` is enough, so an engine that ran longer than `KAIBOT_LOG_KEEP` days without a lease change no longer
blocks every promotion; fresh and any other state waits. A missing, unreadable or stale file (a release before
#1175, a crash, the Mac asleep) falls back to the log lines above.

Every action is one line in `data/release_history.log` (`... auto-release: pinned rel-...`, `restart ...`,
`... is healthy`, `... FAILED ...`, `rollback ...`) and in `~/Library/Logs/kaibot/auto_release.log`, which also says
once why the job is waiting (again only when the reason changes).

### Install once (owner, outside 09:30-16:00 New York)

The engine's folder must run a release that has the job (the first CI-made release after this change):

```
cd ~/Projects/kaibot
./scripts/release.sh --latest && ./scripts/service.sh restart   # once by hand, as before
./scripts/install_auto_release.sh
./scripts/install_auto_release.sh --dry-run
```

The dry run prints the plan and changes nothing (no fetch, no pin, no restart, no file). A good answer:

```
auto-release plan (dry run: nothing is fetched, pinned, restarted or written)
  checkout: /Users/.../Projects/kaibot (the engine's; the research runner's is apart)
  switch:   on (no data/AUTO_RELEASE_OFF; KAIBOT_AUTO_RELEASE unset)
  now:      Sat 2026-12-05 11:02 EST: inside the window (a weekend)
  engine:   running; started on rel-20261204-1@abc1234 42 min ago
  pinned:   rel-20261204-1
  newer:    none: rel-20261204-1 is the newest release
  decision: nothing to do: no newer verified release
```

`WAIT` with `next window: ...` (outside the window) or `WOULD PIN rel-...` are good answers too. Look again when it
says `CANNOT RUN`, `engine: NOT running`, or `pinned: nothing`.

| I want to… | Command |
|---|---|
| see what it would do now | `./scripts/install_auto_release.sh --dry-run` |
| see what it did | `./scripts/install_auto_release.sh --status`, `./scripts/release.sh --show` |
| turn it off (at once, survives reboots) | `touch ~/Projects/kaibot/data/AUTO_RELEASE_OFF` (on again: `rm` it), or `KAIBOT_AUTO_RELEASE=0` in the `.env` |
| remove it | `./scripts/install_auto_release.sh --uninstall` |
| update the job itself | the same install command, once a newer release runs |
| go back to an older release | `touch data/AUTO_RELEASE_OFF`, then `./scripts/release.sh <tag>` and `./scripts/service.sh restart` as before |

## 3. Why main is not released yet (#1255, audit 4 O-6)

Three places say how far main is ahead of what runs. The Safety page (Technical details > Engine version) shows the
running release, the newest release and the commit count. On the Mac, `./scripts/release.sh --show` gives the same
count and the auto-release job's last reason. Since #1255 GitHub also keeps the release workflow's own reason as
the commit status `release/why`, on main's head and on the newest release's commit
(`.github/workflows/release-why.yml`, 15:29 and 21:53 UTC, after the release crons). The status is public:
`GET /repos/falconomad/kaibot/commits/<sha>/statuses`, the entry with `context` `release/why`. From a checkout,
`python3 scripts/release_why.py --line` prints the same line.

When the schedules run late (O-5) and a release is due, Product starts the chain by hand on main, outside
09:30-16:00 New York, each step after the previous one is green:

```bash
gh workflow run dst.yml --ref main       # the nightly soak (about 25 minutes per shard)
gh workflow run fuzz.yml --ref main      # a dispatched fuzz run counts as the night's (T-4)
gh workflow run release.yml --ref main   # makes rel-YYYYMMDD-N, or says "No release: <why>"
gh workflow run release-why.yml --ref main
```

The Mac installs the new tag in its next 16:30-21:00 New York window. Product confirms the heartbeat's `code_sha`
the next morning (#1144). The installed release is also the newest `code` row of `kaibot.change_log` (0077,
[change_log.md](change_log.md)).
