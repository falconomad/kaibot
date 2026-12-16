# DRAFT, not in force: an amendment to `trend_momentum` (and `mom_12_1_band`): special cash dividends in the inputs

- **Status:** draft for Research, Product and the owner (lane data2, team:data, 14 Dec 2026; audit 4 D4-8, #1269).
  Nothing in this file is in force and no code changes with it: `Market.from_panel` still reads
  `adjusted("split", source="auto")` (no cash dividend of any kind in the signals). If Product accepts it, the text of
  section 2 below is copied into `docs/prereg/trend_momentum.md` as the next free amendment number (and the same text
  into `mom_12_1_band.md`), dated, **before** its first run; the code follows with its tests; the replay of section 4
  is run and logged as `trial` rows; only then does the live engine read the corrected inputs.
- **Number:** none yet. Amendment 32 is #1277's (on main); lane engine2b's draft for audit 4 area S also proposes
  text under 32 (PR #1417). Product numbers the accepted drafts in the order they are accepted.
- **Evidence:** `audit4/D_data.md`, D4-8; `src/kaibot/replay/multiday_core.py` (`Market.from_panel`, `spin_off_factors`);
  `src/kaibot/ingest/daily_bars.py` (the corporate-actions table carries Alpaca's `special` flag per cash dividend).

## 0. What the pre-registration says today (no change here)

1. Section 2 and item 1 of both momentum pre-registrations: "split-adjusted, no dividends". Signals (the 12-1
   momentum score, the 100-day average test, the 15% one-day move lock-out, the market filter on SPY) read closes
   adjusted for splits and stock dividends only.
2. Amendment 7 (#266, narrowed by Amendment 8): a spin-off is **value kept**, not a fall. The parent's prices before
   the ex-date are multiplied by P / (P + V). The reason given there applies word for word to a special cash
   dividend: it "is neither a split nor a dividend" in the sense the rule meant, and the inputs read it as a one-day
   fall of the payer. Amendment 7 item 3 left cash dividends out of the signals on purpose, and that stays true for
   **regular** dividends.
3. Research P&L already receives every cash dividend (regular and special) as cash on the ex-date (`DailyPanel.div`),
   and the live paper account receives it from Alpaca. Only the **signals** are affected.

## 1. The problem (D4-8)

A special cash dividend of D per share is paid out of the company's value: on the ex-date the price opens about D
lower, and nothing about the company's trend changed. With "no dividends" in the signals, a 10% special reads as a
10% fall:

- **12-1 score:** the payer's 12-1 return is about 10 points lower for the next 12 months (until the ex-date leaves
  the window); it can drop out of the top of the ranking and be sold at the next decision.
- **100-day average:** the close falls about 10% against its own average; a held payer near its average reads
  "below the average" and is sold (section 2, "Sells").
- **15% lock-out:** a special of 15% or more (with a small move on the day) is a "one-day close-to-close move above
  15%": the stock is not buyable for 90 sessions and a holding is sold.

Rare in the S&P 500 (a handful a year, most below 5%), but each one is a sale or a ranking change the rule never
intended, and the audit found nothing in `multiday_core.py` or `engine/daily.py` that reads the `special` flag.

## 2. Proposed text (to be copied as the amendment, if accepted)

> Written before any run with the change; no result with special-dividend-adjusted inputs had been seen. It corrects
> the rule's **inputs**, not the rule, in the way Amendment 7 did for spin-offs.
>
> 1. **Signals.** A special cash dividend is value kept. For a cash dividend row of the daily store's
>    corporate-actions table with `special = true` and `cash / P >= 2%` (P: the payer's last raw close before the
>    ex-date), every split-adjusted price of the payer before the ex-date is multiplied by `1 - cash / P`, as the
>    store's own `total` adjustment does for that one row. Regular dividends, and specials below 2%, stay out of the
>    signals (item 1 of the pre-registration unchanged). Point in time: only rows before the ex-date move, and only
>    a row whose ex-date is on or before the decision session is applied (the store's `adjusted(as_of=...)` rule).
>    A row flagged as a repeat (`dup`) is skipped, as everywhere. A dividend at least as large as P is ignored and
>    counted (`DailyPanel.notes["bad_dividends"]`), as today. Disputed keys are left alone, as for spin-offs.
> 2. **Why the 2% floor.** Alpaca sometimes flags a regular quarterly payment as special; below 2% the effect on a
>    12-month score or a 100-day average is inside the day-to-day noise, and leaving it out keeps item 1's "no
>    regular dividends" exact. The floor is fixed here and is not a tuning parameter.
> 3. **Research P&L unchanged.** Every cash dividend is already credited as cash at the ex-date to a position held
>    over it; nothing is credited twice.
> 4. **One core.** Code: one factor array built from the table (`replay/multiday_core.special_dividend_factors`, a new
>    function beside `spin_off_factors`), applied in `Market.from_panel` exactly where the spin-off factor is. It is
>    the one core for research and live (decision 15); the live engine reads it through the same builder.
> 5. **Trials.** A data correction adds no configuration. The first runs on corrected inputs repeat the frozen base,
>    neighbour and stress rows exactly, each logged as a `trial` row with `n_trials` 0 and the new data digest; the
>    earlier rows stay, marked as before this amendment, and the Gate B verdict is read from the corrected runs. If a
>    corrected run changes a verdict, both results are reported side by side (Amendment 7 item 4).

## 3. What the data team can say now, and what the replay must count

- The store's table keeps `special` for every cash dividend Alpaca returns (`daily_bars.ACTIONS_SCHEMA`), so the
  correction needs no new source, no new request and no budget (`config/sources.yaml` unchanged).
- Before the amendment is accepted, Research runs (offline, read-only) a count over the point-in-time S&P 500 of the
  store's ten years: the special rows, how many are >= 2%, and for each the sessions in which it changed a decision
  (a rank inside the top 30 crossing, a "below the average" sale, a 15% lock-out). The count goes into the amendment's
  evidence line. No result of a rule run is looked at before the text is frozen.
  The tool (#1269, read-only, signals only): `python scripts/check_special_dividends.py` (2016 to the last session before the hold-out) on the
  machine that holds `data/daily`. It writes `data/daily/check/special_dividends_d4_8.json`: the special rows, how
  many are >= 2%, and per row and frozen rule the decision sessions on which the payer's entry band, keep band,
  100-day average test or 15% lock-out reads differently once the row is value kept. If every rule shows 0 sessions,
  D4-8 closes as won't-do (Product, 15 Dec 2026); otherwise this draft is accepted.
- Known limit: Alpaca's flag is the only source of "special". A special Alpaca does not flag stays a fall (as today).
  The second-source check of #1237 compares closes, not dividends, so it cannot catch it.

## 4. The replay before the switch (when accepted)

1. Freeze the text above (copy into both pre-registrations, dated).
2. Code + tests (tests first): a synthetic panel with a 10% special and a 1% regular dividend; the special's pre-ex
   prices move by 0.9, the regular's do not; the bit-identity test of the momentum rules passes unchanged on a store
   without special rows.
3. Replay the frozen configurations on the corrected inputs with `SimBroker` (decision 15: go/no-go numbers only
   from the engine), each logged as a `trial` row (`n_trials` 0, data digest), and report side by side with the
   last uncorrected rows.
4. Only after that does the live engine read the corrected inputs (Product's release, outside 09:30-16:00 ET).

## 5. Not in this draft

- No change to regular dividends, the 2% floor's value after acceptance, the 15% lock-out's threshold, or any other
  part of sections 2-7.
- No change to the live engine or the rule now (#1269 D4-8: "a proposal, not a patch").
