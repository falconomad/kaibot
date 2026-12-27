# Rule page (R1) and Change level sheet (R2)

Issue #1338 (UI-23, audit 5), part of epic #1337 (UI-22).

> **Proposal, waits for the owner's acceptance of #1337.** Nothing here is built until the owner accepts the epic's
> stage 1 through Product. Stage 2 (the rule builder, #1341 and #1342) waits for decision 25 and is not designed here.

Sources: audit 5 report section 6.7 (R1, R2, "Key labels"), 6.1 and 5.7; screenshots `d_strategy`, `p_strategy`,
`p_gate`, `d_settings`, `p_start_2`; `docs/prereg/trend_momentum.md` (section 2, Amendment 4, Amendment 26);
`config/profiles.yaml` (`multi_day`); `apps/web/src/pages/Controls.tsx` (the level select, command `set_level`).
Words: [`content_guide.md`](content_guide.md). Navigation: [`page_map_v5.md`](page_map_v5.md) (address `/rule`).
Charts: [`charts_v1.md`](charts_v1.md). Figures in the wireframes (amounts, dates, "1 of 14 ideas") are illustrations,
not data.

## 1. The job

"What does kaibo follow, how good is it, what happens next, and what can I change?" Today the answer is spread over
Strategy (which controls retired rules), Go / no-go (tags), Run & settings (the level drop-down) and How kaibo decides.
The Rule page puts it on one page, **read-only except for the level**.

## 2. R1: the Rule page

### 2.1 Blocks

| # | Block | Content | Data source | Missing |
|---|---|---|---|---|
| 1 | **The rule card** | name, experiment tag, five lines, two links | the five lines are fixed text from the pre-registration (2.2); the tag from `lib/experiment.ts` | Backend to confirm the five sentences (hand-off) |
| 2 | **What you can change** | the level with what it means in dollars; the below-peak bar; "Change level" | `kb_runs` (level), `kb_overview` / `run` (scheduled change, `levelPlan`), pot from `kb_book.mtm.equity`; limits from the level (H2 in #1349) | the limits as data (#1349 H2) |
| 3 | **What kaibo decides, not you** | locked rows: how much of each stock, when to sell, the order type and time, the sector limit | fixed text | — |
| 4 | **What happens next** | next decision and next orders with both clocks; later, the draft plan | `lib/nextaction.ts`; `kb_multiday_plan` | — |
| 5 | **Evidence** | the ten-year test verdict in words with its date; why it runs anyway; on paper so far; ideas tested; the review date | `kb_gate_report` (verdict, date); `kb_overview.daily` / `kb_equity_series` (paper record); experiment end date `experiment_ends_on` | ideas-tested count (#1246 mirrors the registry); the verdict as plain fields (hand-off) |
| 6 | **Other rules tested** | a closed row listing the other rules with one-word verdicts; opens to Go / no-go's per-rule content rewritten in plain words | `kb_gate_report` | — |
| 7 | **How kaibo decides** | link row to Help (`/how`) | — | — |
| 8 | **Retired day-rule settings** | one closed row "Retired day-rule settings (do not affect trading)" → Strategy, Fine-tune, My lists; or absent (owner's choice on #1320) | as today | — |

### 2.2 The five lines (draft from the pre-registration; Backend confirms before build)

| Line | Text | From |
|---|---|---|
| **Picks from** | the S&P 500 stocks that cost at least $5 and trade at least $50 million a day | prereg 2, "Not buyable"; `live_universe: full_index` |
| **Looks for** | the strongest and steadiest rises over the last 90 trading days (about four months) | prereg 2, "Score" |
| **Holds** | up to 30 stocks, bought from the top fifth of the list. It sells a stock when it leaves the top fifth, closes below its 100-day average, or has moved more than 15% in one day | prereg 2, "Buys", "Sells", choice 4 |
| **Decides** | once a week, after Tuesday's close. Orders go out on Wednesday near the close: 21:50 (15:50 ET) | prereg 2, "Decision day" with Amendment 26 (the live loop) and Amendment 10 (near-close orders) |
| **Stays out when** | the S&P 500 is below its 200-day average: then it buys nothing new and keeps what it holds | prereg 2, "Market filter" |

Note for review: the audit's wireframe said "over the past year" and "no market filter"; the pre-registration says
90 sessions and has a market filter for new buys. This spec follows the pre-registration; Backend confirms.

### 2.3 Layout

**Phone, 393 px:**

```
Rule                                                      (h1)
┌ Trend momentum ───────────────────────────────────────┐
│ ⚗ Experiment · failed its ten-year test · paper only  │  (lab-note tag, full words)
│ Picks from     the S&P 500 stocks that cost at least   │
│                $5 and trade at least $50 million a day │
│ Looks for      the strongest and steadiest rises over  │
│                the last 90 trading days               │
│ Holds          up to 30 stocks …                       │
│ Decides        once a week, after Tuesday's close …    │
│ Stays out when the S&P 500 is below its 200-day avg …  │
│ The written test plan >      How kaibo decides >       │
└────────────────────────────────────────────────────────┘
What you can change
┌────────────────────────────────────────────────────────┐
│ Level  Hunter                          [Change level]  │
│ Up to 100% of the pot in stocks (about $93,000)        │
│ No stock above 20% · no sector above 40%               │
│ kaibo ends this rule if the pot falls 27% below its    │
│ peak. Now: 3.2% below.                                 │
│ [■■■□□□□□□□□□□□□□□□□□□□□□□□□]  3.2% of 27%             │
└────────────────────────────────────────────────────────┘
What kaibo decides, not you
┌────────────────────────────────────────────────────────┐
│ 🔒 How much of each stock     from the level and each  │
│                               stock's daily swings    │
│ 🔒 When to sell               the three conditions above│
│ 🔒 Order type and time        market order near the close│
│ Why: these were tested together with the rule. Changing│
│ one by hand would make the test meaningless.           │
└────────────────────────────────────────────────────────┘
What happens next
  Tue 15 Dec after the close     kaibo decides
  Wed 16 Dec 21:50 (15:50 ET)    orders go out
Evidence
┌────────────────────────────────────────────────────────┐
│ Ten-year test      Did not pass (13 Nov 2026): after   │
│                    costs it did not beat the same      │
│                    amount in SPY by more than luck.    │
│ Why it runs anyway A paper experiment until 31 Jan 2027│
│                    to check that live trading matches  │
│                    the test. You review it then.       │
│ On paper so far    18 sessions · pot ▼ −1.9% · same    │
│                    amount in SPY ▼ −2.9%   Results >   │
│ Ideas tested       1 of 14 ideas tested. Every test    │
│                    raises the pass mark.               │
└────────────────────────────────────────────────────────┘
Other rules tested                                       >
Retired day-rule settings (do not affect trading)        >
```

**Desktop, 1440 px (content max 1200, two columns 7 / 5):**

```
Rule
┌ left 7 cols ───────────────────────────────┐ ┌ right 5 cols ─────────────────┐
│ The rule card                              │ │ What you can change            │
│                                            │ │ (level, limits, bar, button)   │
├────────────────────────────────────────────┤ ├────────────────────────────────┤
│ Evidence                                   │ │ What happens next              │
├────────────────────────────────────────────┤ ├────────────────────────────────┤
│ Other rules tested (closed row)            │ │ What kaibo decides, not you    │
│ Retired day-rule settings (closed row)     │ │                                │
└────────────────────────────────────────────┘ └────────────────────────────────┘
```

Tablet 820 px: one column in phone order, card padding 24.

### 2.4 Copy rules for this page

- The five line labels are captions (13 / 600 `--slate`), the sentences Body (17). No codes (`trend_momentum`,
  `Gate B`, `trial`): see `content_guide.md` 2.2.
- The verdict is always a sentence, never a tag. "Did not pass", not "FAILED".
- Every limit is a sentence with its dollar figure where it helps ("about $93,000").
- "About" dollars are rounded by their own size, not the pot's: to $1,000 from $20,000, to $100 from $1,000, to $10 below
  ("about $93,000", "about $2,900", "about $450"). So a small pot's figure is never more than a twentieth off, and never "$0"
  for a share that is not (R25-APP-1).
- The experiment tag appears once on the page, in full.

### 2.5 States of R1

| State | What changes |
|---|---|
| Loading | card skeleton: the title line and five lines (`.sk-line`), the level card as one 160 px block (`.sk-card`) |
| Error | the standard error card per block ("Couldn't load the evidence. kaibo keeps trading. Try again"); the rule card is fixed text and always shows |
| Engine offline | card unchanged; What happens next: "When kaibo is back: next decision Tue 15 Dec"; Change level stays available with the line "kaibo picks it up when it is back" |
| Halted | a red row above the card: "Halted: \<reason\>. kaibo buys and sells nothing until you act. Go to Safety >". Change level is disabled with that sentence beside it |
| Level change scheduled | the level card reads "Hunter today · Balanced from Mon 14 Dec" with "Undo" (sends `set_level` back to the current level) |
| Rule ended at its line | the card's tag becomes "Ended on Fri 5 Feb: the pot fell 27% below its peak"; Change level and What happens next are hidden; a line "Start over is in Settings › Runs" |
| No run | not reachable (the app shows "No runs yet") |
| Replay run shown | the card of the replayed rule; no Change level; What happens next hidden; the shell's "Looking at" row |
| Member (later, #896) | read-only, no Change level |

## 3. R2: the Change level sheet

A sheet on phones, a centred dialog from 761 px (the design system's sheet). Opened by "Change level".

```
How much room should kaibo have?                                   ×
Applies from the next session, Mon 14 Dec.

( ) Steady     Up to 30% of the pot in stocks (about $28,000).
               No stock above 10%. Ends the rule at 13% below the peak.
( ) Balanced   Up to 60% of the pot in stocks (about $56,000).
               No stock above 15%. Ends the rule at 21% below the peak.
(•) Hunter     Up to 100% of the pot in stocks (about $93,000).      Current
               No stock above 20%. Ends the rule at 27% below the peak.

┌ What happens to your stocks ───────────────────────────────────────┐
│ <one sentence from Backend's answer; see 3.3>                      │
└────────────────────────────────────────────────────────────────────┘
The pot is 3.2% below its peak. At Steady the rule would end at 13%.  (only when the
new line is closer than 2× the current fall)

[Keep Hunter]                              [Change to Balanced from Mon 14 Dec]
```

### 3.1 Behaviour

- Radio group (`role="radiogroup"`, label "Level"); the current level is selected on open and marked "Current".
- The confirm button is **disabled until another level is chosen**, and its label names the change and the date:
  "Change to Balanced from Mon 14 Dec". The safe button says what stays: "Keep Hunter".
- Lowering the level is a normal primary action (blue): it only tightens. Raising it is also primary; the levels
  never exceed `HARD_CEILINGS` (profiles only tighten), so nothing in this sheet can loosen a hard limit.
- Dollar figures are the pot × the invested cap, rounded as in 2.4, prefixed "about".
- Sends the existing command `set_level` (`kb_command`); no new endpoint. Today's select fires on change (W4-09,
  #1189): this sheet replaces it with an explicit confirm.

### 3.2 After sending (the receipt)

On the level card, in place of the line under the level:

| Step | Text |
|---|---|
| Sent | "Sent at 15:41. Waiting for kaibo to pick it up." |
| Applied | "Done at 15:41. Hunter today · Balanced from Mon 14 Dec." + "Undo" |
| Engine offline | "Sent at 15:41. kaibo is not running; it picks this up when it is back." |
| Failed | "Not sent: \<reason in words\>. Try again" (the sheet stays open with the choice kept) |

### 3.3 The open question for Backend: what lowering a level does to holdings

The sheet must say, in one sentence, what happens to stocks the owner already holds. The audit could not trace it.
Candidates (one is true; Backend says which):

- "At the next weekly orders (Wed 16 Dec), kaibo sells down to the new limits: about $37,000 of stocks." (sells to fit)
- "kaibo keeps what it holds and buys only within the new limits; it sells as the rule says." (no forced sale)
- "Stocks above the new per-stock limit are reduced at the next resize week (Wed 23 Dec)." (resize every second week)

And the end line: does a lower level's end line (for example 13% at Steady) apply at once, so that a pot already 15%
below its peak would end the rule at the next check? If so the sheet shows a red line: "The pot is 15.0% below its peak:
at Steady kaibo would end this rule at the next close." and the confirm button turns destructive ("End the rule: change
to Steady"). Hand-off issue to team:backend-quant: #1353.

## 4. Components to add to the design system

| Component | Rule |
|---|---|
| **Destructive primary** | A filled button in `--loss` with `--paper` label is **not** used (red fill reads as an alarm). Destructive primary = 52 px pill, `--loss-tint` fill, 1 px `--loss-line` edge, `--loss` label at 17 / 600; the label names what is destroyed with its count. Focus ring as every control. Used by: Sell everything (Safety, #1323), Start over (#1319), the level change that ends a rule (3.3). |
| **Locked row** | 64 px row, a 16 px lock icon in `--stale`, the label in Body, the value or reason in Small `--slate`; no chevron, not focusable as a control; the group ends with one "Why" sentence. Replaces Fine-tune's locked rows and Strategy's `<details>` locks. |
| **Level option** | a radio row (64 px or taller), the name in Body 600, two lines of Small, "Current" as a tag; selected = text-colour ring (2 px `--ink`) and the radio dot; never blue (the colour rule: blue only for the primary action). |

All three use only existing tokens.

## 5. Accessibility

- h1 "Rule"; h2 for each block; the five lines are a description list (`dl`).
- The below-peak bar is a `meter` with `aria-valuenow` 3.2, `aria-valuemax` 27 and the text beside it.
- Sheet: focus to the first radio on open, trapped; Escape closes and returns focus to "Change level"; the receipt
  line is `role="status"`.
- Locked rows are plain text, not disabled controls (a screen reader should not offer them as buttons).

## 6. Hand-off

**To Backend-quant (#1353, questions and read-only data):** (1) what lowering a level does to holdings and to the
end line, in one sentence each (3.3); (2) confirm the five sentences of 2.2; (3) the number of ideas tested and the
verdict as fields (date, plain reason) for Evidence, after #1246 mirrors the registry; (4) the level's limits as data
(already H2 in #1349).

**To Frontend after the owner accepts #1337:** #1339 builds R1, #1340 builds R2 with the receipt. Components from 4;
files `pages/Rule.tsx` (new), `main.tsx` and `routes.ts` (`/rule`, redirects of `/strategy` and `/gate`),
`pages/Controls.tsx` (the level select goes). Artboards in the design canvas follow this spec (phone 393 and desktop
1440, dark and light) before the owner's review.

## For the owner

**What changes for you:** a new **Rule** page that shows, on one page, the rule kaibo follows in five plain lines,
what you can change (only the level), what kaibo decides on its own and why, what happens next, and how good the rule
is (the ten-year test, the paper record, the review on 31 Jan). Changing the level moves here, into a small sheet that
shows the three levels in dollars and asks you to confirm, instead of a drop-down that changes as soon as you touch it.

**Choices for you:**

1. **The old Strategy, Fine-tune and My lists pages.**
   - A. Keep them behind one closed row "Retired day-rule settings (do not affect trading)".
   - B. Remove them. *(recommended: they change nothing today and are the largest part of the app)*
2. **The level names.**
   - A. Keep Steady, Balanced, Hunter, always with what they mean. *(recommended)*
   - B. Rename to plain sizes: "30% in stocks", "60% in stocks", "100% in stocks".
3. **"Ideas tested" on the Evidence card.**
   - A. Show it ("1 of 14 ideas tested; every test raises the pass mark"). *(recommended: it is the honest context)*
   - B. Leave it out.

**My recommendation:** accept the epic's stage 1 (#1337), and 1B, 2A, 3A.
