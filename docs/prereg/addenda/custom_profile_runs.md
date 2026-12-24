# Pre-registered addendum: replays and paper runs of Custom profiles (family `custom`)

- **Ticket:** M38 B5, issue #1909 (decision 31 G6, G7, guardrail 6). Backend-quant, 22 Dec 2026.
- **Status:** frozen when committed. Append-only: a later change is a new section `## Amendment n` at the end.
- **Committed before the first run** of any Custom configuration: the engine reads these settings only from the code of
  #1909 and migration 0107.
- **What it does not change:** any rule's pre-registration, construction, marks or verdict; decision 25; gate v3; the
  hard ceilings of every other run.

## 1. What a Custom configuration is

One of two registered rules, `trend_momentum` or `mom_12_1_band`, with the owner's own values for these settings and
no other: at most N stocks (1 to 50), buy from the top 5 to 50%, keep while in the top 5 to 100% (never less than the
buy band), size per stock 0.05 to 1% of the pot per ATR, weekly or monthly, the market filter, the trend exit, the
book's limits (`gate.CUSTOM_PAPER_CEILINGS`), the S&P 500's sectors and a never-hold list. Weekly means the rule's
Wednesday; monthly means the first session of the month. The rule still resizes only in even weeks. With
`mom_12_1_band` every setting not chosen has the value the dashboard shows, not that rule's registered one. The
configuration is the owner's choice, not a hypothesis of the programme.

## 2. The replay of each saved version

- `python -m kaibot.evaluation.profile_trials`: the engine's decision core with SimBroker (`engine/daily.run_daily`), the
  point-in-time S&P 500, cost model v2, 15:50 fills where minute prices exist, gate v3's research window only. The
  hold-out is never opened for a Custom configuration.
- One trial row per version: `strategy` `custom_profile_<id>`, `family` `custom`, `variant` `config_replay`,
  `n_trials` 1. No other family counts it, and it is outside the three-a-month budget of rule tests.
- Not simulated, and said with the result when set: the daily loss cap, the run end and the live nets.
- Sectors are today's sector of each stock; a past member without one is left out and counted in the row.

## 3. How a result is read

It is labelled "Custom paper run: not tested". It has no verdict, is never a pass, never evidence for or against a
registered rule, and never starts a paper experiment (decision 25).

## Amendment 1 (22 Dec 2026, before any run): the test is optional and never blocks

The owner, 22 Dec 2026, 10:32 Berlin: whether a Custom profile is tested on past prices is an optional setting of its
setup, and she may go ahead even if the test fails.

- **Section 2 holds only while the setting is on.** `test_on_past_prices` is on by default. A version saved with it off is
  stored as `not_tested`, logs no trial row, and can be tested later, once.
- **No start waits for it.** A failed, running, missing or skipped test never stops a Custom paper run from starting,
  going on or becoming the main run.
- **A result now has an outcome:** `passed` when the settings earned more after costs over the window than the same
  amount held in SPY with its dividends (each session at the share invested at the close before, cash at 0%), else
  `did_not_pass`. It is one comparison with no allowance for luck. It is not the gate's verdict, gives the rule no
  standing and starts no paper experiment; the label "Custom paper run: not tested" and family `custom` stay.
- **Without SPY's dividends** there is no outcome (`could_not_run`).

## Amendment 2 (23 Dec 2026, before any run of it): the owner's own rule

The owner, 23 Dec 2026, 12:12 Berlin: the rule builder and Custom become one builder, in December.

- **Section 1 gains a third rule,** `own_rule` (`docs/prereg/addenda/own_rule.md`): one or two of the rule cards' six signals
  (`own_signal`, `own_signal_2`), with the same settings and ranges as the other two. As with `mom_12_1_band`, a setting
  not chosen has the value the dashboard shows. The signal settings are read only with this rule.
- **Sections 2 and 3 and Amendment 1 hold unchanged:** one trial row per tested version in family `custom`, the label
  "Custom paper run: not tested", no verdict, and no start that waits for a test.
- **A rule card copied into Custom is not that card's test.** The card's ranks become shares of the index and its weekday
  becomes Wednesday, so a card's result says nothing about the Custom run, nor the other way round.

## Amendment 3 (23 Dec 2026, before any run of it): stop loss and take profit

The owner, 23 Dec 2026, 12:15 Berlin: stop loss and take profit come with the one builder, in December.

- **Section 1 gains two settings,** `stop_loss_pct` (1 to 50) and `take_profit_pct` (2 to 500), for each of the rules
  (`docs/prereg/addenda/price_exits.md`). Both are off unless the owner sets them, and off is exactly the run without them.
- **Sections 2 and 3 and Amendments 1 and 2 hold unchanged.**

## Amendment 4 (23 Dec 2026, before any run of it): the own rule's further settings, and decision days

- **Section 1 gains** the settings of `docs/prereg/addenda/own_rule.md`, Amendment 1. Signals, shares and checks count only with
  `own_rule`; the rhythm, the weekday and the cap on new stocks count for all three rules. "Weekly means the rule's
  Wednesday" now holds unless the owner picks another day.
- **Every default is exactly the run without it.** Sections 2 and 3 and Amendments 1 to 3 hold unchanged. The trial row
  records the signals, shares, score and checks.

## Amendment 5 (23 Dec 2026, before any run of it): more exits

- **Section 1 gains** the six settings of `docs/prereg/addenda/price_exits.md`, Amendment 1, for each of the rules, with its ranges.
  Every default is exactly the run without them. Sections 2 and 3 and Amendments 1 to 4 hold unchanged.

## Amendment 6 (23 Dec 2026, before any run of it): a weak market

- **Section 1 gains** the five settings of `docs/prereg/addenda/market_weak.md`, for each of the rules, with its ranges. The
  defaults are exactly the market filter as registered. Sections 2 and 3 and Amendments 1 to 5 hold unchanged.

## Amendment 7 (23 Dec 2026, before any run of it): part sales and limits on new buys

- **Section 1 gains** the seven settings of `docs/prereg/addenda/sell_parts_limits.md`, for each of the rules, with its ranges.
  Every default is exactly the run without it. The trial row records them. Sections 2 and 3 and Amendments 1 to 6 hold
  unchanged.

## Amendment 8 (23 Dec 2026, before any run of it): sizes and stock lists

- **Section 1 gains** the settings of `docs/prereg/addenda/position_sizes.md`, for each of the rules, with its ranges, and two more
  choices of stocks: one of the owner's lists, or stocks picked one by one. The defaults are exactly the sizes and stocks as
  before.
- **A run on such a list is exploratory:** the stocks were chosen with today's knowledge. Its row and its result carry
  `hand_picked` and `exploratory`. Sections 2 and 3 and the earlier amendments hold unchanged.
- **Today's tickers find their past prices:** where the price store keeps a stock under another name (BNY under BK), the
  replay now looks it up. This also makes a never-hold stock with such a name count in a replay, as it already did live.

## Amendment 9 (23 Dec 2026, before any run of it): how the test is run, and slightly different settings

(Amendments 7 and 8 are kept for migrations 0118 and 0119.) Migration 0120. These settings change the test only: no
session, order, stop or size of a paper run ever reads them.

- **`test_years`** (`2`, `5` or `all`, the default): the last 2 or 5 years of gate v3's research window, or all of it. The
  window still ends before the hold-out, so "2 years" are its last two (2023 and 2024 today), not the two just past.
- **`test_costs`**: `normal` (the default) is cost model v2 as it is; `low` and `high` are half and twice its spread and
  impact (`run_daily`'s own `cost`). Fees never change. v2 is the programme's model of the costs, not a measurement of
  the owner's fills.
- **`test_pot`** ($1,000 to $1,000,000 in steps of $1,000; $100,000 is the default): the money the replay starts with.
  Shares are whole, so a small pot holds fewer stocks.
- **Another option is another look.** The options are part of the saved version. Changing one makes a new version, its test
  is a new trial row with `n_trials` 1, and no earlier row is replaced. The row and the result carry the options used, and
  the result says how many looks the profile has had. A result with `low` costs or fewer years is no better evidence.
- **`test_nearby`** (off by default): after the version's own replay, at most four more, each with exactly one setting moved:
  1. a fifth fewer stocks (at least one fewer);
  2. a quarter more stocks (at least one more);
  3. a buy band a fifth smaller;
  4. a buy band a quarter wider; "keep while in the top" moves up with it only when it would be below it.

  A number outside its setting's range is left out, never moved to the edge. Same window, costs, pot and prices. Each is
  a trial of its own: `custom_profile_<id>_v<n>_near<k>`, family `custom`, variant `config_replay`, `n_trials` 1 once it was
  started. They share the replay's time limit: when it is reached the rest are left out, which is said, and the
  version's own result stands.
- **Neighbours are a check for luck, not a menu.** The result gives their range and how many beat SPY, never which one did
  best. No outcome depends on them, and nothing offers to take one over.
- **Defaults** are exactly the replay as it was. Sections 2 and 3 and Amendments 1 to 6 hold otherwise unchanged; section 2's
  "one trial row per version" becomes one, plus one for each neighbour.
- **The result also carries** each month's last value of the rule and of the same amount in SPY (Amendment 1), both from
  100. It is a picture of the same run, not another one.
