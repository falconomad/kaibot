# Owner steps, December 2026 (M21-M28): one checklist

> **After the move** ([one_kaibo_folder.md](one_kaibo_folder.md), not before): `~/Projects/kaibot` below is
> `~/Library/Kaibo/engine`, and `falconomad/kaibot` is `falconomad/kaibo`. Secrets and backups stay where they are.

Every step on this page needs you: your Mac, your accounts or your repository settings. No pull request can do
them. Each one is ready to copy. Steps marked **(Mac)** are typed in Terminal on the Mac mini, in
`~/Projects/kaibot` unless the step says otherwise. Do the Mac steps outside 09:30-16:00 New York
(15:30-22:00 Berlin). When a step is done, tell Product which number, so the ticket can be checked and closed.

Nothing here prints a secret. Where a secret is needed, you paste it into the prompt or the file named, never into a
chat or an issue.

## A. The Mac stays up (#853, #827)

1. **(Mac) Never sleep, and start again after a power cut, under every power profile:**
   ```bash
   sudo pmset -a sleep 0 disksleep 0 autorestart 1
   ```
2. **macOS updates: download only.** System Settings > General > Software Update > Automatic updates: turn
   **"Install macOS updates" off**, and leave "Download new updates when available" on. Or **(Mac)**:
   ```bash
   sudo defaults write /Library/Preferences/com.apple.SoftwareUpdate AutomaticallyInstallMacOSUpdates -bool false
   ```
3. **Choose one: FileVault or automatic login** (you cannot have both). Tell Product which, so it is recorded in
   `always_on.md`.
   - FileVault on: the disk is encrypted, but after any restart the engine waits until you unlock the Mac.
   - FileVault off and automatic login on: the Mac comes back by itself. Set it in System Settings > Users & Groups >
     Automatically log in as: your user.
4. **(Mac) Check:**
   ```bash
   ./scripts/run_engine.sh --check
   ```
   There must be no FAILED line under `mac_sleep`. `mac_restart` shows your choice from step 3.
5. **One restart test**, on a weekend or evening: Apple menu > Restart, and do not touch the Mac. Within 5 minutes
   the dashboard's engine pill is live. With FileVault on, it is live only after you unlock.
6. **Planned stops from now on:** use `./scripts/service.sh stop` (or `hold`), never only the power button. Then the
   alarms know the stop was planned and do not ring.

## B. Alarms that reach your phone (#829, #852)

7. **The dead-man's check.** On healthchecks.io, add a check named `kaibot dead-man`: Schedule **Simple**, period
   **1 minute**, grace **10 minutes**. Under Integrations, add your phone (the Healthchecks app, Pushover, ntfy or
   Telegram). Copy its ping URL.
8. **Put that URL in Vault.** Supabase > SQL editor:
   ```sql
   select vault.create_secret('https://hc-ping.com/<the dead-man check uuid>', 'kaibot_deadman_healthchecks_url');
   ```
   The check turns green within two minutes.
9. **The outside watcher's check.** On healthchecks.io, add a check named `kaibot heartbeat (external)`: period
   **1 day**, grace **1 day** (GitHub runs it about twice a day, not every 5 minutes: measured 5 Dec, #852), with your
   phone integration. Then, in any Terminal where `gh` is signed in
   as you (the first line asks for a value: paste the ping URL):
   ```bash
   gh secret set HEALTHCHECKS_HEARTBEAT_URL -R falconomad/kaibot
   openssl rand -hex 32 | tr -d '\n' | gh secret set HEARTBEAT_MONITOR_KEY -R falconomad/kaibot
   ```
   Product then starts a run by hand (Actions > heartbeat-watch > Run workflow). It says "the monitor key is not
   registered (sha256 …)", and Product registers that sha256, which is not a secret.
10. **The engine's own check:** make sure the check behind `HEALTHCHECKS_PING_URL` in
    `~/Projects/kaibot-secrets/.env` also has your phone integration (healthchecks.io > that check > Integrations).

## C. Repository settings on GitHub (#834, #839, #840, #915)

11. **Release tags only from the workflow.** Run in a Terminal signed in to `gh` as you:
    ```bash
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
12. **Delete merged branches automatically.** Settings > General > Pull Requests: tick **Automatically delete head
    branches**.
13. **Stop an old experiment workflow.** Actions > `ci-experiment-221` > "…" > **Disable workflow**.
14. **Dependabot.** Settings > Advanced Security: **Dependabot alerts: Enable**, and **Dependabot security updates:
    Enable**. Then Actions > supply-chain > Run workflow (branch `main`). The `dependabot-alerts` job must be green.
15. **Only collaborators may open issues and comments** (renew every six months):
    ```bash
    gh api --method PUT repos/falconomad/kaibot/interaction-limits -f limit=collaborators_only -f expiry=six_months
    ```
16. **A GitHub account for the agents** (optional now, needed before code-owner review can bind): create a second
    account (for example `kaibot-agents`, with two-factor sign-in). Add it under Settings > Collaborators with role
    **Write**, and connect the agent sessions to it (claude.ai > Settings > Connectors > GitHub). Then, in the `main`
    ruleset, turn on **Require review from Code Owners** (`docs/ops/github_identity.md`, steps 3 and 4).

## D. Supabase (#892, #965, #888, #889)

17. **The account of 24 Nov.** Supabase > Authentication > Users: delete the unconfirmed account created on 24 Nov
    2026. Keep it only if you are about to make it the helper (step 22).
18. **Two-factor sign-in.** Supabase > Authentication > Multi-Factor: enable **TOTP**, then enrol your own account on
    the dashboard: **Run & settings** (phone: More > Run & settings) > **Two-factor sign-in** > **Add an authenticator
    app**, scan the QR code, type the 6-digit code > **Turn on**. The next sign-in asks for the code after the email
    link. Full steps, a lost phone, and the later database follow-up: `docs/ops/mfa.md`.
19. **Close pg_net to the public roles** (only Supabase can do it; the second half of #1271's O-10). Dashboard >
    Help > Contact support, category "Database", with this text:
    > Project `dosdkdlxejqynbgkjhup`: please run as `supabase_admin`:
    > `revoke usage on schema net from anon, authenticated; revoke execute on all functions in schema net from anon, authenticated;`
    > Reason: defence in depth, no API role needs pg_net. Please keep `postgres`'s and `service_role`'s rights.

    When they answer, tell Product, who runs the read-only check (`docs/ops/pg_net_close.md`, step 3).
20. **(Mac) The database's own connection**, once. It serves the weekly migration check (#888) and the nightly
    database dump (#889). First run `brew install libpq postgresql@17`, then make the first file:
    ```bash
    cat > ~/.pg_service.conf <<'EOF'
    [kaibot-prod]
    host=db.dosdkdlxejqynbgkjhup.supabase.co
    port=5432
    dbname=postgres
    user=postgres
    sslmode=require
    EOF
    ```
    Then the password file, with your database password (Supabase > Project settings > Database) typed in the editor,
    never on the command line:
    ```bash
    touch ~/.pgpass && chmod 600 ~/.pgpass && open -e ~/.pgpass
    ```
    The file holds one line: `db.dosdkdlxejqynbgkjhup.supabase.co:5432:postgres:postgres:<the database password>`. Save
    it, then (the second command ends with "0 differences"):
    ```bash
    echo 'KAIBOT_MIGRATIONS_PGSERVICE=kaibot-prod' >> ~/Projects/kaibot-secrets/.env
    python3 scripts/migration_record_check.py --service kaibot-prod
    ```
    The direct host answers over IPv6 only. On an IPv4-only network, use the session pooler from Supabase > Connect
    (user `postgres.dosdkdlxejqynbgkjhup`) in both files.

## E. Backups (#889, #890)

21. **(Mac) The encrypted off-box copy and one recorded drill.** Follow the printed steps of:
    ```bash
    ./scripts/backup_local.sh --setup
    ```
    That is: an age key in the Passwords app (`./scripts/backup_new_key.sh`), and the folder line in `.env`. Then run one
    backup by hand, and the drill with its record:
    ```bash
    ./scripts/backup_local.sh
    ./scripts/restore_drill.sh --offbox --ask-key --record ~/restore-drill-dec.md
    ```
    Send `~/restore-drill-dec.md` to Product. The drill now also loads the database dump into a scratch Postgres
    (step 20 installed `postgresql@17`) and prints its row counts.

## F. Narrow keys (#836, #838)

22. **The helper sign-in and the data account.** Follow `docs/ops/helper_role.md`, "One-time setup" (a helper user in
    Supabase and `helper.env`), and `docs/ops/secrets.md`, "The data key" (a second, empty paper account and
    `data.env`). Check:
    ```bash
    PYTHONPATH=src python3 scripts/data_key_check.py
    ```
    Every line says OK. From then on the Alpha Vantage calendar is written through the helper, not the service key (#838).

## G. One research run by hand (#870)

23. ~~**(Mac) The engine's own trend_momentum run on the full 726-key view.**~~ **No longer yours** (#870, 9 Dec
    2026): the runner now allows the engine's research command (`kaibot.engine.research`, SimBroker only, no key), and
    the run is queued as `engine-trend-momentum-pit-726-c5-2026-12-09` (`ops/runner/queue.yaml`), with the re-score
    after it. Its result comes back as a comment on #870.

## H. Decisions (no command, one sitting)

24. **Your decisions from the third audit**, in one sitting on #897 and #731:
    - what the momentum experiment is for, and its end date;
    - the index core on paper or not, and at which cap;
    - the book test's goal metric and the cash convention;
    - what "proven" means;
    - the 15:50 fill;
    - whether the repository stays public;
    - weekends off or on;
    - January's scope.

    Each option is written out on #875 and #897.

## I. Fourth audit, area O (#1252, #1258, #1271)

25. **Release tags only from the workflow (#1252, O-1)** is step 11 above. The Mac checks GitHub's record of each
    tag since #1252, but only the ruleset stops a tag from being moved or deleted. Check that it is on:
    `gh api 'repos/falconomad/kaibot/rulesets?targets=tag' --jq '.[].name'` prints `release tags`. If the
    workflow's next tag is refused, tell Product: the bypass's app id differs on this account
    (`docs/ops/auto_release.md`, "Proposal: a tag ruleset").
26. **Leaked-password check (#1271, O-10).** Supabase > Authentication > Attack Protection (older dashboards:
    Providers > Email > Password security): turn on **Prevent use of leaked passwords**. Supabase offers it on paid
    plans only; if the switch is greyed out on this free project, tell Product, who closes O-10's first half with
    that reason (sign-in here is by invite and email link). The `net` half is step 19.
27. **Auth's audit log (#1258, O-9).** Supabase > Authentication > Configuration (or Settings) > **Audit logs**: make
    sure audit events are written to the project's database (`auth.audit_log_entries`), not only to the log explorer.
    The record of 12 Dec had no row for an account made and deleted that morning. Since migration 0077
    (`kaibot.change_log`) the database also records every account created or deleted, by id, whatever this switch
    says (`docs/ops/change_log.md`).
28. **The old revisions of #1144 (#1271, O-13).** On issue #1144, click **edited** beside the issue's text, open
    each revision from before 12 Dec 2026, 10:00 UTC and choose **Delete revision from history**. GitHub keeps them
    until you do, and the helper's address is in them. Only the issue's author or a repository admin can do this,
    and no API can. The other half of O-13, an account made and deleted with no audit record, is step 27.

    In short, #1271 needs from you: step 26 and step 19 (O-10), step 28 and step 27 (O-13). Nothing else in #1271
    is yours; the security policy of the dashboard (O-11) is enforced since 15 Dec 2026.

## Later, not yet (they wait for other work first)

- **The trading keys out of Vercel, then one rotation** (#835, steps 3-6 of `docs/ops/secrets.md`, "Vercel's
  keys"). This waits for Frontend's change of the dashboard's API routes and for step 22.
- **The runner as its own macOS user** (#837). This waits for three decisions by Product (#972).
