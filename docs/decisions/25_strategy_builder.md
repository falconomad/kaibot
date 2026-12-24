# Decision 25: the strategy builder is "rule cards with a test budget"

- **Status:** **Accepted as written** by the owner on 12 Dec 2026, 20:28 Berlin, in chat with Product (proposed by
  Product the same day; audit 4, finding P-5, #1262). The owner's three answers:
  1. Decision 25 is accepted as written.
  2. The test budget is **3 tests a month per user** (section 2 point 3; section 6's first open point is closed).
  3. Building starts now, in parallel: the dashboard and storage parts at once; anything touching the engine
     (`src/kaibot/engine/`, `risk/`, `broker/`, the order path, `SimBroker` test runs) starts only after the release
     of Wed 16 Dec 2026 (an engine freeze until then). This replaces the precondition below for **building**.
- **Source:** the product note `audit4/P_product_benchmark.md` section 8 (8.1 the best designs on the market, 8.2
  their failure modes, 8.3 the recommended design), audit 4's combined report section 5 "The strategy builder".
- **What it changed when proposed:** nothing. No code, configuration, limit, rule or gate mark changes. It fixes the shape
  of a feature that does not exist yet, so that the feature cannot be built in a way that breaks the gate.
- **When the builder is built (amended by the owner, 12 Dec 2026):** now, paper only. The original precondition
  ("not before a book has passed the book test on paper, and not before tenancy") no longer holds back the build.
  What still holds: rules run on paper only, never with real money; a rule may run on a paper pot as a **labelled
  paper experiment** (an end date and a retirement drawdown, section 2 point 6) only after it has passed its own test;
  every result is labelled honestly (a test result is a test result, an experiment is an experiment, nothing reads as
  a pass that is not one). Until tenancy (decision 27, #1260; #478) exists, the budget and trial count are kept per
  signed-in user (`auth.uid()`), which today is the owner only. Original text, for the record: "not before a book has
  passed the book test on paper (otherwise it is 'a machine for failing honestly'), and not before tenancy (decision
  27, #1260; #478), because trials are counted per user. Audit 4's roadmap places it in stage D (June to September
  2027), paper only."
- **Only a rule that passed may run as a paper experiment (the owner, 14 Dec 2026, 21:13 Berlin, in chat with
  Product).** The record used to carry two versions: the line above ("only after it has passed its own test") and
  section 2 point 6 and section 4, which let a rule that did not pass run as a labelled, dated experiment. The owner
  chose the stricter one. Sections 2 and 4 now say so; the server refuses the start of an experiment for any rule
  whose test did not pass (#1474).

- **Product note for the owner, 17 Dec 2026: what "passed" means for a rule test (verdict rules 2; audit 6, #1565,
  #1571).** Until now a rule test said "passed" when three of the gate's marks held (S1 after costs, S2 at doubled
  costs, S4 luck after this user's tests). That let three things through that the programme's own rules may not
  pass with: a hand-picked list (a list of today's winners beats SPY over 2017-2024 by construction), a first test
  judged at N = 1 with no random control, and a run against SPY's price alone with fills at the closing print. Under
  section 2 point 6 such a "pass" was enough to start a paper experiment. From now on, a rule test uses the same
  full gate as the programme's rules wherever it applies:
  1. **S1 and S2** as before.
  2. **S3, the random control:** random portfolios that hold the same number of stocks on the same days, drawn
     from the same S&P 500 filter (500 runs for a user's first rule, 2,000 once the user has two or more, as for
     every family), corrected inside the user's family and across all the programme's families.
  3. **S4, luck after every test:** the count of this user's tests comes from the registry file **and** its
     database copy, with the committed floor of #1441 (lost rows count against every new result). If the database
     copy cannot be read, the count is unknown and the test cannot pass.
  4. **S5, the S&P 500 as it was on each day.** A **hand-picked list is exploratory only**: it is picked today,
     with hindsight, so its test reports what it showed ("ahead of SPY by X% a year") but can never say "passed",
     and it can never start a paper experiment.
  5. **The run's own requirements** (`sleeve.final_requires`): SPY with its dividends, orders filled at the 15:50
     price the paper account gets, cost model v2. If any is missing the test says which and cannot pass.
  6. S6 (declared neighbours) stays the full sleeve test's: a rule card declares none.
  The verdict is still "passed" or "did not pass"; every reason a test cannot pass is listed on the result in words,
  and the server refuses a "passed" that does not meet all of the above (migration 0087). A "passed" stored under
  the earlier rules no longer starts a paper experiment. **Unchanged:** the budget (3 tests a month per user,
  counted at freeze), the design window and hold-out, "only a rule that passed may run as a paper experiment". The
  honest consequence: passing is now as hard for a user's rule as for the programme's own, so most first rules will
  not pass. Nothing here needs the owner's answer to take effect, but the owner may overrule it.

## 1. The problem it solves

Every builder on the market invites unlimited re-testing: Composer offers unlimited free backtests and an AI that
returns a back-tested strategy in under a minute; Streak allows 1,000+ backtests a day; none counts attempts.
QuantConnect's own verdict on picking winners from many candidates is "strong overfitting". In Kaibot each applied
configuration is a `trial` row and the gate corrects for every idea tried (decisions 16, 18, 21). A builder that
lets a user run 200 variants either makes the gate unpassable for everyone or, if its runs are not counted, makes
the gate meaningless. The builder has to be designed around the count, not added on top of it.

## 2. The decision

Kept from today, without exception: no LLM sets price, size, stop or exit; a pre-registration exists before the
first run; every run is a trial; settings only tighten; one engine for test and live (decision 15).

1. **A constrained grammar, not code and not a free canvas.** A rule is five fields:
   - **universe**: the S&P 500, or a list whose every name passes the ticker check (`kb_check_ticker`);
   - **signal**: one or two features from a **whitelist** of point-in-time features the store already serves
     (for example 12-1 momentum, distance from the 200-day average, the 52-week high, volatility);
   - **selection**: top N or a band, with separate enter and stay lines;
   - **cadence**: weekly or monthly, with a tranche day;
   - **market filter**: none, or the index trend filter.

   **Sizing, caps, stops and exits are not fields.** They come from the level and `risk/gate.py`, as today.
2. **Saving writes the pre-registration.** The form generates `docs/prereg/<user>/<rule>.md` (or its database
   equivalent) from `docs/prereg/TEMPLATE.md`: hypothesis, the one primary metric, the declared neighbours. It is
   frozen with a hash before any test can run. Editing a rule after a run creates a new rule and a new trial.
3. **A test budget, shown.** Each user gets a small number of test runs a month (proposal: 3; the number is the
   owner's to set). Every run writes a `trial` row, per user and in the programme's count. The result page prints
   the count and its consequence, for example: "This is idea 4 of yours and 31 of the programme; the pass mark for
   luck is now X" (decision 16's correction, per user family under decision 23's "one primary hypothesis per
   family").
4. **Design window only.** The builder never sees the frozen hold-out. One final check per rule, on request, once.
5. **Results in the gate's language.** After costs and at doubled costs, against SPY at the rule's own exposure,
   the chance interval and the power line ("this test could detect an edge of N points; yours shows M"). No equity
   curve without the benchmark, no "optimise", no sorting of variants by return (decision 26 row 3).
6. **Promotion.** Paper only. A rule runs on a paper pot only as a labelled **paper experiment** with an end date
   and a retirement drawdown (the mechanism `trend_momentum` uses today), and **only if it passed its own test**
   (owner, 14 Dec 2026). A rule whose test did not pass, or has no result, cannot run on paper at all; it can be
   kept, read, copied into a new rule (a new test) or retired. Earned autonomy: the first four rebalances of a new rule run in "show
   me, I confirm" mode.
7. **Natural language second, and only as a drafter.** An LLM may turn a sentence into a **draft of the five
   fields** as a typed contract (`agents/contracts.py` style), or answer "that needs a feature we do not have".
   The user edits and saves; step 2 then applies. The grammar has no field for price, size, stop or exit, so the
   LLM cannot emit one; its draft is schema-validated and its use is logged in the pre-registration.
8. **One code path.** A saved rule compiles to the same `Strategy` interface (`src/kaibot/strategies/base.py`)
   that the engine and `SimBroker` already run. No second simulator, no builder-only backtester.

> **Amended 23 Dec 2026 (the owner: one single builder).** Rule cards and the Custom profile become one builder, and a
> rule built in Custom follows decision 31, not point 6: on paper it may start and keep running untested or after a
> failed test, labelled so. No test is skipped silently and nothing here touches real money. Point 6 still holds for a
> rule card run outside Custom. Details: decision 31's Amendment "one builder" and `docs/prereg/addenda/own_rule.md`.

## 3. What is ruled out

Free code (decision 26 row 6), a drag-and-drop canvas without a grammar, unlimited or uncounted backtests,
parameter sweeps, an "optimise" button, ranking variants by return, a rule card with a sizing or stop field, an LLM
that produces a finished strategy, a marketplace or sharing of rules with others (decision 26 row 2).

## 4. Done when (for the later build, stage D)

- A rule built in the UI produces the same decisions in `SimBroker` and on paper (replay equal).
- Every run has a `trial` row; the budget is enforced server-side, not only in the UI.
- The hold-out is unreachable from the builder (a test proves it).
- A rule whose test did not pass cannot be switched on at all: the start of a paper experiment (R7) is refused by
  the server, not only hidden in the UI, and a test proves it (#1474).

## 5. Effort and dependencies (from the product note)

Grammar, compiler and pre-registration generation: L. Test budget, per-user trial accounting and the result page:
L. Natural-language draft: M, last. Depends on: tenancy (trials per user), the corrected data store, the gate's
per-family rule (decision 23), and a book that passed on paper.

## 6. Settled by the owner on 12 Dec 2026

- The monthly test budget per user: **3** (counted by frozen-and-submitted tests in a calendar month, never by
  drafts; enforced on the server).
- "Show me, I confirm" for the first four rebalances: not asked separately; it stays because the decision was
  accepted as written. The lawyer's answer (#1276) may still make it permanent for other users.
- Paper experiments (14 Dec 2026): only a rule that **passed** its test may start one (section 2 point 6).
- Build order: dashboard and storage first (from 12 Dec 2026); the engine side (the runner that turns a queued test
  into a `SimBroker` run through the one decision core, and the compile into `Strategy`) after the 16 Dec release.

## 7. Product note, 17 Dec 2026: "What this rule would pick today" (#1619)

The owner approved it on 17 Dec 2026 (card; her comment on #1619): **stocks only, from the last close, no returns or
past performance of any kind; it costs no test and logs no trial**. What it is and why it fits this decision:

- **What the user sees.** While building a rule, the stocks it would rank highest at the last close, best first
  (symbol, name, rank; at most its "top N"), how many stocks it could rank, and, when the market filter is chosen,
  whether it would be buying or staying out at that close. Nothing else: no return, no price path, no signal or
  score value, no chart, no count of past hits. Server: `public.kb_rule_preview(p_rule)` (migration 0086), owner
  only, 60 a day; the draft is checked exactly as `kb_rule_save` checks it (no field for price, size, stop or exit).
- **Why it is not a test (point 3) and logs no trial.** A trial row records a result about a rule's performance.
  The preview computes none: one cross-section of today's ranks, the same the live engine sees each evening. So it
  writes no `trial`, no `rule_test_request`, no rule, and does not touch the 3-a-month budget.
- **Why it keeps the hold-out (point 4).** The hold-out guards runs whose result is a rule's performance on held-back
  sessions. The preview has no window and no forward return; it reads only the last close through the live engine's
  point-in-time loader (`python -m kaibot.evaluation.rule_preview`, the Mac's evening job, which publishes each
  stock's place in each signal's order, never a value). It is not a backtest before the freeze (point 5's "no
  sorting of variants by return" stands: nothing here is sorted by a return).
- **What it cannot stop.** A user who writes down today's picks and watches their prices later learns what any
  market screen tells them. That is forward data, outside the hold-out's guard, and the pre-registration already says
  `design_saw_holdout: unknown` for that reason.

## References

Product note `audit4/P_product_benchmark.md` sections 8.1-8.3, 9; audit 4 combined report sections 5 and 7;
decisions 15, 16, 18, 21, 23, 26; issues #1262, #1263, #1260, #1276, #478.
