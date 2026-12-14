# Decision 27: one plan for other users (replaces M6 and decision 13's precondition; consolidates M6, M13, M29)

- **Status:** **Proposed** by Product on 12 Dec 2026 (audit 4, finding P-2, #1260). **The owner accepts or amends
  it in January**, which is when decision 22 row 12 ("read-only viewers or a pot per person, and the data
  licences: decide in January") falls due. Sections 2 and 3 are the owner's to take; section 4 (one milestone, no
  duplicates) is backlog housekeeping that Product does now, because it holds whatever she decides.
- **Supersedes:** the draft precondition of `13_multi_user_launch.md` ("only after the engine passes the M4
  go/no-go bar") and the M6 milestone. Decision 13's list of what other users need stays valid as a checklist.
- **What it changes:** nothing in code, configuration or the live engine. It names the product for invited users,
  states the gates in order, and leaves one milestone for the build work.
- **Related:** decision 26 (what will not be built), decision 25 (strategy builder, which also waits for tenancy),
  #1276 (owner decision: the lawyer), #1261 (Alpaca Connect's conditions on #480 and #479).

## 1. Why one record

Three milestones each described "other users": M6 (draft, 10 stories #84-#93), M13 (#475-#487, the engine audit's
stage 4) and M29 (#895, #896, January). Four M6 stories duplicated M13 tickets. M6 and decision 13 required a
passed M4 bar, which no rule has met: the only live rule failed Gate B and runs as an experiment to 31 Jan 2027.
Meanwhile the January plan already lists invited users. Without one record, a team picks up #478 or #480 in
January because it is the next open story, while nobody has decided what an invited user gets and the legal
question is open.

## 2. What an invited user gets (for the owner)

**Proposal: "a paper lab that shows an experiment honestly", not "an engine that passed".** Two steps, each with its
own gate:

| Step | What the member gets | What it is not |
|---|---|---|
| **A. Viewer** | A private, read-only view of the owner's run: the pot against SPY and cash, the gate's verdicts, the experiment label and end date on every screen. No commands. Named positions only if the lawyer's answer to question 2 allows it (decision 26 row 9); until then aggregate figures only | Not a pot, not advice, not a signal service |
| **B. Own paper pot** | Her own Alpaca **paper** account, connected by Alpaca Connect (OAuth, paper scope), running the same rule as the owner's, labelled "Experiment: failed its test" with its end date | Not real money, not a rule that passed, not a promise |

Both steps: by invitation only, at most about 10 people, free, EU residents only (no US persons), consent and
risk text before the first screen (#91). Real money for anyone but the owner stays excluded (decision 26 rows 8
and 12).

## 3. The precondition, restated (for the owner)

Decision 13's "only after the engine passes the M4 go/no-go bar" is **replaced** by the gates below. The proposal
lifts the passed-gate condition for **paper** steps A and B, because the product named in section 2 is honest about
the failed test, and keeps it, stricter, for anything with money.

| Before this | Needed first |
|---|---|
| Any build work for step A or B starts | This record accepted; the owner's decision on the lawyer (#1276) taken and the opinion commissioned with the five questions of the product note section 9 (#84 records the answer) |
| **Step A, viewer** goes live | #895 (owner's second factor for commands, a licence line per data source, the stray account settled); #896 (what a member sees, with cross-member tests); the experiment label on every member screen |
| **Step B, own paper pot** goes live | The lawyer's written answers to questions 1 and 2; Alpaca's Connect application accepted for paper and its answer on showing derived data on file (#1261); M13's conditions before a second user of any kind: #478 tenancy, #479 worker per account, #477 fencing, #480 OAuth, the order-rate and exposure kill switches fired deliberately; consent and terms (#91); privacy (#90) |
| Charging money | A company; Alpaca's written approval for a commercial app; pricing only if the owner chooses to charge (#93) |
| Real money for anyone but the owner | Out of scope of this record: a rule that passed the gate, a written opinion, a licence or licensed partner, Alpaca live approval, licensed data (decision 26 rows 8 and 12) |

## 4. One milestone, ordered work (Product, now)

- **M13 "Server and multi-user paper" is the one build milestone.** M29 keeps its January items (the cloud dry run
  and #895/#896, which are step A's gate). M6 is closed; nothing in it is deleted.
- **Duplicates closed into M13** (each closed as not planned, with a comment naming its replacement; any acceptance
  line the M13 ticket lacked is carried over in a comment on that ticket):

  | Closed | Kept | Carried over |
  |---|---|---|
  | #86 data separation | #478 tenant column and row-level security | tests include hand-crafted requests; every run, trade, config, report and command row carries the member id |
  | #87 broker connection | #480 Alpaca OAuth, paper, tokens in Vault | no withdrawal rights; disconnect revokes access and stops that member's worker |
  | #88 worker per customer | #479 signals once, worker per account | each worker has its own limits, heartbeat, watchdog and kill switch; one lease per account |
  | #89 hosting | #475 Linux server build (and M29's cloud items) | cost estimate per N members; any paid service approved by the owner first |

- **Moved, not closed:** #84 (regulatory position) to M29, first in order; #85 accounts and roles, #90 privacy,
  #91 terms and consent, #92 admin view, #93 pricing (optional) to M13.
- **Order of work:** (1) #84 with the owner's #1276; (2) #895, then #896 (step A); (3) M13 in this order: #477
  fencing, #478 tenancy, #85 accounts and roles, #480 OAuth, #479 worker per account, #91 consent, #90 privacy, #92
  admin view, #476 phone alerts, #487 large-transaction approval; #93 only if the owner chooses to charge. #475 runs
  with the cloud move, independently.
- **No M13 story for step B starts** before the step's gates in section 3 except as design notes; #478 and #477 may
  start once this record is accepted, because they also protect the single owner.

## 5. Open for the owner when accepting

1. Step A only, or A then B? (Proposal: A in February if #895/#896 are done; B not before the lawyer's answers.)
2. Named positions on the viewer screen: off until the lawyer answers (proposal), or aggregate only for good.
3. The number of invited members (proposal: at most 10) and EU-only.
4. Confirm that the passed-gate precondition is lifted for paper and kept for money (section 3).

## References

Audit 4 combined report sections 5-7; product note `audit4/P_product_benchmark.md` P-2, P-3, P-4, sections 7.2, 9,
10; decisions 13, 22 (row 12), 25, 26; issues #84-#93, #475-#480, #487, #895, #896, #1260, #1261, #1276.
