# Secrets: which process reads which key (audit 2 7.2, #712)

> **After the move** ([one_kaibo_folder.md](one_kaibo_folder.md), not before): `~/Projects/kaibot` below is
> `~/Library/Kaibo/engine`, and `falconomad/kaibot` is `falconomad/kaibo`. Secrets and backups stay where they are.

Every secret lives in a file under `~/Projects/kaibot-secrets/` on the Mac (never in the repository, GitHub or a
chat), except the dead-man's copy in Supabase Vault. Each file is mode 600. This page lists every process and what
it reads. Keep it in step when a process or a key changes.

No codes, keys, passwords or the addresses they belong to in issues, PRs or chats (v1 platforms audit G6,
#1148). The repository is public: an invite code, a sign-in code, a key or a password goes to its holder outside
GitHub, and the e-mail address it belongs to is never written next to it. One that was posted is revoked and
replaced, and the post is edited.

## The files

| File | Holds | Read by |
|---|---|---|
| `.env` | the **trading pair** `ALPACA_API_KEY` / `ALPACA_SECRET` of the real paper account; `SUPABASE_SERVICE_KEY`; `FRED_API_KEY`, `FINNHUB_API_KEY`, `ANTHROPIC_API_KEY`, `SEC_USER_AGENT`, `HEALTHCHECKS_PING_URL`, the other data keys of `.env.example`; the `KAIBOT_*` settings | the engine, the watchdog, the alarm pinger, the nightly job and the hand-run scripts below |
| `helper.env` | the helper sign-in: `SUPABASE_PUBLISHABLE_KEY` (not secret), `SUPABASE_HELPER_EMAIL`, `SUPABASE_HELPER_PASSWORD`; optional `SUPABASE_URL`. Until `data.env` works it may still hold the trading pair (the setup before #712: only the price relay reads it, and only while there is no `data.env`); the owner deletes those lines once `data.env` works (setup step 7). A service key is refused | the price relay, the notice job, `shadow_results.py`, `run_ablation.py --supabase`, `helper_check.py` ([helper_role.md](helper_role.md)) |
| `data.env` (#712) | the **data pair** `ALPACA_DATA_KEY` / `ALPACA_DATA_SECRET` of a **second, empty Alpaca paper account**; `ALPHAVANTAGE_API_KEY` (#797, free tier, research only). A trading pair or a service key in it is refused | the price relay, the ticker-check worker, `data_key_check.py`; `fetch_av_earnings.py` (its one name only, [alphavantage.md](alphavantage.md)) |
| `runner_gh_token` (#711) | the research runner's fine-grained GitHub token | the research runner only ([research_runner.md](research_runner.md)) |
| Vercel's environment (#835) | for the dashboard's API routes (`apps/web/api/`): `SUPABASE_URL`, `SUPABASE_PUBLISHABLE_KEY` (not secret), `FINNHUB_API_KEY` and the **data pair** `ALPACA_DATA_KEY` / `ALPACA_DATA_SECRET` of the second paper account (the code reads only these since #835; the old trading pair `ALPACA_API_KEY` / `ALPACA_SECRET` stays in Vercel until the owner deletes it, unread: section "Vercel's keys" below) | `api/news.ts` (the news of the largest US companies for the card on Home, owner only), `api/marks.ts` (the held stocks from the database, kb_runs and kb_book; their and SPY's snapshots on the data host), `api/check-ticker.ts` (asset record, daily bars), `api/summary.ts` (Alpaca news, corporate actions) |
| Supabase Vault | `kaibot_alpaca_paper_key_id`, `kaibot_alpaca_paper_secret`: the trading pair again | the database dead-man (pg_cron), which must cancel and sell on the real paper account when the Mac is gone ([failsafe.md](failsafe.md)) |
| `staging.env` (optional) | a staging account's own keys, same names as `.env` | a staging engine only ([always_on.md](always_on.md)) |

**Why a second Alpaca account.** Alpaca paper keys can't be scoped. A key pair that can read market data or
positions can also place orders on its account, and there is no read-only or data-only key. So the helpers that need
market data only get the key pair of a **different** paper account, which holds nothing and is never traded. That
pair can place orders only on that empty account: it can't see, buy or sell anything of the real paper run. The
ticket's test, "the relay's key cannot place an order", holds because the account is a different one, not because
the key is weaker. `scripts/data_key_check.py` checks exactly that (below). Each account also has its own single IEX
stream connection, so the relay no longer competes with anything on the trading account's connection.

## File modes (#842)

Every file in `~/Projects/kaibot-secrets/` is the owner's with mode 600 (`-rw-------`), and the folder is 700
(`drwx------`). Since #842 (audit 3 O-13) `run_engine.sh` checks the `.env` it is given and `helper.env`, `data.env`,
`staging.env`, `runner_gh_token` and `backup.pass` next to it. An engine start is **refused** with a `FAILED` line
naming the file and the `chmod` that fixes it, and `run_engine.sh --check` prints the same line and exits 1, when:
the file belongs to another user, or has any group or other bit; or the folder is writable by group or others. A
folder others can only list gives a `WARNING`. (The research runner refuses its token file the same way.)

```bash
chmod 700 ~/Projects/kaibot-secrets && chmod 600 ~/Projects/kaibot-secrets/*  ~/Projects/kaibot-secrets/.env
ls -la ~/Projects/kaibot-secrets/      # good: drwx------ for ., -rw------- for every file
```

## The database password

The `postgres` password (Supabase > Project settings > Database) can read everything, Vault's decrypted secrets
included. It never goes on a command line: a process list shows a command line, connection string and all, to every
process of the same user while it runs (#842, audit 3 O-13). Not `psql "$DATABASE_URL"`, and not `-c password=`.
Instead, once, on the Mac:

1. `~/.pg_service.conf`:
   ```ini
   [kaibot-prod]
   host=db.dosdkdlxejqynbgkjhup.supabase.co
   port=5432
   dbname=postgres
   user=postgres
   sslmode=require
   ```
   The direct host answers over IPv6 only; on an IPv4-only network use the session pooler's host, port and user
   from Supabase > Connect (user `postgres.dosdkdlxejqynbgkjhup`), here and in step 2.
2. `~/.pgpass`, one line, then `chmod 600 ~/.pgpass` (libpq ignores the file when others can read it):
   `db.dosdkdlxejqynbgkjhup.supabase.co:5432:postgres:postgres:<the database password>`
3. Use it: `PGSERVICE=kaibot-prod psql -X -1 -v ON_ERROR_STOP=1 -f migrations/<file>` (a migration), or
   `PGSERVICE=kaibot-prod ./scripts/shadow_results.sh`. Check while one runs: `ps -Ao command | grep [p]sql` shows
   no password.

Remove any `DATABASE_URL=` line from the shell's profile and from `.env`: no script reads it any more.

## Every process and the secret it reads

| Process | How it runs | Reads | Never reads |
|---|---|---|---|
| Engine (`python -m kaibot.engine`) | `run_engine.sh`, under the always-on service (`com.kaibot.engine`) | `.env`: the trading pair, the service key, FRED, Finnhub, Anthropic (agent room), SEC user agent | `helper.env`, `data.env`, the runner token |
| Watchdog (`kaibot.engine.watchdog`) | started by `run_engine.sh` beside the engine | `.env`: the trading pair (cancels entries, keeps stops), the service key | the others |
| Alarm pinger (`scripts/healthcheck.py`) | beside the engine (`service_run.sh`) and in the nightly job | `.env`: `HEALTHCHECKS_PING_URL` only | everything else |
| **Ticker-check worker** (`scripts/run_ticker_checks.py`) | beside the engine (`service_run.sh`) | **With `data.env`:** `data.env`: the **data pair** (asset record, daily bars); `.env`: only `SUPABASE_URL`, the service key (it answers `kaibot.ticker_check` rows: no helper function for them yet) and `FINNHUB_API_KEY`. The trading pair's values are never sliced out of their lines or kept (`common/secret_files.read_names`); the file's text passes through memory once while it is read. **Without `data.env`** (until the owner's setup): the `.env` and its trading pair, as before #712, with a `WARNING` at each start in `ticker_checks.log` | with `data.env`: **the trading pair** (#712); always: `helper.env`, the runner token |
| **Price relay** (`scripts/price_stream.py`) | beside the engine when `KAIBOT_PRICE_STREAM=on` | **With `data.env`:** `helper.env` (signs in as the helper; held stocks through `kb_helper_held_symbols`, migration 0053; heartbeat and broadcast through 0038) and `data.env` (the **data pair**: the clock and the IEX stream); a trading pair still in `helper.env` is skipped; no `helper.env`, or a bad `data.env`, stops it (no fall-back). Until 0053 is applied it streams nothing (said once). **Without `data.env`** (until the owner's setup): as before #712, `helper.env` with its paper trading pair (held stocks by `GET /v2/positions`), else the `.env` with the service key, with a `WARNING` at each start in `price_stream.log` | with `data.env`: **the `.env`** and any trading pair (#712; in Docker the box gets only `helper.env` and `data.env`); always: the runner token |
| Nightly job (`service_run.sh daily`) | `com.kaibot.daily` | `.env`: `fetch_daily.sh` reads the trading pair for SIP daily bars; the notice job (`publish_notices.py`) reads `helper.env` (else the service key) | |
| Research runner (`scripts/research_runner.py`) | `com.kaibot.research-runner`, every 15 min | `runner_gh_token`, for GitHub only (#711). It never opens `.env`: a job marked `env` gets `--env <path>` and opens it itself. **Once it is its own user (#837, `install_runner.sh --daemon`)** both are the runner's own files in `~kaibot-runner/Projects/kaibot-secrets` (700): a `.env` of only `SEC_USER_AGENT`, `FRED_API_KEY`, `ALPHAVANTAGE_API_KEY` and the data pair, and since #1966 a `helper.env` of the three helper names ([research_runner.md](research_runner.md), "Its own macOS user"); it cannot open the owner's folder at all | `.env`, `helper.env`, `data.env`; after #837 every file of the owner's secrets folder |
| Runner jobs (`ops/runner/allowed.yaml`) | the runner, one at a time | `shadow_results.py`, `run_ablation.py`: `helper.env`. Scripts marked `env` (the SEC and fundamentals fetchers): the one or two lines of `.env` they need; `fetch_av_earnings.py`: `ALPHAVANTAGE_API_KEY` from `data.env`, and, for the display-only earnings calendar, the helper sign-in of `helper.env` (0058, #838) once that works, until then `SUPABASE_URL` / `SUPABASE_SERVICE_KEY` from `.env` (0054) | the runner token (never in a job's environment) |
| Dead-man (`kaibot.deadman_tick`) | pg_cron in Supabase | Vault: the trading pair | everything on the Mac |
| Dashboard (`apps/web/`) | Vercel and the owner's browser | the browser: the publishable key and the owner's sign-in. Its API routes: Vercel's environment (above), today with **the trading pair**, until #835 | everything on the Mac |
| Hand-run scripts | by the owner | `.env`: `go_live_paper.sh`, `alpaca_no_shorting.sh`, `alpaca_fee_activities.sh`, `smoke_test_keys.py`, `probe_alpaca_idempotency.py` (trading pair); `trial_registry.py`, `run_config_replays.py`, `eval_room.py --live`, `outage_drill.sh` (service key); the research fetchers (data keys of `.env`). `data_key_check.py` reads `data.env`, `helper.env`'s names and, to compare the two accounts, the trading pair | |
| Backups (`backup_local.sh`) | nightly | no secret: the secrets folder is never in a backup ([backup_restore.md](backup_restore.md)) | all of them |

Still holding the trading pair outside the engine and the watchdog: the dead-man's Vault copy (it must be able to
trade the real account, by design; whether it stays is the owner's call in the audit), the nightly `fetch_daily.sh`
and the hand-run research fetchers (`collect_alt.py`, `fetch_daily.py`, and others). Those read market data only
and are the next candidates for `data.env`; they were not moved in #712.

## Vercel's keys (#835, audit 3 O-3 and O-12)

Today the trading pair of the real paper account is in Vercel's environment as well as on the Mac. Three API routes
read it: `api/marks.ts` (the open positions, `GET /v2/positions`, and SPY's snapshot), `api/check-ticker.ts` (the
asset record and daily bars) and `api/summary.ts` (Alpaca news and corporate actions). A key that can read
positions can also place orders (above: there is no read-only Alpaca key), so Vercel can trade the real paper run.
**Done when:** the pair in Vercel belongs to the second paper account, a request with the old trading pair answers
401, and this page lists Vercel (the row above).

In this order. Steps 1 and 2 are code (`apps/web/api/`), done by the pull request of #835; 3 to 6 are the owner's.
**Merge order:** that pull request makes the three routes read the data pair only, so until step 3 is done Home's
live prices, Vercel's ticker checks and the summary's Alpaca news say "unavailable" (the Mac worker still answers
ticker checks, and the close marks stay). Best: step 3 first, then the merge, then step 4.

1. **Positions from the database (done).** `api/marks.ts` takes the held stocks and their size from the database
   with the owner's own session (`kb_runs`: the newest running or paused paper run; `kb_book`: its latest booked
   session, shares summed per stock) instead of `GET /v2/positions`, and reads the held stocks' and SPY's
   snapshots in one GET on the data host with the data pair.
2. **The data pair's names (done).** All three routes read `ALPACA_DATA_KEY` / `ALPACA_DATA_SECRET` (the names
   of `data.env`) and never `ALPACA_API_KEY`, `ALPACA_SECRET` or `ALPACA_API_SECRET`. Asset records, bars, news and
   corporate actions answer any paper account's key. `tests/test_vercel_keys_835.py` checks both steps.
3. **The data pair in Vercel (owner).** Vercel > the kaibot project > Settings > Environment Variables, Production
   (and Preview if it is set there): add `ALPACA_DATA_KEY` and `ALPACA_DATA_SECRET` with the values of `data.env`
   (the second, empty paper account: its setup is below, #836). Redeploy, and check Home's prices and a ticker check.
4. **The trading pair out of Vercel (owner).** Delete `ALPACA_API_KEY`, `ALPACA_SECRET` and any `ALPACA_API_SECRET`
   there. Redeploy; Home and a ticker check still work.
5. **One rotation of the trading pair (owner, outside 09:30-16:00 ET, no engine order in flight).** The old pair
   was in Vercel, so it is treated as seen. Alpaca, the real paper account: API keys > Regenerate. Then, before
   the next engine start, put the new pair in every place that holds it:
   - `~/Projects/kaibot-secrets/.env` (`ALPACA_API_KEY`, `ALPACA_SECRET`), mode 600;
   - Supabase Vault, for the dead-man: `select vault.update_secret(id, '<new key id>') from vault.secrets where
     name = 'kaibot_alpaca_paper_key_id';` and the same for `kaibot_alpaca_paper_secret` ([failsafe.md](failsafe.md));
   - `helper.env`, only if its trading-pair lines are still there (better: delete them, #836 step 7 below);
   - `staging.env` only if it uses the same account (it should not).
   Then `./scripts/service.sh restart`, and `python3 scripts/smoke_test_keys.py ~/Projects/kaibot-secrets/.env`
   (prints no key value).
6. **Check (owner).** With the OLD pair, from any shell, the answer must be `401`:
   ```bash
   curl -s -o /dev/null -w '%{http_code}\n' -H 'APCA-API-KEY-ID: <old key id>' \
        -H 'APCA-API-SECRET-KEY: <old secret>' https://paper-api.alpaca.markets/v2/account
   ```
   Type the old values only into that command (not into a file or a chat); clear the shell history line after.

## The data key (one-time setup, owner, about 10 minutes, outside market hours)

1. **A second paper account.** Alpaca: sign up a second free account (a second email), open its paper trading.
   Don't fund it or trade it. Paper > API keys > Generate. (If your Alpaca login lets you add a second paper account,
   that works too: any paper account other than the one the engine trades.)
2. **Migration 0053** (`migrations/0053_helper_held_symbols.sql`): the relay reads the held stocks through the
   helper. The stakeholder applies it, any time ([migrations_pending.md](migrations_pending.md), step 40).
3. **The data file** on the Mac, a new file (never in `.env`, never `helper.env`):
   ```bash
   cd ~/Projects/kaibot-secrets
   ( umask 077; printf 'ALPACA_DATA_KEY=%s\nALPACA_DATA_SECRET=%s\n' '<the second account key>' '<its secret>' > data.env )
   chmod 600 data.env
   ```
4. **Check it** (prints no key; only GETs, no order):
   ```bash
   cd ~/Projects/kaibot && PYTHONPATH=src python3 scripts/data_key_check.py
   ```
   Every line but one should be `OK`: data.env holds the data pair only; the data pair signs in; **the data account is
   not the trading account**; it holds no position; it reads market data. The line "helper.env holds no trading pair"
   stays `FAIL` until step 7.
5. **Restart the service** outside 09:30-16:00 ET: `./scripts/service.sh restart`. From this start the two helpers
   use the data key: `logs/ticker_checks.log` says "market-data key of the second paper account (no trading key
   here)", and `logs/price_stream.log` says "signed in as the helper with the market-data key" (and, until 0053 is
   applied, "migration 0053 is not applied ... streams nothing").
6. **Watch one session**: ticker checks answer on the Strategy page, and (with 0053) the dashboard's prices stream.
7. **Then take the trading pair out of `helper.env`**: delete its `ALPACA_API_KEY` and `ALPACA_SECRET` lines (they
   are no longer read once `data.env` exists; nothing deletes them for you). Run `data_key_check.py` again: every
   line `OK`.

**Before the setup nothing stops (Product, 26 Nov 2026).** Without `data.env` the ticker-check worker and the price
relay run exactly as before #712, on the paper trading key, and each start writes a `WARNING: no market-data key
file ...` line in its log. The moment `data.env` exists, neither reads the trading key again: there is no fall-back
from a `data.env` that is there but wrong (it stops the helper with a message), and with `data.env` but without
0053 the relay streams nothing rather than read positions with the trading key (the dashboard keeps its 10 s
prices). To go back deliberately: remove `data.env` and restart.
