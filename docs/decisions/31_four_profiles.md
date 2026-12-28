# Decision 31: four profiles, from "Kaibo does it all" to "Custom: everything is yours" (paper only)

- **Status:** the owner's ask and her ruling on Custom are **taken** (21 Dec 2026, in chat with Product and on the
  question card "How far should Custom go?": **"Truly everything"**). The settings per profile, the guardrails, the
  side-run approach for several runs and the cut line below are **Product's proposal**; the owner may overrule any of
  them. Four questions for her are bundled in section 9.
- **Milestone:** M38 "Four profiles (December)", due **31 Dec 2026** (#1903 and the stories listed in section 8).
- **What this record changes by itself:** CLAUDE.md's line on profiles (section 7) and nothing else. No code,
  configuration, risk limit, migration or pre-registration changes here, and no trial row is logged. Every change it
  asks for is a story with its own rules (tests first, two keys on `risk/gate.py`, sizing and broker, merges outside
  09:30-16:00 ET, production migrations with the owner's OK).

## 1. The owner's ask (21 Dec 2026, her intent in her words where it matters)

- Four default profiles, shown **left to right with what the user may change growing** from one to the next.
- **1. Kaibo default:** "Kaibo does it automatically." Nothing to configure. Choosing it shows a clear explanation that
  Kaibo does everything, and lists and explains every safety net.
- **2. and 3. Two medium profiles:** every safety net, the security and the market filter stay **on**; each gives the
  user "1 or 2 configuration changes", profile 2 fewer than profile 3. **Profile 3 may switch the market filter
  off**; every other safety check stays.
- **4. Custom:** after **Next**, every setting is the user's: the stocks (pick stocks, pick sectors, the existing
  lists), every algorithm setting, the market filter, every safety net and check, when to sell. All safety checks
  start **on**, as toggles. "A cool dashboard", as intuitive as the best no-code algo platforms.
- **Several paper profiles per user**, for example one run on Kaibo default and one on Custom, side by side.
- **Custom may turn off truly everything**, including the hard limits (the most in one stock, the daily loss cap,
  the dead-man and the kill switch). Paper only.
- "There is no backend change needed, just the UI." Section 5 checks this against the code: it holds for profiles 1
  and 2, not for 3 and 4 or for runs side by side.

## 2. The four profiles

Working names; Design proposes the final names and the owner approves them with the screens.

| | 1. Kaibo default | 2. Guided | 3. Flexible | 4. Custom |
|---|---|---|---|---|
| Who it is for | "Do it for me" | "I want a say in how bold" | "I also want to call the market myself" | "Every dial is mine" |
| Settings the user changes | none | **1**: the level | **2**: the level, the market filter | **all** (section 3) |
| Safety nets | all on, locked | all on, locked | all on and locked except the market filter | all start on; each can be turned off |
| Engine work needed | none | none | the market filter per run (G3) | G1-G7 (section 5) |
| Badge | none | none | "Market filter off" when off | "Safety nets off" when any net is off |

The pot's amount and the run's name are facts of a run, not settings: every profile asks for them, as today.

## 3. Exactly which settings each profile exposes

Legend: **locked** = shown with its value and a one-line explanation, not changeable; **pick** = the user chooses;
**off ok** = Custom may switch it off. "Today per run" says whether the engine already reads it per run (section 5).

| Group | Setting (dashboard words) | Engine name today | Default (Kaibo default) | Today per run | 1 | 2 | 3 | 4 Custom |
|---|---|---|---|---|---|---|---|---|
| Level | How bold (Steady / Balanced / Hunter) | `kaibot.run.level` | Balanced | **yes** | locked | **pick** | **pick** | pick, or set each limit below by hand |
| Stocks | Which stocks | `multi_day.live_universe: full_index` | the S&P 500 as it is each day | no (one file, read at engine start) | locked | locked | locked | S&P 500, sectors, my lists, picked stocks, exclude |
| Algorithm | The rule | `trend_momentum` (paper experiment to 31 Jan 2027) | trend_momentum | no | locked | locked | locked | trend_momentum, mom_12_1_band, or one of my rule cards |
| Algorithm | How many stocks at most | `max_names` | 30 | no | locked | locked | locked | 1-50 |
| Algorithm | Buy from the top / keep while in the top | `enter_top` / `exit_top` | the pre-registration's values | no | locked | locked | locked | sliders |
| Algorithm | Size per stock (risk per position) | `atr_risk` (k) | 0.1% of equity per ATR | no | locked | locked | locked | 0.05%-1% |
| Algorithm | How often it decides | the rule's schedule | weekly, after the close | no | locked | locked | locked | weekly / monthly |
| Market filter | Buy only while SPY is above its 200-day average | `market_filter` | on | no | locked | locked | **on/off** | off ok |
| When to sell | Leaves the top band; trend breaks | `exit_top`, `sell_if` | on | no | locked | locked | locked | sliders; trend exit off ok |
| When to sell | Sell everything at this fall from the peak (run end) | `run_drawdown_end_pct` | 13 / 21 / 27 % by level | via level | locked | via level | via level | 2-100 %, off ok |
| Limits | Most in one stock | `max_name_pct` (ceiling 20) | 10 / 15 / 20 % by level | via level (and `kb_save_config` risk, tighten-only) | locked | via level | via level | 1-100 %, off ok |
| Limits | Most in stocks overall | `max_exposure_pct` / `max_gross_pct` | 30 / 60 / 100 % by level | via level | locked | via level | via level | 0-100 % |
| Limits | Most in one sector | `max_sector_pct` | 40 % | no | locked | locked | locked | 5-100 %, off ok |
| Limits | Cash kept aside | `min_cash_pct` (+ 3% reserve) | 1 % (+3 %) | no | locked | locked | locked | 0-50 %, off ok |
| Limits | Overnight gap test per stock | `max_gap_loss_pct` | 15 % | no | locked | locked | locked | off ok |
| Limits | Daily loss cap | 0.75 / 1.5 / 3 % by level (`max_daily_loss_pct`, never above `HARD_CEILINGS`): no more buys that day, nothing is sold; three such days in 14 pause the run | 0.75 / 1.5 / 3 % by level | via level (and `kb_save_config` risk, tighten-only) | locked | via level | via level | 0.5-20 %, off ok; starts at the level's number |
| Limits | Orders per pass (backstop) | `pass_cap` 120 orders / 1.5x turnover | as configured | no | locked | locked | locked | off ok |
| Safety nets | Emergency stops under held stocks (fail-safe stops) | `engine/failsafe.py` | on | no | locked | locked | locked | off ok |
| Safety nets | Backup guard (watchdog) | watchdog process | on | no (whole account) | locked | locked | locked | off ok, main run only |
| Safety nets | Last-resort stop (dead-man, off-box, 15:56 ET) | Supabase `pg_cron` dead-man | on | no (whole account) | locked | locked | locked | off ok, main run only |
| Safety nets | Automatic halts (the gate's kill switch trip, data checks, corporate-action guard) | `risk/gate.py` `kill_switch`; `KAIBOT_DAILY_CHECKS_BLOCK`; `corp_guard` | on | no | locked | locked | locked | off ok |
| Safety nets | Show me first (pre-open review) | the pre-open review | as today | no | locked | locked | locked | on/off |

**Always on, in every profile including Custom** (they keep the system honest; they are not risk preferences, so the
"truly everything" ruling is read as not covering them, see section 9 question 3): paper only (`BrokerAdapter`, paper
URL; no live keys or URLs anywhere); one engine at a time (the lease); the ledger and its reconciliation with Alpaca;
the clock-skew hold; point-in-time data; no LLM sets price, size, stop or exit; long only and no leverage (new
capabilities, not safety nets: a later story if wanted); every change logged; and the owner's own **Stop and sell**
button, which works on every run whatever its settings.

## 4. The Custom ruling and its guardrails

The owner ruled that Custom may turn off **truly everything**, the hard limits included, **on paper**. It replaces,
for Custom only, CLAUDE.md's "Profiles may only tighten `HARD_CEILINGS`" (section 7). The guardrails Product sets:

1. **Paper only, absolutely.** A Custom run whose nets are relaxed starts only on the paper broker; the engine asserts
   it at the session open and refuses the session otherwise (a test proves it). No live key, live URL or path around
   `BrokerAdapter`. This is also why the relaxed ceilings are a separate, named set (`CUSTOM_PAPER_CEILINGS` or a
   per-field "off"), never a change to `HARD_CEILINGS` or `BOOK_HARD_CEILINGS`, which stay as they are for profiles 1-3.
2. **Starts safe.** Custom opens with every net on and every value at Kaibo default's. Off is a deliberate act.
3. **Clear warnings.** Switching a net off shows what it protects against, in one sentence and one number where
   there is one (for example "Without the run end, a 1987-style day could cost about a third of the pot"). Saving a
   profile with any net off asks for a typed confirmation ("turn off").
4. **Visible everywhere.** A run with any net off carries a **"Safety nets off"** badge on Home, in the run switcher,
   on Positions, Results and Safety, listing which ones; profile 3 with the filter off carries "Market filter off".
5. **Logged.** Saving, starting and changing a profile write events (`profile_saved`, `profile_started`,
   `safety_net_off`, `safety_net_on`) with the before and after values; the engine's `session_start` names the
   profile and every net that is off.
6. **Every parameter change is a trial, unless the owner turned the test off (amended 22 Dec 2026, 10:32 Berlin).** The
   owner: testing a Custom profile on past prices "should be an optional field", and "even if the test is failing, if we
   want to proceed, then he should be allowed to proceed". So `test_on_past_prices` is a Custom setting, on by default.
   Off, the version is stored as not tested, logs no trial, and can be tested later once. The test never blocks: no
   Custom paper run waits for it, or is refused because it failed, is missing or was skipped. Built-in rules and rule
   cards keep their rules. With the test on, each saved Custom configuration runs a replay that logs a `trial` row
   (CLAUDE.md), in its own family `custom`, so Custom changes do not raise the luck bar of the programme's rules.
   A Custom result is labelled "Custom paper run: not tested" and never reads as a pass; it never starts a decision 25
   paper experiment, and decision 25's rule ("only a rule that passed may run as a paper experiment") is unchanged.
7. **No LLM output sets price, size, stop or exit.** Unchanged; Custom's controls are the user's own numbers.

## 5. "No backend change needed": checked against the code

**What the engine already reads per run (no backend work):**
- `kaibot.run.level` (conservative / balanced / aggressive, `kb_new_run`): it picks the book's limits from
  `config/profiles.yaml` (`multi_day.levels`, the rule's `max_exposure_pct` and `retire_drawdown_pct`;
  `risk/profiles.rule_book_limits`), so the exposure cap, the most in one stock and the run end follow the level.
- `kaibot.run.amount_usd` (the pot).
- The applied owner config (`kb_save_config`, checked by `kaibot.config_check`, read at the session open by
  `Engine._load_rules`): tighten-only. On the live book only `risk.max_position_pct` reaches it (through
  `engine.policy()` into `live_limits`, the per-name cap); its `focus`, `timing`, `strategies` and `advanced` sections
  belong to the retired intraday path and do not change what the book buys.

**So:** profile 1 (Balanced, locked) and profile 2 (the level) need **no engine work**: `kb_new_run` with a level is
enough. Storing several named profiles needs a table (G1).

**Gaps, with the minimum backend work for each:**

| Gap | Needed by | Minimum work | Owner | Size |
|---|---|---|---|---|
| G1 Profiles stored, with a kind and settings; a run started from a profile | all four, several runs | migration: `kaibot.profile` (owner, kind, name, settings jsonb, version), `kb_profile_save/list/delete`, `kb_profile_capabilities` (which settings the engine reads now), `kb_new_run(..., p_profile)`; the server checks each kind's whitelist (kind 1 none, 2 level, 3 level + filter, 4 the Custom schema) | Backend-quant | M |
| G2 Several profiles running side by side | several runs | the engine runs **one** run on **one** Alpaca paper account (a `new_run` sells the old book). Proposal: the run that trades on Alpaca is the **main run**; every other active profile is a **side run** the evening research runner plays through the same decision core with `SimBroker` (no second simulator, no second engine), labelled "Side run: simulated with Kaibo's paper fill model, not sent to Alpaca" | Backend-quant (+ QA-Ops for `ops/runner/allowed.yaml`) | M |
| G3 The market filter per run | 3, 4 | the run's profile sets `market_filter` on trend_momentum at the session open; the "no filter" variant gets a pre-registration addendum and a replay that logs its `trial` row before its first run | Backend-quant | M |
| G4 Relaxed hard limits on paper | 4 | `risk/gate.py`: a separate `CUSTOM_PAPER_CEILINGS` (or per-field off) used only when the run's profile is Custom and the broker is paper; `validate_book`/`live_limits` take the ceiling set from the run; property tests first; two keys | Backend-quant + QA-Ops | L |
| G5 Per-run switches for the nets | 4 | the engine reads the run's net switches at the open (fail-safe stops, automatic halts, data checks, pass cap, run end, gap test); the dead-man and the backup guard read the main run's switches (migration on the dead-man's function) | Backend-quant + QA-Ops | L |
| G6 The run's own stocks | 4 | the book path takes the run's universe (S&P 500, sectors, a checked list, exclude) instead of the one engine-wide `live_universe`; lists only through `kb_check_ticker` | Backend-quant (+ Data for sector data) | M |
| G7 The rule and its settings per run, each save a trial | 4 | the run's profile picks the rule and its parameters within each field's range; a save queues a replay that logs a `trial` (family `custom`); a daily loss cap (new) | Backend-quant | L |

**Cut line for 31 Dec (Product):** must ship: G1, G3, G4, and the UI for all four profiles with Custom's controls
switched on as each gap lands (the server's capability list decides which controls are live, so the dashboard never
shows a control the engine ignores: M27's "only true things"). Stretch for December, otherwise first week of January:
G5's dead-man and backup guard switches, G2 (side runs), G6 lists and G7's rule cards. The owner sees the cut line in
the daily status every evening.

## 6. Who builds what

Design (the screens, owner approval first), Frontend (`apps/web`), Backend-quant (migrations, engine, gate), QA-Ops
(tests, DST seeds, the second key, the final pass). Stories in section 8; Product's design brief is
`docs/decisions/31_four_profiles_design_brief.md`, which Design adopts as `docs/design/profiles_v1.md`. The architecture board is updated by the team that adds an engine step (G3-G5).

## 7. CLAUDE.md amendment

"Profiles may only tighten `HARD_CEILINGS`" becomes "Profiles may only tighten `HARD_CEILINGS`, except the
owner-approved Custom profile on paper (decision 31)." Everything else in that line and file stands.

## 8. The M38 stories (milestone M38, label `epic:profiles`)

| Wave | Stories | Runs in parallel |
|---|---|---|
| 0 (21-22 Dec) | #1903 P1 this record; #1904 D1 design (owner approval); #1905 B1 contract + migration | D1 and B1 in parallel after P1 |
| 1 (22-24 Dec) | #1911 F1 picker + default sheet; #1906 B2 market filter; #1907 B3 relaxed ceilings (tests first) | all three |
| 2 (24-29 Dec) | #1912 F2 Guided/Flexible; #1913 F3 Custom dashboard; #1908 B4 net switches; #1909 B5 stocks + rule; #1910 B6 side runs | all; F3's controls go live as B3-B5 land |
| 3 (28-30 Dec) | #1914 F4 universe picker; #1915 F5 switcher + badges; #1916 Q1 tests and DST seeds (second key on B3, B4); #1917 Q2 final QA | F4 and F5 in parallel; Q2 last |

## 9. Questions for the owner (bundled)

1. **Several runs:** one main run trades on the Alpaca paper account and the others are side runs simulated each
   evening (G2). Alternative: a separate Alpaca paper account per run, which needs a second engine (against "never two
   engines") and keys per account. Product recommends side runs.
2. **Merges:** M38's engine, gate and migration changes are "never without the stakeholder" (`docs/teams.md`). Product
   asks for the M7-style mandate for M38 only: merged on paper when both keys agree, checks are green and it is
   outside 09:30-16:00 ET, each listed in the daily status; the migrations applied with her OK in the status.
3. **What "truly everything" covers:** Product reads it as every safety net and limit, but not the integrity checks in
   section 3's "always on" list, and never the owner's own Stop and sell button. Confirm or widen.
4. **Design approval** of the screens (`docs/design/profiles_v1.md`) when Design posts them (planned 23 Dec).

## Amendment: one builder (the owner, 23 Dec 2026)

- **Decided by the owner:** the rule cards and Custom are joined into one builder, in December, so the owner's own rule
  can trade on paper. The screens wait for the owner's approval of the designs; the engine and database parts do not.
- **First part (0113):** Custom's `rule` offers `own_rule`: one or two of the rule cards' six signals, computed by the
  rule cards' own code (`strategies/user_rule.py`), inside the shape and limits Custom already has. One decision core:
  the paper run, side runs and the replay use the same strategy object. Pre-registration: `docs/prereg/addenda/own_rule.md`.
- **Second part (0114):** a stop loss and a take profit for every Custom rule, off by default, judged on each day's close
  and sold near the next close (`docs/prereg/addenda/price_exits.md`). No order rests at the broker for them.
- **Third part (0115):** up to three of ten signals with shares, seven checks before buying, four rhythms, the trade day
  and a cap on new stocks (`docs/prereg/addenda/own_rule.md`, Amendment 1). Every default is the rule as it was.
- **Fourth part (0116):** a trailing stop, a stop by a stock's own swings, no loss after a gain, the longest and
  shortest time held, and the trend exit's average (`docs/prereg/addenda/price_exits.md`, Amendment 1). All off by default.
- **Fifth part (0117):** what the rule does in a weak market: stop buying, hold half or sell everything, after a wait, and
  a slow way back (`docs/prereg/addenda/market_weak.md`). The default is the market filter as it was.
- **Sixth part (0118):** a stop or a profit may sell a part, a wait before a sold stock is bought back, pauses of new buys
  after a week's or month's loss or a row of losing sales, and fewer orders at a time
  (`docs/prereg/addenda/sell_parts_limits.md`). The defaults are the runs as they were; none of them ever holds back a sale.
- **Seventh part (0119):** one of the owner's stock lists or picked stocks, copied into the saved version; equal sizes or more
  of the best; when sizes are brought back in line; and a cap by what a stock trades (`docs/prereg/addenda/position_sizes.md`).
  Every default is as it was. Spare cash in SPY is not built (the reasons are in that document).
- **Eighth part (0120):** how the test on past prices is run (years, costs, pot, and up to four slightly different
  settings, each a trial of its own; Amendment 9 of the runs' addendum), and a message when a run trades. Neither changes
  a trade.
- **Product's reading:** section 4's ruling covers it, so a failed or missing test never blocks a start on paper.
- **Unchanged:** the "always on" list of section 3; no LLM sets a price, size, stop or exit.

## References

Decisions 12 (owner config), 15 (engine v3, one decision core), 22 and 30 (owner decisions), 25 (rule cards and the
test budget), 27 (multi-user; invited people only watch, decision 30 #4); `config/profiles.yaml`; `risk/gate.py`
(`HARD_CEILINGS`, `BOOK_HARD_CEILINGS`); `risk/profiles.py`; `engine/daily_engine.py` (`rules_for`, `live_limits`);
`engine/userconfig.py`; migration 0011 (`config_check`); `docs/design/research_m5_config_ui.md`.
