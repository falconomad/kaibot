# Decision 25: the strategy builder is "rule cards with a test budget"

- **Status:** **Proposed** by Product on 12 Dec 2026 (audit 4, finding P-5, #1262). **The owner accepts or amends
  it.** It must be accepted before any builder design or UI work starts; no story for the builder is written until
  then.
- **Source:** the product note `audit4/P_product_benchmark.md` section 8 (8.1 the best designs on the market, 8.2
  their failure modes, 8.3 the recommended design), audit 4's combined report section 5 "The strategy builder".
- **What it changes:** nothing today. No code, configuration, limit, rule or gate mark changes. It fixes the shape
  of a feature that does not exist yet, so that the feature cannot be built in a way that breaks the gate.
- **When the builder is built:** not before a book has passed the book test on paper (otherwise it is "a machine
  for failing honestly"), and not before tenancy (decision 27, #1260; #478), because trials are counted per user.
  Audit 4's roadmap places it in stage D (June to September 2027), paper only.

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
6. **Promotion.** Paper only. A rule goes on a user's paper pot only if it passed the sleeve test inside a book that
   passed the book test; otherwise only as a labelled **experiment** with an end date and a retirement drawdown,
   the mechanism `trend_momentum` uses today. Earned autonomy: the first four rebalances of a new rule run in "show
   me, I confirm" mode.
7. **Natural language second, and only as a drafter.** An LLM may turn a sentence into a **draft of the five
   fields** as a typed contract (`agents/contracts.py` style), or answer "that needs a feature we do not have".
   The user edits and saves; step 2 then applies. The grammar has no field for price, size, stop or exit, so the
   LLM cannot emit one; its draft is schema-validated and its use is logged in the pre-registration.
8. **One code path.** A saved rule compiles to the same `Strategy` interface (`src/kaibot/strategies/base.py`)
   that the engine and `SimBroker` already run. No second simulator, no builder-only backtester.

## 3. What is ruled out

Free code (decision 26 row 6), a drag-and-drop canvas without a grammar, unlimited or uncounted backtests,
parameter sweeps, an "optimise" button, ranking variants by return, a rule card with a sizing or stop field, an LLM
that produces a finished strategy, a marketplace or sharing of rules with others (decision 26 row 2).

## 4. Done when (for the later build, stage D)

- A rule built in the UI produces the same decisions in `SimBroker` and on paper (replay equal).
- Every run has a `trial` row; the budget is enforced server-side, not only in the UI.
- The hold-out is unreachable from the builder (a test proves it).
- A rule that fails cannot be switched on except as a labelled, dated experiment.

## 5. Effort and dependencies (from the product note)

Grammar, compiler and pre-registration generation: L. Test budget, per-user trial accounting and the result page:
L. Natural-language draft: M, last. Depends on: tenancy (trials per user), the corrected data store, the gate's
per-family rule (decision 23), and a book that passed on paper.

## 6. Open for the owner when accepting

- The monthly test budget per user (proposal: 3).
- Whether "show me, I confirm" for the first four rebalances stays (it is also the shape of BaFin's exclusion for
  per-decision approval; the lawyer's answer, #1276, may make it permanent for other users).

## References

Product note `audit4/P_product_benchmark.md` sections 8.1-8.3, 9; audit 4 combined report sections 5 and 7;
decisions 15, 16, 18, 21, 23, 26; issues #1262, #1263, #1260, #1276, #478.
