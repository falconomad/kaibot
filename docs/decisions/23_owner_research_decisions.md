# Decision 23: the owner's research decisions of 4 Dec 2026 (what the experiment is for, when it ends, "proven", the judged fill, the cash convention)

- **Numbering:** written as a second "decision 22" in the same hour as `22_owner_decisions_4_dec.md` (#1019), renumbered 23. Decision 22 is the full record of the owner's answers of 4 Dec to #731 and #897; this record is the research part of them, written into the configuration and the gate's printing (#875).
- **Status:** decided by the owner on 4 Dec 2026, in chat with Product. Product recorded the decisions on #897
  ([comment 7416603343](https://github.com/falconomad/kaibot/issues/897#issuecomment-7416603343)), and this record
  writes them into the repository (M26 ticket 12.6, #875; third engine audit S-3, S-5, S-13). It changes no mark,
  level, threshold or window of gate v3.1. `config/gate_v3.yaml` and its sha256 do not change.
- **What it closes:** the open rows of #731 and #875, apart from those listed under "Still open" below.

## The decisions

| # | Question (#875, #897) | The owner's answer | Where it shows |
|---|---|---|---|
| 1 | What the `trend_momentum` paper experiment is for, and when it ends (S-3) | It **keeps running until 31 Jan 2027**, then the owner reviews it. Rule and caps are unchanged (Hunter 100%, the 27% retirement trigger). | `config/profiles.yaml` `multi_day.rules.trend_momentum`: `experiment_label` and `experiment_ends_on: 2027-01-31` (read by `risk/profiles.load_multi_day_rules`; a record only, the engine does not stop the rule on that day). The weekly tracking page (#874) is how the experiment is measured. |
| 2 | The candidate book on paper (S-3) | The 97% index core is **not on paper yet**. It waits for the re-run on corrected data. | Nothing changes in the configuration: no index-core book is live, and the live cap stays 27%. |
| 3 | What "proven" means (S-5) | **One main pre-registered hypothesis per family.** | Option (c) of #875: each family names one primary hypothesis in its pre-registration before its run. That hypothesis is judged at N = 1, with Holm across families. Every other run of the family stays exploratory and counts in N as today. Every verdict now prints its power line (below), so a fail says how little it can prove. |
| 4 | The judged fill (S-8, decision 19) | **The 15:50 fill.** | Decision 19, option B. Gate v3.1's `final_requires` already names `at_1550` (#876). A run without it reads `provisional` and cannot pass. Live orders do not change. |
| 5 | The cash convention of the book test (S-13) | **The T-bill rate**, for runs from now on. | See "The cash convention" below. |

### The cash convention: T-bills from now on, and the existing run does not count as a pass

The 97% core misses B2's defensive branch by 0.19 points with idle cash at 0% and meets it with T-bills (third
audit, S-13). The owner chose T-bills knowing this. So **the existing core run does not count as a pass**: it was
judged before the convention was set, and the convention would turn it into one after the fact. The T-bill
convention applies to book runs made after this record, and the pass that counts is the one judged on the hold-out.

The research window's table (`docs/research/results/gate_v3_rescore.md`) keeps scoring books with idle cash at 0%, as
judged so far, and keeps the T-bill view in its JSON. Changing what that table judges is a gate change (decision 16
section 13) and is not made here.

### The power line on every verdict (#875 done-when)

Every sleeve and book verdict now prints how often its deflated-Sharpe test would pass a rule with real skill: a
true information ratio (sleeves, S4) or a true Sharpe gain over SPY (books, B2's chance test) of 0.5 a year, with
the verdict's own N, hurdle and sampling error. The figure comes from `mtm.dsr_power`, and the reference value is
`mtm.POWER_IR`. It is printed in `render_sleeve`, `render_book` and the re-score's "Power of each verdict" table. It
is printed, never judged.

## Still open (not decided on 4 Dec)

- **B2's goal metric** (#875 item 4, #710): **answered on 8 Dec 2026**: the book must beat SPY outright (its
  total return over the judged period above SPY's). Decision 24 (`24_b2_beat_spy.md`) writes it into the gate.
- **Decision 20's amendment** (#877): **answered on 8 Dec 2026**: postponed until after v1 (pool "reported in the
  last five sessions", SEC variant deferred, Alpha Vantage variant dropped; decision 24 section 7).
- **The data-correction question of #990** (#897, [comment 7408286158](https://github.com/falconomad/kaibot/issues/897#issuecomment-7408286158)):
  should the renamed and delisted names' full histories go into `momentum_core.DATA_CORRECTIONS`? **Answered on
  8 Dec 2026: (b), no amendment**: a re-run of an already-counted configuration on the corrected loader
  counts as a **new trial** in the registry (decision 21, rule 5).

## What this record does not do

It does not open the hold-out, change a mark or a cap, put a new book on paper, or stop the experiment
automatically on 31 Jan 2027.

## Implementation record: the cash convention in the config (#1248, audit 4 R-9, 12 Dec 2026)

No new decision; row 5 above, written where the gate reads it. `config/gate_v3.yaml` `book.cash` was the plain
`zero`, while the re-score page's header said "Treasury bills on both sides" above a books table judged at 0%. It
now holds one dated convention: `judged: zero` (B1 to B3 on the research window, unchanged, as this record's
section on the cash convention says), `reported: tbill` (the view printed beside it), `decided: tbill` from
`decided_from: 2026-12-04` (book runs made from this record on, judged on the hold-out). `GateV3.book_cash(run_at)`
reads it, and the re-score prints the idle cash on every sleeve and book row. Nothing judged changes.

`docs/research/results/gate_v3_rescore.*` is re-scored under the new gate hash by the runner job below; until it
lands, `tests/unit/test_results_superseded.py` accepts the previous hash while the job is queued.

previous config/gate_v3.yaml sha256: `be5a43495e7c61f6c9361de804f017bfe57d78282149454d7e43863c3e44b013`

re-score job: `gate-v3-rescore-cash-1248-2026-12-12`

The hash below is the file's current one: #1247 (15 Dec 2026) later added B2's drawdown ceiling (decision 24
section 8.3), and decision 24 section 6 names this record's hash, `9f4d5957…`, as its previous one. A re-score run on
main scores under the current gate, so the job above brings the table onto it as well.

Decision 33 (24 Dec 2026) then added S3's second random control.

config/gate_v3.yaml sha256: `e6944d92684c328e348fee75188eb0ba713e2ecdccaa148d35ebcd93b268784b`
