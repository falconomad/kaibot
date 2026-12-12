# Results page (replaces Report)

Issue #1321 (UI-03, audit 5). Status: **Proposal, waits for the owner's approval through Product.** Frontend builds
it after approval. Address `/results`; `/report` redirects here ([`page_map_v5.md`](page_map_v5.md) section 8).
Words follow [`content_guide.md`](content_guide.md); charts follow [`charts_v1.md`](charts_v1.md) (#1331).

Sources: audit 5 report section 5.6 and the screenshots `p_report`, `d_report`, `d_report_open`; `pages/Report.tsx`;
the RPCs in `migrations/` (named per block below); `lib/book.ts` (`mtmCurve`, the same amount in SPY).

## 1. The job

**"How has it done, over what period, and why."** The rule decides once a week, so the week is the unit. The page
never shows a day on its own as the headline: a day is a row inside a week.

The page answers in this order:

1. How much did the pot change in the period, and what did the market and the same amount in SPY do?
2. How far did it fall below its peak, against the line where kaibo ends the rule?
3. Week by week: what changed and what kaibo bought and sold.
4. Which stocks helped and which hurt.
5. (later) Is live trading matching the test? (#1291)
6. Download the records (#1290).

## 2. Blocks, top to bottom

| # | Block | Content | Data source today | Missing |
|---|---|---|---|---|
| 1 | **Period switch** | `This week` · `Month` · `Since 16 Nov` (the run's start date); a segmented control (`.seg`), default **Since the start** in the first eight weeks, then **Month** | `kb_runs` (start date); sessions from `kb_overview.daily` | — |
| 2 | **Figures row** | Pot % · SPY % · The same amount in SPY % · Furthest below peak (ends at 27%). Each: label (caption), figure (20 / 600), a second line in money where it helps | Pot: `kb_equity_series` (`close_equity`) at period start and end. SPY: `kb_overview.daily[].spy_ret` compounded. Same amount in SPY: `lib/book.mtmCurve` (`spyMatched`, from `invested` / `close_equity`). Below peak: running max of `close_equity` from the run's start. End line: `config/profiles.yaml` `retire_drawdown_pct` by level, today as constants in `lib/multiday.ts` | the end line as data (see hand-off H2) |
| 3 | **Chart** | Pot vs the same amount in SPY for the period; `$ / % / Below peak` switch; weekly order days marked; table behind "Show table" | as block 2; order days from `kb_tape` fills grouped by session | — |
| 4 | **Week by week** | one row per week, newest first: dates, pot %, SPY %, a sentence of what was sold and bought with results; tap opens the week (section 5) | weeks: client-side grouping of `kb_equity_series` by Mon–Fri; sales and buys: `kb_tape` (fills, paged with `p_before`); results of sales: `kb_book_closed` (`pnl_usd`, `closed_session`) | an aggregate per week (H1): today the page would page through all fills of the run |
| 5 | **What helped, what hurt** | top 3 and bottom 3 stocks by contribution in the period (open and sold), money and %; "See all 27" opens the full list | open: `kb_book` (`avg_cost`, `mark`, `qty`; at the period's first session through `p_session` for the start mark); sold: `kb_book_closed` | contribution per stock in a period (H1): with `kb_book` at the period start plus fills in between it is correct but needs two calls and fill arithmetic on the phone |
| 6 | **Against the test** | the pot beside the rule's replay over the same dates, with the allowed band | — | #1291 (exists, P-8). Until then the block shows one line: "Coming: the pot beside the same rule replayed (#1291)." Not shown to the owner before #1291 is built, if she prefers (see "For the owner") |
| 7 | **Download** | `Fills (CSV)` · `Pot by day (CSV)` | — | #1290 (exists, P-7) |
| 8 | **Older** | one closed fold: "Retired day-rule pages: evidence counter, news check, changes" | `kb_evidence`, `kb_room_ab`, `kb_chapters` as today | — (or removed: owner's choice) |

Removed from the page: the day picker of 18 dates, the one-line verdict per day, "Where the P&L comes from" (the
retired day rules' attribution), "Chapters", "More about this day". Their content for the live rule is covered by
blocks 4 and 5; the rest goes behind block 8.

## 3. Layout

### 3.1 Phone, 393 px

```
Results                                       (h1, 28/700)
[ This week | Month | Since 16 Nov ]          (segmented, full width)

Since 16 Nov · 18 sessions
┌───────────────────┬───────────────────┐
│ Pot               │ Same amount in SPY│
│ ▼ −1.9%           │ ▼ −2.9%           │
│ ▼ −$1,815.83      │ ▼ −$2,770.40      │
├───────────────────┼───────────────────┤
│ SPY               │ Below peak        │
│ ▼ −6.5%           │ 3.2% at most      │
│ fully invested    │ ends at 27%       │
└───────────────────┴───────────────────┘
$955 ahead of the same amount in SPY. (one sentence, 15 px)

[ chart 220 px: pot ── vs same amount in SPY ·· ]
[ $ | % | Below peak ]                 Show table

Week by week
┌──────────────────────────────────────────┐
│ 7–11 Dec            ▼ −2.6%   SPY ▼ −3.1% │
│ Sold BIIB ▲ +$446.69, PFE ▼ −$17.40.     >│
├──────────────────────────────────────────┤
│ 30 Nov–4 Dec        ▲ +0.6%   SPY ▲ +0.0% │
│ Bought 21 stocks.                        >│
├──────────────────────────────────────────┤
│ 23–27 Nov · 3 sessions …                 >│
└──────────────────────────────────────────┘

What helped                    What hurt
BIIB  ▲ +$446.69               APA   ▼ −$294.10
HCA   ▲ +$67.10                ULTA  ▼ −$183.20
KDP …                          TSLA  ▼ −$205.00
See all 27 stocks >

Against the test                  (#1291 slot)
Download   Fills (CSV) · Pot by day (CSV)
▸ Retired day-rule pages
```

- Figures row is a 2 × 2 grid of tiles (no card per tile: one card, hairlines between). Order fixed: Pot, Same amount
  in SPY (the honest comparison, beside the pot), SPY, Below peak.
- "What helped / What hurt" are two columns of three rows; under 360 px they stack.
- Words on the first screen: about 60 (the v4 target for a secondary page is under 80).

### 3.2 Tablet, 820 px

```
Results                                    [ This week | Month | Since 16 Nov ]
┌ Pot ─────────┬ Same amount in SPY ┬ SPY ───────────┬ Below peak ──────┐
│ ▼ −1.9%      │ ▼ −2.9%            │ ▼ −6.5%        │ 3.2% at most     │
│ ▼ −$1,815.83 │ ▼ −$2,770.40       │ fully invested │ ends at 27%      │
└──────────────┴────────────────────┴────────────────┴──────────────────┘
$955 ahead of the same amount in SPY.
[ chart 280 px, full width ]                       [ $ | % | Below peak ]  Show table
Week by week (full width rows, sentence on the same line as the figures when it fits)
What helped | What hurt (two columns)
Against the test · Download · Older
```

### 3.3 Desktop, 1440 px (content max 1200 px)

```
Results                                                       [ This week | Month | Since 16 Nov ]
┌ Pot ─────────┬ Same amount in SPY ┬ SPY ───────────┬ Below peak ──────┐
│ ...          │ ...                │ ...            │ ...              │
└──────────────┴────────────────────┴────────────────┴──────────────────┘
┌──────────────────────────────────────────── 8 cols ┐ ┌──────────────── 4 cols ┐
│ chart 320 px                    [$ | % | Below peak]│ │ What helped            │
│                                                     │ │ BIIB ▲ +$446.69 +12.1% │
│                                                     │ │ HCA  ▲ +$67.10  +1.4%  │
│                                          Show table │ │ What hurt              │
└─────────────────────────────────────────────────────┘ │ APA  ▼ −$294.10 −6.0%  │
┌ Week by week ─────────────────────────────────────── 12 cols ──────────────────┐
│ Week        Pot      SPY      Same in SPY   Below peak   Orders                │
│ 7–11 Dec    ▼ −2.6%  ▼ −3.1%  ▼ −2.8%       3.2%         2 sold · 0 bought  >  │
│ 30 Nov–4 Dec ▲ +0.6% ▲ +0.0%  ▲ +0.4%       0.9%         21 bought          >  │
└────────────────────────────────────────────────────────────────────────────────┘
Against the test (8 cols)                     Download (4 cols)
▸ Retired day-rule pages
```

- On desktop, Week by week is a table (the design system's table: 13 / 600 `--slate` headers, 64 px rows, right-aligned
  figures, tabular). The sentence column of the phone becomes "Orders".
- The week row opens the week sheet (section 5) on every width.

## 4. Copy

| Place | Text |
|---|---|
| Period label | "Since 16 Nov · 18 sessions" · "This week · Mon 7–Fri 11 Dec" · "December · 9 sessions so far" |
| Tile labels | Pot · Same amount in SPY · SPY · Below peak |
| Tile second lines | money change · money change · "fully invested" · "ends at 27%" |
| Comparison sentence | "$955 ahead of the same amount in SPY." / "$412 behind the same amount in SPY." / under $1: "Level with the same amount in SPY." |
| (i) on the comparison | "The same amount in SPY: what the pot would show if the share kaibo had invested each day had been in SPY instead. SPY is fully invested, so it moves more." |
| Week sentence | "Sold BIIB ▲ +$446.69, PFE ▼ −$17.40." · "Bought 21 stocks." · "Sold 2, bought 3." (more than three names) · "No orders this week." · "Stop-out: TSLA ▼ −$205.00." |
| Helped / hurt headers | What helped · What hurt · "since bought, or until sold, in this period" (caption) |
| Download | "Fills (CSV)" · "Pot by day (CSV)" |
| Older fold | "Retired day-rule pages" with the caption "They do not affect trading." |

## 5. The week sheet

Tapping a week opens a sheet (phone) or a centred dialog (from 761 px):

```
7–11 Dec                                         ×
Pot ▼ −2.6%  ·  SPY ▼ −3.1%  ·  Same in SPY ▼ −2.8%
Decided Tue 8 Dec after the close · orders Wed 9 Dec
Sold     BIIB   8 shares at $301.11 avg   a big daily move   ▲ +$446.69
Sold     PFE  140 shares at $25.02 avg    fell out of the top ranks  ▼ −$17.40
Bought   —
Day by day
  Mon 7 Dec   ▼ −0.4%     Tue 8 Dec ▲ +0.2%   …
See these orders in Activity >
```

One row per order, not per fill (same rule as Activity, UI-07). The day-by-day line is the only place a single day
appears.

## 6. States

| State | What shows |
|---|---|
| Loading | skeleton: the switch, four tiles, a 220 px chart block, three week rows. Heights equal the content. |
| Error | the standard error card for the block that failed ("Couldn't load the weeks. kaibo keeps trading. Try again"); other blocks still show. |
| No run | not reachable (the app shows "No runs yet"). |
| Run started, no session closed yet | figures row with "—"; one sentence: "The first results appear after the first close, Mon 16 Nov at 22:00 (16:00 ET)." No chart, no weeks. |
| First week (fewer than five sessions) | "This week" is selected and is the only enabled segment; the other two are disabled with the caption "after the first week". Week by week has one row, "so far". |
| Mid-week | the current week's row reads "7–9 Dec · so far" and its figures are to the last close. |
| A week with no orders | the row says "No orders this week." in third-level colour. Never "$0.00". |
| Halted | the red halt row from the shell above the page; the page's figures stay (they are history). |
| Run ended at its line | a row above the switch: "This run ended on Fri 5 Feb: the pot fell 27% below its peak." The figures stop at the end date. |
| Past run or replay shown | the "Looking at" row from the shell; the Download block shows; "Against the test" hides. |
| Offline | the shell's offline strip; the last loaded figures stay with their date. |

## 7. Accessibility

- The period switch is a radio group (`role="radiogroup"`) labelled "Period"; the chart switch likewise ("Chart view").
- Every figure carries sign and arrow; colour is never the only cue.
- Week rows are buttons with the full sentence as their name: "Week of 7 to 11 December, pot down 2.6 per cent,
  SPY down 3.1 per cent, sold BIIB and PFE".
- The chart has "Show table" (open by default on no width; reachable by keyboard).

## 8. Hand-offs

**To Backend-quant (issue #1349, read-only RPC, no engine change):**

- **H1 `kb_results(p_run, p_from, p_to)`**: per week (Mon–Fri sessions inside the range): start and end `close_equity`,
  SPY return, same-amount-in-SPY return (the same formula as `lib/book.mtmCurve`), the deepest below-peak value in the
  week, counts of sold and bought orders and the realised result per sale; and per symbol for the whole range: its
  contribution in dollars (mark at the range's first session or the buy, to the mark at the end or the sale, plus
  dividends). Without it the page works on today's RPCs but pages through every fill of the run on a phone.
- **H2** the level's end line (`retire_drawdown_pct`) and invested cap (`max_exposure_pct`) returned with the run (for
  example in `kb_overview.run` or `kb_book.exposure.cap`, which is `null` today), so the web stops copying them from
  `config/profiles.yaml` by hand.

**Existing issues the page uses:** #1291 (live against expected), #1290 (CSV), #1184 (W4-01, the day figure and fills;
its fix carries over into the week sheet).

**To Frontend after approval:** components: `.seg`, card, table, sheet, the pot chart (with the switch of #1331), the
row; no new component. Files: `pages/Report.tsx` is replaced by `pages/Results.tsx`; `main.tsx` and `routes.ts`
(address and redirect). The acceptance check of #1321 holds: on the recording of 12 Dec every week of the run has a
non-empty row, and no retired concept is above the fold.

## For the owner

**What changes for you:** "Report" becomes **Results**, built around the week instead of the day, because kaibo now
decides once a week. You open it and see, for this week, this month or since the start: how much the pot changed,
what SPY and the same amount in SPY did, and how far the pot fell from its high against the 27% line. Then one line
per week ("Sold BIIB +$446.69, PFE −$17.40"), and the stocks that helped and hurt most. The empty day-rule sections go
into one closed fold at the bottom.

**Choices for you:**

1. **The first view when you open the page.**
   - A. Since the start for the first two months, then This month. *(recommended)*
   - B. Always This week.
   - C. Always since the start.
2. **The old day-rule sections.**
   - A. Keep them in one closed fold at the bottom. *(recommended until the retired pages are gone)*
   - B. Remove them now.
3. **"Against the test" before it is built.**
   - A. Show a one-line "coming" note, so you know it is planned.
   - B. Hide the block until it works. *(recommended: no empty boxes)*

**My recommendation:** 1A, 2A, 3B.
