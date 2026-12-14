# Template: the verdict on a paper experiment

Copy this file to `docs/decisions/<nn>_<rule>_verdict.md` and fill it in. One page. Facts first, then the owner's
verdict. Written by Product from the inputs listed; **the verdict itself is the owner's** and the record is merged
only once she has given it. First use: `trend_momentum`, ending 31 Jan 2027 (reminder and checklist: #1288;
audit 4 P-9, #1272).

Rules for filling it in: every figure names its source (a file at a commit, a query, a page with its date); after
costs; the pot and SPY over the **same sessions**; no figure is rounded in the pot's favour; "not measured" is
written as such, never left blank. No forecast and no promise.

---

# Decision <nn>: the `<rule>` experiment's verdict (<date>)

- **Status:** <taken by the owner on <date>, in <where>> / <draft for the owner>
- **The experiment:** `<rule>`, level <level>, cap <cap>%, from <first session> to <end date>
  (`config/profiles.yaml` `experiment_ends_on`; label "<experiment_label>"). Pre-registration:
  `docs/prereg/<rule>.md` (amendments up to <n>).
- **What it was for:** <from decision 23: e.g. "to measure tracking, fills and stops">.
- **What this review judges:** the owner's choice on #1273 (14 Dec 2026, decision 24 section 8.1): "whether the
  live book tracked its own test and stayed inside its risk lines (drawdown, cash, exposure); SPY stays as a
  comparison, not pass/fail". Sections 2 and 2b decide; section 1's SPY rows are printed, never judged.

## 1. Result (after costs, same sessions; SPY is a comparison, not pass or fail)

| | Value | Source |
|---|---|---|
| Sessions in the run | | |
| Pot total return | | |
| SPY total return, same sessions | | |
| Pot minus SPY, points | | |
| Average invested share / cash share | | |
| Share of the difference explained by cash | | |
| Largest drawdown of the pot, and of SPY | | |
| Distance to the retirement line at the end | | |

## 2. Did it track its test?

| | Value | Tolerance | Source |
|---|---|---|---|
| Mean absolute daily gap, live against replay, pooled window | | | tracking page (#1241), date |
| Gap by cause: unfilled orders / data timing / universe / other | | | |
| Sessions where the target lists differed from the replay's | | | |

## 2b. Did it stay inside its risk lines?

| | Value | Its line | Inside? | Source |
|---|---|---|---|---|
| Largest drawdown of the pot | | the retirement line (27% for `trend_momentum`) | | |
| Cash share: highest, and sessions above the line | | the level's cash line | | |
| Invested share: highest | | the rule's cap | | |
| Largest single name and largest sector | | the level's caps and `HARD_CEILINGS` | | |
| Sessions with a breach, and what the engine did | | none | | |

Each line is the one in force at the run's commit (`config/profiles.yaml`, `risk/gate.py`), named with that commit.

## 3. Fills, stops and operations

| | Value | Source |
|---|---|---|
| Orders sent / filled / part-filled / unfilled | | |
| Mean slippage against the 15:50 judged fill, bp | | |
| Stops triggered; their slippage against the stop price | | |
| Sends missed or late; halts; incidents (with issue numbers) | | |
| Engine releases installed during the run | | |

## 4. What the numbers can and cannot say

Power line (decision 23): <the smallest edge this sample could detect against the edge observed>. With
<N> sessions, a result <inside / outside> the chance interval. One sentence on what is **not** shown.

## 5. The owner's verdict

- [ ] **Continue** to <new end date>, rule and caps unchanged (a new end date in `config/profiles.yaml` through its own story)
- [ ] **Retire**: `enabled: false` through its own story (two keys, a release); the book is closed <how>
- [ ] **Change**: a new rule with its own pre-registration and trial row; this experiment is retired

Owner's words, quoted: "<...>"

## 6. What follows

Stories opened (numbers), and what was decided not to do.
