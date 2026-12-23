# One folder and one repository called kaibo

Asked for by the owner on 23 Dec 2026. Planned for **Saturday 26 Dec 2026**, market closed. Not done yet.
Nothing here changes what kaibo trades.

| | Before | After the move |
|---|---|---|
| The folder the owner sees, phone app included | `~/Projects/kaibo-phone` | `~/Projects/kaibo` |
| The engine's pinned copy (never edited by hand) | `~/Projects/kaibot` | `~/Library/Kaibo/engine` |
| The research runner | `~kaibot-runner/Projects/kaibot-runner`, the home of its own user since 12 Dec (#837) | the same place |
| The runner's old copy in the owner's home, if it is still there | `~/Projects/kaibot-runner` | `~/Library/Kaibo/runner` |
| Secrets, backups, logs | `~/Projects/kaibot-secrets`, `~/Projects/kaibot-backups`, `~/Library/Logs/kaibot` | the same places: nothing needs them to move |
| GitHub | `falconomad/kaibot` | `falconomad/kaibo` |

The runner is not moved into `~/Library/Kaibo/runner`: that would put it back under the owner's user, which #837 ended
so that a research job cannot read the keys. One thing opens for it: macOS closes `~/Library` to other users, and the
runner reads the engine's price data. The script lets that user pass through `~/Library` (`search` only: it cannot list
the folder, and each folder inside keeps its own lock), then runs `runner_isolation_check.py`; a FAIL line undoes the
move. `--undo` takes the right back.

## Before the day (the teams)

1. This change is merged, and a release with it is **installed on the Mac** (`./scripts/service.sh status`). The script
   refuses an older release.
2. The phone app is in main (#2110). Until then the script renames the folder and leaves it on its branch
   `team/mobile/ios-all`. **Mobile, in the same pull request:** `phone.sh` refuses the engine by its old place only.
   In `own_folder` the first `case` needs the new place too, or the script refuses to move an engine whose release has
   `phone.sh`:

   ```bash
   case "$HERE/" in */kaibot-runner/*|"$HOME/Library/Kaibo/"*) stop "this is the engine's folder. Use ~/Projects/kaibo (README.md)." ;; esac
   ```

   Also: `phone.sh update` prefers `team/mobile/ios-all` for as long as that branch is on GitHub. Delete the branch once
   it is merged, and change `~/Projects/kaibo-phone` in the messages and the README.
3. The owner runs the look-only command below once, any evening. It changes nothing and lists every reason to wait
   (an uncommitted file, a stash, a linked worktree), so that Saturday brings no surprise.

## The day: the folders first, then the name

Who: the owner, at the Mac. 15 to 40 minutes, most of it waiting. kaibo is stopped for about 10 of them.

1. Quit Xcode and Android Studio. Keep the Mac plugged in.
2. Look only:

   ```bash
   ~/Projects/kaibot/scripts/move_to_kaibo.sh
   ```

3. When it says "Nothing speaks against it now":

   ```bash
   ~/Projects/kaibot/scripts/move_to_kaibo.sh --go
   ```

   The Mac asks for its password once (the runner is a user of its own). It ends with **Done**, or with "Everything is
   back as it was". Seven steps: stop the jobs, rename the folders, the runner's links, a new `.venv`, start the engine
   and wait for a new heartbeat that holds for a minute, start the other jobs, put `~/Projects/kaibo` on main.
4. Cut off? **Keep the window open until it says Done.** What happens otherwise:

   - **The window was closed.** The script goes back by itself, without a window, and the engine starts again from
     `~/Projects/kaibot`. The password you typed may end with the window. Then the research runner's job stays off and
     its links may still point at the new folder. Was the engine just stopping? Then the script waits until it is out
     and starts it again; it never says that all is back before it has seen a new heartbeat. Wait 15 minutes, then read how it ended:

     ```bash
     tail ~/Library/Kaibo/.move/move.log
     ```

     "Everything is back as it was": nothing to do. "LOOK NOW", or it stops in the middle: run this, market closed. It
     asks for the password, and it leaves an engine that is back in its first place running:

     ```bash
     bash ~/Library/Kaibo/.move/bin/move_to_kaibo.sh --undo
     ```

   - **The power went.** Nothing of kaibo may start until this runs, by design. It goes on where it was, also when the
     script's own note of how far it was is lost (`--undo` instead of `--go` goes back):

     ```bash
     bash ~/Library/Kaibo/.move/bin/move_to_kaibo.sh --go
     ```

5. **Only after Done**, rename the repository: github.com/falconomad/kaibot > Settings > General > Repository name >
   `kaibo` > Rename. Never make a new repository called `kaibot` afterwards: that would end GitHub's redirect.
6. Point the three clones at the new name (git follows the redirect, but not for ever):

   ```bash
   git -C ~/Projects/kaibo remote set-url origin https://github.com/falconomad/kaibo.git
   git -C ~/Library/Kaibo/engine remote set-url origin https://github.com/falconomad/kaibo.git
   sudo -u kaibot-runner -H sh -c 'cd && git -C Projects/kaibot-runner remote set-url origin https://github.com/falconomad/kaibo.git'
   ```

7. In the Claude project: set the repository to `falconomad/kaibo` and the Mac folder to `~/Projects/kaibo`. Cloud
   sessions that were started on the old name cannot reach GitHub any more: start new ones.
8. Vercel > the project > Settings > Git: it should say `falconomad/kaibo`. If not, disconnect and connect it again.

## Afterwards: what to check

| Check | Good |
|---|---|
| `~/Library/Kaibo/engine/scripts/service.sh status` | engine running, today's release, one engine |
| `~/Library/Kaibo/engine/scripts/install_auto_release.sh --dry-run` | `checkout:` is the new folder, no "could not read ... from GitHub" (this proves the new name) |
| `~/Library/Kaibo/engine/scripts/install_runner.sh --status` | the runner's user, `engine checkout:` is the new folder |
| Safety on the website | the heartbeat is fresh; "Main is N commits ahead" has a number |
| Next morning | a backup of that night in `~/Projects/kaibot-backups`, the day's bars are there |
| A pull request after the rename | the checks run; Vercel builds it |
| `~/Projects/kaibo/apps/mobile/scripts/phone.sh check` | ok; the first build afterwards takes the long time again |

Then the teams: the `after the move` notes in the runbooks become the text, `falconomad/kaibot` in docs and links is
replaced, `REPO_DIR` in `apps/web/src/brand/brand.ts` and the "open Terminal in the `kaibot` folder" line in
`apps/web/src/lib/statusrows.ts` get the new folder (Frontend).

## Back

- The folders, also days later, market closed: `bash ~/Library/Kaibo/.move/bin/move_to_kaibo.sh --undo`. The first
  `.venv` and job files are kept in `~/Library/Kaibo/.move`. After two good weeks that folder may be deleted by hand;
  then there is no `--undo`.
- The name: Settings > Repository name > `kaibot`. The code works under both. Folders and name do not depend on each
  other.
- `--undo` looks at every folder before it stops anything. When something is in the way (for example a new
  `~/Projects/kaibot`), it says what, and the engine goes on running where it is. Move that away and run it again.
- "LOOK NOW": the engine's jobs may be stopped. Read the lines above it, then run the command it names. Stops that are
  at the broker stay there either way.

## When the script refuses

Less than 90 minutes left of the window (weekdays 16:30-21:00 New York, weekends); no answer from GitHub or a wrong
clock; an engine that is stopped, on hold, just started or without a confirmed lease; a release install, data fetch,
research job, backup or phone build at work; work in a clone that is not on GitHub; a target that exists; different
volumes; under 5 GB free; a setting in `.env` that is a path into a folder that moves, or a path with an unreadable character; a second copy of the script; an engine in Docker mode; a job of someone else that uses the folders.

## What the code accepts

The repository's number is 1452606242 and does not change. `auto_release.py` takes a name only when GitHub answers for
it with that number and one of the two names; everything else it checks is as before. The runner and the daily job ask
the same question before they send anything. The engine's and the runner's places come from the launchd job files; the
fallbacks look in `~/Library/Kaibo` first and then in `~/Projects`.

A full path into `~/Projects/kaibot/` in `.env` (for example `KAIBOT_DAILY_DATA`) would leave the engine healthy but
without its data. The script reads `.env` for such lines only, says the setting's name and never a value, and refuses.
It looks again before "Done", and before `--undo`. Delete the line when it is `~/Projects/kaibot/data`: that is the
default, in every place.

## Not proven on Linux

The tests (`tests/unit/test_move_to_kaibo.py`) use stand-ins for launchd, sudo and the folder right. Only the Mac can
show: `launchctl bootout` and `bootstrap` themselves, macOS's own bash 3.2 (the syntax is checked by a list, not run),
the `~/Library` right for the runner's user and its isolation check, `plutil -lint`, `lsof`, a real `.venv` from PyPI,
and Xcode's first build in the renamed folder. Each of them is checked by the script before the engine starts or by the
heartbeat after it, except the Xcode build.
