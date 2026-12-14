# DRAFT, not in force: Amendment 32 to `trend_momentum` (audit 4 area S: #1207 S-3, #1208 S-4, #1265 S-7 to S-9)

- **Status:** draft for Product and the owner (lane engine2b, 12 Dec 2026). Nothing in this file is in force. The
  code it names is merged **switched off**: no live or research builder sets `book_gap_pct`, `max_adv_pct` or
  `atr_floor_pct`, so no decision, target, share count or order changes, and the bit-identity test of the momentum
  rules passes unchanged. When Product accepts an item, it is copied into `docs/prereg/trend_momentum.md` as
  Amendment 32 (with the date, before its first run), the replay below is run and logged as a trial, and only then
  is the switch set.
- **Evidence:** `audit4/S_strategy_risk.md` (S-3, S-4, S-7, S-8, S-9); the audit's crash probe (synthetic stocks,
  real index paths, the rule's own code).

## 0. What the pre-registration says today (no change)

1. **No stop between decisions.** Section 2: "No fixed stop, no maximum holding period"; choice 7: exits are checked
   on the decision day only (weekly). A one-day crash is taken in full.
2. **The book's end line** (decision 15 section 11, "option A, as tested"; decision 17; Amendments 21 and 30): the
   book is sold at market when its drawdown from its peak reaches 13 / 21 / 27% (Careful / Balanced / Hunter), on
   two checks at least a minute apart, and the rule is retired until the stakeholder sets `KAIBOT_REENABLE`.
   It is a **trigger**: it says when the sale starts, not how much the book can lose. In the audit's 1987-style probe
   the book lost 23.8% in one day and 32.6% from its peak, 5.6 points past the 27% line.
3. **The 15% lock-out.** Section 2, "Not buyable" and "Sells": a stock with a one-day close-to-close move above 15%
   in the last 90 returns is not buyable, and a holding with such a move is sold at the next decision. After a
   market-wide crash day that is most of the universe, for up to 90 sessions (about 18 weeks), and with the market
   filter off too the book sits in cash through the rebound. **This is the rule as pre-registered.** It is not
   changed here. Since this lane the target list reports it (`features["not_buyable"]`, with
   `clears_in_sessions` per name, and `clears_in_sessions` on the "gap" sell reading), reporting only.
4. **The gap scenario** (Amendments 3 and 4; `BookLimits.max_gap_loss_pct` 15%): each overnight name opens
   max(10%, 3 x ATR20) lower, **each alone**. For this rule (k = 0.1%, at most 30 names, 97% invested) it is at most
   30 x 3 x 0.1% = 9% (ATR term) or 97% x 10% = 9.7% (floor): **it can never reach 15%, so it never cuts anything**.
   It understates a one-day crash about 2.4 times (9.7% against 23.8%).

## 1. Item A (S-4, #1208): a book gap scenario that can bind. Owner's choice of the cap

- **The scenario** (`risk/gate.book_gap_loss`, merged, pure, property-tested): the index opens
  `BOOK_GAP_INDEX_PCT` = **20.5%** lower (the S&P 500 on 19 Oct 1987) and every overnight name falls its beta times
  that, beta floored at **1** (never "this name falls less than the index"), at most its whole value.
- **The guard** (`PortfolioBuilder(book_gap_pct=...)`, merged, off): an outer guard of the ranked fill. While the
  finished book's scenario loss is above the cap, the last-ranked purchase is cut by the shares that clear it
  (worst first, `guard:book_gap`). It never forces a sale; it only stops the book growing past the cap.
- **It only tightens**: it can only make purchases smaller. But it binds for this rule, so it **changes the
  pre-registered sizing** (the ranked fill's outer guards are asserted empty for a run that claims the
  pre-registered sizing): an amendment, a replay and a trial are needed.
- **What the cap means** (most of equity invested overnight = cap / (20.5% x beta), never above the 97% the rule
  invests anyway):

  | Cap (% of equity in a 1987 day) | beta 1.0 | beta 1.16 (the probe's book) | beta 1.3 |
  |---|---|---|---|
  | 15% (the current number) | 73% | 63% | 56% |
  | 20% | 97% (does not bind) | 84% | 75% |
  | 27% (the end line) | 97% (never) | 97% (never) | 97% (never) |

  Product's recommendation to put to the owner: **20%**, which binds only when the book's beta is above 1 (it keeps
  a 1987 day inside the 27% end line before the sale starts), or **15%**, which keeps today's number but now means
  what it says and costs about a quarter of the exposure. Either is the owner's choice: it lowers the expected
  return of a book whose bar (decision 24) is already hard to meet (S-6).
- **What is still missing before it can run:** a point-in-time beta per name (`Instrument.beta`): the OLS beta of
  the stock's daily returns on SPY's over the last 250 sessions, from bars up to the previous close, at least 200
  returns (else the floor, 1). It is a feature (`features/`), tests first, then the wiring in
  `engine/daily.builder_sizing` (research and live share it).
- **Replay and trial:** the base configuration (Amendment 4's), engine + SimBroker, research window 2017-05-01 to
  2024-12-31, with the chosen cap; **n_trials 1** (a new limit on a counted configuration); 2x costs reported,
  counted 0. **Expectation, before the run:** lower exposure in high-beta stretches (2018 Q4, 2020 Q1, 2022);
  CAGR lower by a fraction of a point a year at 20%, by about 1 to 2 points at 15%; max drawdown similar or
  slightly shallower (the probe's 2020 path never came near 27%).
- **Until then (done in this lane):** the per-name scenario is no longer called protection: `risk/gate.py` and
  `config/profiles.yaml` say it cannot bind for this rule. The dashboard's wording is a hand-off to frontend.

## 2. Item B (S-9, #1265): a floor on the ATR

- A near-zero ATR (a stock pinned by a deal) sizes to the full per-name cap (20% at Hunter). Proposal: an ATR(20)
  below **0.5% of the price** is sized as 0.5% of the price (`PortfolioBuilder(atr_floor_pct=0.5)`, merged, off).
  At k = 0.1% that is at most 20% of equity, so it only bites where the cap already decides; it only tightens.
- It changes the sizing formula (section 2, "Position size"), so it is an amendment. **Replay:** same as item A,
  **n_trials 1**. **Expectation:** no measurable change (such names are rare in the entry band; the 15% rule
  usually bars a deal stock first); the replay shows how many sizes it touched.
- **Done now without an amendment:** a size the per-name cap decided is labelled `name_cap`, not `vol` (labels
  only; no share count changes).

## 3. Item C (S-8, #1265): a participation cap per order. No amendment needed, wiring only

- `PortfolioBuilder(max_adv_pct=1.0)` (merged, off): one purchase at most **1%** of the name's 20-session average
  dollar volume; a name without a known ADV buys nothing while it is on; a sale is never cut.
- It **cannot bind** for this rule below **$2.5M** of equity (the universe needs ADV >= $50M; 1% = $500,000; the
  largest order is the 20% name cap). No research run ($100,000 start) and no live pot ($95,000) changes, so, like
  `pass_cap` (E-9), it is an engineering limit, not a rule change: **no trial**. Proposed for the release after
  16 Dec: the `adv20` of each instrument in `engine/daily.builder_sizing` and a `participation.max_adv_pct: 1` key
  in `config/profiles.yaml` read by `risk/profiles.py`, tests first. Order count and notional per pass are already
  capped by E-9 (`multi_day.pass_cap`, #1301 in #1387).

## 4. Item D (S-7, #1265): whole shares. Report and proposal

- Choice 10 of section 2 skips a size below one share, and section 2 says "whole shares". At $95,000, k x equity is
  $95 of ATR budget: a stock with ATR(20) above $95 is never bought, and one between $47.50 and $95 gets one share
  for a target of up to 1.98 shares (LLY is held at one share, $1,375). It grows as the pot shrinks and as the full
  S&P 500 list brings more high-priced names. This is a **known deviation by pre-registration**, not drift.
- **Rule-consistent treatment without an amendment:** none; flooring is what the rule says. What this lane did:
  the skip is labelled (`unaffordable`, "the size is below one share") and nothing else.
- **Proposal (a later amendment, owner's choice):** fractional quantities to 0.001 share, in research and live
  alike (one core), as Alpaca paper DAY market orders (supported for fractional shares; the near-close send is
  already DAY market). Research needs the same fractional arithmetic in SimBroker, then a replay (**n_trials 1**).
  Expectation: a slightly fuller book (more names bought at the end of the ranked fill) and a smaller cash residue;
  no change in kind. Not for v1.

## 5. Item E (S-3, #1207): a daily de-risk step is a NEW pre-registration, not a patch

- The audit's proposal (for example halve the book when it loses more than x% in a day, or when the index gaps
  y%) changes what the rule is. It is filed as a proposal for a new pre-registered variant
  (`docs/prereg/trend_momentum_derisk.md`, to be written with its own neighbours, pass marks and trials), judged
  by Gate B like any rule. It is not proposed as an amendment to this rule.

## 6. What the owner reads meanwhile (done in this lane, no rule change)

- The end line: the engine's halt reason and the `multi_day_book_ended` event now say how far the fall went past
  the line (`past_line_pct`) and that "the line is when the sale starts, not the most the book can lose".
- The lock-out: `not_buyable` with `clears_in_sessions` per name in the target list.
- Hand-off to frontend (apps/web): `lib/stopfacts.ts` `endLine` ("if it falls 27% from its peak, kaibo sells all
  of it") should add that a one-day fall can go past the line; `lib/eventNames.ts` is generated from
  `engine/event_names.py` (unchanged here); the Results/Rule pages should not show the 15% gap scenario as a
  protection.
