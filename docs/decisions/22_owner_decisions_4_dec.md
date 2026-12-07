# Decision 22: the owner's answers of 4 Dec 2026 to the second and third audits (#731, #897)

- **Status:** **taken by the owner** on 4 Dec 2026, in chat with Product, and recorded by Product on #897
  ([comment 7416603343](https://github.com/falconomad/kaibot/issues/897#issuecomment-7416603343)). This record
  writes them down beside the earlier decisions they touch. It decides nothing itself: every answer below is the
  owner's, quoted from that comment, or a row settled earlier by Product under the owner's permission on #600
  (cited where it is).
- **What it does not do.** It changes no code, no configuration, no risk limit, no live setting and no
  pre-registration. Where an answer needs work (a configuration, an amendment, a release), the ticket that does
  it is named; that ticket follows its own rules (tests first, two keys, a soak, a release).
- **Still open.** The rows the owner has not answered are listed in section 4 with their exact question and
  options. Until she answers, each keeps the default named there.
- **Where the research answers are carried out.** Decision 23 (`23_owner_research_decisions.md`, #875): the
  experiment's label and end date in `config/profiles.yaml`, and the power line every verdict prints.

## 1. The answers (owner, 4 Dec 2026)

| # | Subject | Answer | Where it applies |
|---|---|---|---|
| 1 | The Mac: FileVault or automatic login (#731, #897) | **Automatic login**, not FileVault. macOS updates **download only** (her step) | `docs/ops/always_on.md`, `docs/ops/owner_steps_dec.md` steps 2-3, #853 |
| 2 | The Mac at weekends (#897) | **Off at weekends.** Planned stops go through `./scripts/service.sh stop`. Weekend alarms must expect a planned stop | #853, #829, `planned_stop` |
| 3 | The repository (#897) | **Stays public.** Issues and comments are limited to collaborators | `owner_steps_dec.md` step 15 |
| 4 | The Supabase account created on 24 Nov (#897) | **Delete** it (unconfirmed, never signed in) | `owner_steps_dec.md` step 17 (her click) |
| 5 | The `trend_momentum` paper experiment (#897, #875 item 1) | **Keeps running until 31 Jan 2027, then reviewed.** Rule and cap unchanged (Hunter, 100% cap) | #875; `config/` carries the end date and label (#875's done-when) |
| 6 | The 97% index core on paper (#897, #875 item 2) | **Not on paper yet.** Wait for the re-run on corrected data | #710, #875. Its cap, when it goes on paper, is still open (section 4) |
| 7 | The cash convention of the book test (#731, #897, #875 item 5) | **Idle cash at the T-bill rate.** It applies to runs from now on, judged on the hold-out. The existing core run does **not** count as a pass (the owner chose this knowing that, with bills, that run would meet the mark) | decision 18 (B2 is still judged with cash at 0% in `config/gate_v3.yaml` until #875 changes it) |
| 8 | What "proven" means (#897, #875 item 3) | **One main pre-registered hypothesis per family** | decision 16/18; #875 writes the rule into the gate (see section 3) |
| 9 | The judged fill (#731 "market-on-close", #897) | **The 15:50 fill** (decision 19, option B). Live keeps the 15:50 DAY market orders | decision 19; decision 18 section 12 (`final_requires.fill: at_1550`) already implements it |
| 10 | Widening to the full S&P 500 (#849, #897) | **Go ahead now**; the owner overrides the postponement. Product ships it only through a release that passes a full soak with the wide universe, never as a mid-session change | #849 |
| 11 | Recorded real sessions in the public repository (#867) | **No** | #867 |
| 12 | January's scope: read-only viewers or a pot per person, and the data licences (#897) | **Decide in January** | #725 (cloud), January |

## 2. Rows settled before 4 Dec (by the owner's action or by Product under #600)

These rows of #731 and #897 needed no answer on 4 Dec. They are listed so that every row of both issues has one
place.

| Row | How it was settled | Evidence |
|---|---|---|
| Protect `main` (#731 first action, #897) | Owner, 29 Nov 2026 22:34 Berlin: ruleset "protect main" (28353560), no force-push or deletion, pull request required, required checks | #681 |
| Protect the release tags (#897) | Not possible on a personal repository (GitHub 422: Actions cannot be a bypass actor). Product, 4 Dec: no tag ruleset; release verification (#841) protects instead. Revisit if the repository moves to an organisation | #834 |
| Pin the engine to release tags (#731), which code trades (#897) | Releases `rel-*` cut by `release.yml` after a green soak; the engine runs a pinned release (rel-20261204-1 on 4 Dec) and auto-release installs the next | #828, #841, #727 |
| Default-off data checks, daily checks, book-stop band (#731) | Product, 26 Nov, under #600: daily data checks on (block buys only); `price_jump` and the book-stop band stay off | #695 |
| An owner-operated "halted" switch (#731) | Product, 25 Nov: no. Pause and flatten remain | #731 |
| Remove the intraday code from the live tree (#731) | Done by Product under #600: the intraday rule is off the live loop and `core.py` split | #694 |
| Invites (#731) | Product, under #600: owner-only invites, the email check answers "ok" only, redeem by code | #721, migration 0048 |
| A second Alpaca paper account for data (#731) | The code is done (#712, #792); opening the account is the owner's step (`owner_steps_dec.md` step 22) | #712, #836 |

## 3. What follows from the answers (work for the named tickets, not done by this record)

- **#875 (M26 12.6):** write the experiment's end date (31 Jan 2027) and label into the configuration; the cash
  convention (T-bill rate for book runs from now on, judged on the hold-out); the "one main pre-registered
  hypothesis per family" rule, by decision record amending decision 18. Under decision 16 section 13 the record
  that changes a mark is Product's to write; the choice is the owner's, taken here.
- **Decision 19:** the owner confirmed option B; its status line is updated.
- **#853 / `always_on.md`:** record automatic login, updates download only, weekends off.
- **#849:** the wide universe ships only in a release whose soak ran with it.
- **#867:** the recorded real sessions stay out of the public repository.

## 4. Still open: the owner's answer is needed

Product carries these to the owner in one list. Until each is answered, the default stands.

| Row | Question | Options | Default until answered |
|---|---|---|---|
| The book test's goal metric, B2 (#731, #897, #875 item 4) | Keep B2's mark, or name another, before the next book run? The T-bill answer settles the cash, not the mark | (a) keep "SPY − 2 points at ≤ 0.75× SPY's drawdown, or SPY + 1 point"; (b) another target she names | (a), and no further book run is judged until she confirms |
| The index core's cap (#731, #897) | At which cap does the index core go on paper, once its corrected re-run is in? | 27% (today's live cap), 80%, or 97% (research only today) | live cap stays 27% (#600) |
| Data corrections and re-runs (#990, #897 comment of 4 Dec) | Is #990's loader fix a `DATA_CORRECTIONS` entry, so a re-run of a counted configuration is not a new trial? | (a) yes, by a pre-registration amendment (as spin-offs, #266); (b) no, each re-run counts as a new trial | (b) |
| Paid Supabase plan or nightly dump (#897) | Pay for the Supabase plan (daily backups, leaked-password check), or keep the free plan with the nightly dump (#889)? | (a) paid plan; (b) free plan and the nightly encrypted dump | (b) |
| Cloud region and machine size (#731, #897) | Which region and machine for January's VM? | us-east4, us-east1 (e2-micro free tier) or europe-west3; size after the engine's memory is measured | decide in January |
| Google AI plan and Compute Engine credit (#731) | Which plan, and is Compute Engine covered by the credit? | per `docs/ops/cloud_move.md` | decide in January |
| A separate GitHub identity for the agents (#731, #897) | Create a second account for the agents so "reviewed by the owner" binds? | (a) yes (`owner_steps_dec.md` step 16); (b) no, one identity | (b) |
| T-bill ETF for idle cash, or Treasury funds as a diversifier (#731) | Allow a non-stock holding in the live book? | (a) T-bill ETF for idle cash; (b) Treasury funds as a diversifier; (c) no, stocks only (21 Nov) | (c) |
| The 28 Nov stop (#897, #827) | Was the Mac switched off on Sat 28 Nov about 01:56 CET? | yes (planned) / no (an outage) | recorded as unknown |
| Trading keys: rotation and removal from Vercel (#897) | Rotate the trading keys once and take them out of Vercel (after the data account) | do it in December / with the cloud move | waits for step 22 |
| Alpaca and Benzinga terms (#731) | Ask Alpaca in writing before any member sees news or derived text | part of January's scope | members see public cards only (#722) |
