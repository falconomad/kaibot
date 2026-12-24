# Decision 24: B2, the book test's goal metric, is "beat SPY outright" (the owner, 8 Dec 2026)

- **Status:** **taken by the owner** on 8 Dec 2026 at 09:50 Berlin, in chat with Product (owner's final list, item
  A1; #731, #875, #710, #897). This record writes it into the gate as an amendment of the book test's
  pre-registered marks, before any book run is judged on it.
- **What it changes:** mark B2 of the book test (`config/gate_v3.yaml`, `book.b2_spy`; `gate_v3.b2`), the
  pre-registrations of the two books (`docs/prereg/index_core.md` Amendment 7,
  `docs/prereg/index_core_trend_momentum.md` Amendment 7) and the printed sensitivity's wording
  (`docs/prereg/addenda/gate_v3_bootstrap_blocks.md` Amendment 1). Nothing live: no order, cap, risk limit or
  setting of the engine changes, and nothing here can trade.

## 1. The owner's decision

Owner decision, 8 Dec 2026: "**Stricter: the book must beat the S&P 500 outright** — pass only if the book's total
return over the judged period exceeds SPY's total return over the same period (the "SPY − 2 points at ≤ 0.75×
drawdown" and "SPY + 1 point" routes are replaced)."

## 2. What B2 is now

| | Before (gate v2 mark 2, decisions 16 and 18) | Now (this record) |
|---|---|---|
| The mark | EITHER CAGR ≥ SPY − 2 points with max drawdown ≤ 0.75 × SPY's (`defensive`), OR CAGR ≥ SPY + 1 point with max drawdown ≤ 1.1 × SPY's (`growth`) | The book's **total return** over the judged sessions is **strictly above SPY's total return** over the same sessions (`statistic: total_return_over_spy`, `above_points: 0`). A tie is not a win |
| Drawdown | judged (in both branches) | printed beside the mark, **not judged** |
| The chance test (gate v3.1, decision 18 s.2) | must also hold | **unchanged: must also hold** |
| B3 (B1 and B2 at doubled costs) | B2 as above | B2 as now: the book still beats SPY at 2× costs |

- **Same sessions.** `_cut_book` aligns the book with SPY before any number is computed, so "total return above
  SPY's" over the judged sessions is the same statement as "CAGR above SPY's". Both are printed.
- **SPY is total return**, as before (`final_requires.benchmark: spy_total_return`).
- **What it prints.** `b2` writes `total_return`, `spy_total_return`, `total_return_vs_spy_points` and
  `beats_spy` beside the CAGR and drawdown figures. The bootstrap prints the total-return interval and the share of
  resamples in which the book beats SPY (`bootstrap_share_beating_spy`); the old "share meeting either branch" is
  gone. All of these are printed, never judged.
- **The loader refuses** a `book.b2_spy` that does not say `statistic: total_return_over_spy` with an
  `above_points` of at least 0, so the mark can be tightened by a later decision, never quietly loosened.
- **Gate v2 is not touched.** `config/gate_v2.yaml` mark 2 still judges single rules under gate v2 (decision 15);
  the owner's goal metric is the book test's.

## 3. Is it stricter?

On return, yes: B2 used to accept a book up to 2 points a year **behind** SPY if its drawdown was at most 0.75 ×
SPY's; now the book has to be **ahead** of SPY. On drawdown, the mark no longer judges it: a book that beats SPY with
a deeper drawdown than 1.1 × SPY's would now meet B2's mark, where before it failed. The owner named the total
return alone. B1 (positive in enough years), B3 to B7 and the chance test still apply, and drawdown is printed with
every verdict. (Amended 14 Dec 2026: section 8.3 adds a drawdown ceiling of 1.1 × SPY's to B2; it is judged
since #1247.)

**No published verdict turns.** All six books of the re-score on main (`docs/research/results/gate_v3_rescore.json`,
gate `7c7ac565…`) trail SPY on the research window, by 2.19 to 11.01 CAGR points (index_core at 27%, 80%, 97%;
index_core_trend_momentum at 27%, 80%, 97%). They failed B2 before and fail it now.

## 4. Before any book run is judged on it

No book run has been judged as a pass or a counted result on the owner's metric. The existing runs at 27%, 80%
and 97% stay **fail**, and under decision 23 the existing 97% core run does not count as a pass in any case.
The two books' amendments are committed after their first logged runs, so gate v3.1 prints those verdicts with
"hindsight" (decision 18), as it already did for their Amendments 4 to 6. A pass on this mark can only come from a
run made after this record.

## 5. The trial registry

Unaffected. This record adds no configuration and no trial row, and it re-runs nothing. Re-scoring existing
reports under the new mark is information and logs nothing (`scripts/gate_v3_rescore.py`). The N of each book idea
in B2's chance test is unchanged. The cash convention of book runs (decision 23: T-bills for runs from now on) is
not changed here.

## 6. The table on main

`docs/research/results/gate_v3_rescore.*` is written by the research runner from its own data. It is re-scored under
the new gate by the runner job below, which comes back as the runner's results pull request. Until it lands, the
table on main carries the previous gate's hash, and `tests/unit/test_results_superseded.py` accepts exactly that
hash while this job is queued.

History: this decision first changed the gate from
`7c7ac565dc0e0ee2d064025fcf1a26f586b4490b81d4c817ae70e510169847fe` (re-score job
`gate-v3-1-rescore-b2-a1-2026-12-08`). #1248 (14 Dec 2026) then wrote decision 23's dated idle-cash convention into
`book.cash` (decision 23's implementation record names this decision's hash, `be5a4349…`, as its previous one).
#1247 (15 Dec 2026, section 8.3) then added B2's drawdown ceiling, `book.b2_spy.max_drawdown_vs_spy_max: 1.1`; the
lines below name the gate it replaced and the runner job that re-scores the table under it.

previous config/gate_v3.yaml sha256: `9f4d5957dd34037692d7ca5910e9dcd80428c6b890cf1acfa45de23d66611af2`

re-score job: `gate-v3-rescore-b2-drawdown-1247-2026-12-15`

Decision 33 (24 Dec 2026, S3's second random control) names this record's hash, `10775f80…`, as its previous one.

config/gate_v3.yaml sha256: `467f59c57c201028b09dd3e2928660c0cd3c0bbf5bf0f4931b08d4525b825e9f`

## 7. The owner's other answers of 8 Dec 2026 (recorded on their issues)

| Item | Answer |
|---|---|
| A2, the index core's cap on paper | 27%, as today |
| A3, #990's data corrections | (b) each re-run counts as a new trial; no `DATA_CORRECTIONS` amendment |
| A4, decision 20 (#877) | postponed until after v1: the candidate pool stays "reported in the last five sessions", the SEC variant is deferred, the Alpha Vantage variant is dropped |
| A5, idle cash in the live book | (c) stocks only |
| A6, backups | (b) stay free with the nightly encrypted dump (#889); revisit the paid plan at the cloud move |
| A7, a GitHub account for the agents (#840) | (b) no: one identity; #840's second half is dropped |
| A8, release-tag protection (#834) | the release check (#841) is enough until the January move; #834 closes on its branch half |
| A9, the trading keys (#835) | rotate them and remove them from Vercel in December, right after the owner adds the data keys (B3, B4) |
| A11, the engine's silences (#827) | 1 to 4 Dec and 7 to 8 Dec: the 22:30 Berlin scheduled shutdown; 28 Nov: unknown |
| A12, A13 | the cloud details and the Benzinga terms: January |

## 8. Amendment 1 (the owner, 14 Dec 2026): what the 31 Jan review judges, and B2's drawdown ceiling (#1273)

- **Status:** **taken by the owner** on 14 Dec 2026 at 21:13 Berlin, in chat with Product: options **B + C + D**
  of #1273 (audit 4, findings R-2, S-6, R-8, R-3). Recorded by Product on #1273
  ([comment 7712508709](https://github.com/falconomad/kaibot/issues/1273#issuecomment-7712508709)), which is closed. Sections 1 to 7 above stay as
  written; where they differ from this section, this section applies.
- **Why.** Two auditors found that "beat SPY outright" is a bar the live rule is built not to meet (it holds cash,
  stops buying below the 200-day average and earns 0% on idle cash, S-6), and that at the planned sample a rule
  with a real, decent edge (information ratio 0.5) would pass B2 about 2 times in 100 (R-2). A review judged on it
  would say "fail" whatever the rule did, and so tell the owner little.

### 8.1 The 31 Jan 2027 review (option B)

The review of the `trend_momentum` paper experiment (#1288; decisions 22 row 5 and 23 row 1) judges two questions,
and only these:

1. **Did the live book track its own test?** The live pot against its engine + `SimBroker` replay over the same
   sessions (the weekly tracking page, #874, #1241): the gap and its causes.
2. **Did it stay inside its risk lines?** **Drawdown** (the pot's largest drawdown against its retirement line,
   27%), **cash** (the cash share against the level's line) and **exposure** (invested share, per-name and sector
   caps against the level and `HARD_CEILINGS`).

**SPY stays on every page as a comparison, not as pass or fail.** The pot and SPY over the same sessions, the
difference and the share of it explained by cash are printed in the review (template:
`experiment_verdict_template.md` section 1), but no line of the review passes or fails on them. B2 is **not**
applied to the experiment's live run.

### 8.2 Rules tested after the review name one primary hypothesis (option C, R-3)

Every rule whose first run comes after the 31 Jan 2027 review names, in its pre-registration and before that run,
whether it is its family's **one primary hypothesis** (decision 23 row 3; the `- **Primary hypothesis:**` line of
`docs/prereg/TEMPLATE.md`, read by `prereg.primary_of`, #1242). A primary rule is judged at N = 1 in the chance
test, with Holm across families; every other run of the family stays exploratory and counts in N as today. #1242
built the field and the N = 1 path; what is left is to make the line **required** (a pre-registration of such a
rule without it is refused before the run), in its own backend-quant story (#1475).
The code landed with #1475 (15 Dec 2026): `prereg.require` refuses a rule registered after 31 Jan 2027
(its first commit, or its Date line outside git) without the line, and a second `true` in a family; the rule
builder's frozen pre-registration already says `false`.

### 8.3 B2 gets a drawdown ceiling (option D, R-8)

For any book judged after this record, B2 is: the book's **total return strictly above SPY's** over the same sessions
(section 2, unchanged) **and** the book's **maximum drawdown no deeper than 1.1 × SPY's** over the same sessions.
1.1 is the ceiling the owner's option named ("for example no deeper than 1.1 times SPY's"), the one the old growth
branch used. Section 3's "On drawdown, the mark no longer judges it" no longer holds once the code lands; until
then drawdown stays printed, not judged, and no book run is judged as a pass on B2.
The code landed with #1247 (15 Dec 2026): B2 judges the ceiling, and B3 applies it at doubled costs.

- **The code change** is backend-quant's (#1247): a drawdown field in `book.b2_spy` of `config/gate_v3.yaml`,
  `gate_v3.b2` judging it with a test, and the loader refusing a missing or looser ceiling (above 1.1), so the
  ceiling can be tightened by a later decision, never quietly loosened. It changes the gate's hash, so that pull
  request also updates the hash lines of section 6 (previous hash, current hash, re-score job) and queues the
  runner's re-score, as #1248 did. It needs the two keys, like every gate change.
- **The chance test, B1 and B3 to B7 are unchanged.** B3 (at doubled costs) applies the new B2 as a whole.
- **No published verdict turns.** All six books of the re-score on main already fail B2 on return (section 3).

### 8.4 What this amendment does not do

It changes no code, configuration, limit, rule or live setting, and logs no trial row. The experiment keeps
running to 31 Jan 2027 with its rule and caps unchanged; the review's outcome (continue, retire, change) stays the
owner's (`experiment_verdict_template.md` section 5).
