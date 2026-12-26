# Charts v1: below peak, order days, percentages, sectors against the cap, one stock

Issue #1331 (UI-13, audit 5). Status: **Proposal, waits for the owner's approval through Product.** Frontend builds
after approval.

Sources: audit 5 report sections 5.2, 5.3 and 5.6; screenshots `d_home`, `t_home`, `p_home`, `d_positions`,
`p_positions_sheet`; `apps/web/src/components/PotChart.tsx`; chart rules in
[`brand/brand_system_v1.md`](brand/brand_system_v1.md) section 2 and the motion rules in
[`brand/design_system_v1.md`](brand/design_system_v1.md); `config/profiles.yaml` (`max_sector_pct: 40`,
`max_name_pct` 10 / 15 / 20, `retire_drawdown_pct` 13 / 21 / 27). Words: [`content_guide.md`](content_guide.md).

## 1. The rules every chart here keeps

These are the repo's rules, restated so this spec can be checked against them:

1. **One y-axis.** Never two scales on one chart. A second measure is a second view (the switch), not a second axis.
2. **The benchmark is dotted** (`--s-spy`, 1.5 px, round dots) and the pot is solid (`--s-pot`, 2.5 px). Width and
   dash tell them apart before colour does.
3. **No colour-only encoding.** Every line has an end label in words; every bar has its figure printed; gains and
   losses carry arrow and sign; a limit is a labelled line.
4. **A table behind every chart** ("Show table"), keyboard reachable.
5. **The pot line draws once per app start** (`--d-draw`, 2500 ms since the owner's 4 Dec choice; D7-11, #1670: a later
   mount, on Results or a rule's test, shows the drawn line at once, end value included; a reload draws again); a view or range change morphs the line in 300 ms; nothing
   loops; with reduced motion the final picture shows at once.
6. **Tokens only.** No new colour. Dashed edges stay reserved for "provisional" (the experiment) and the benchmark.
7. **Axis honesty.** A money axis that does not start at zero says so with its tick labels (lowest and highest tick
   always printed); a per-cent axis always draws its 0% line; the below-peak view always starts at 0.

## 2. The pot chart (Home and Results)

### 2.1 The view switch: `$ · % · Below peak`

A segmented control (`.seg`, radio group "Chart view") next to the range chips. Range chips stay as built
(`1W · 1M · 3M · All`, shown only when they differ).

| View | Lines | Y-axis | End labels |
|---|---|---|---|
| **$** (default) | pot (solid blue); the same amount in SPY (dotted mauve) | dollars, no decimals, `k` from 10,000 | "Pot $93,184" · "Same in SPY $92,229" |
| **%** | the same two lines, both rebased to 0% at the first point of the range | per cent, one decimal, signed; the 0% line drawn in `--rule-strong` | "Pot −1.9%" · "Same in SPY −2.9%" |
| **Below peak** | one area: how far the pot is under its running peak, from 0 down; the rule's end line | per cent below peak, 0 at the top, going down to just past the end line | "3.2% below peak" at the last point; "kaibo ends the rule at 27%" on the line |

- **Which SPY:** the dotted line is the **same amount in SPY** (SPY held at the pot's own invested share each day,
  `lib/book.mtmCurve` `spyMatched`), the honest comparison already on Home's first screen. SPY fully invested stays a
  figure in the legend and the table, not a third line (owner's choice 1 below).
- **Below peak view, drawing:** the area is `--s-down` at 24% opacity with a 2 px `--s-down` top edge. The end line is
  a 1 px solid `--loss-line` horizontal rule across the plot with its label above it at the right, in `--slate` 13 px.
  The y-axis runs from 0 to the end line plus 10% of it, so the distance to the line is always in proportion; at 3.2%
  of 27% the area is a thin strip near the top. That is the message: far from the line.
- A point under the cursor (desktop) or under the finger (phone, press and hold) shows one read-out: the date, both
  values in the current view, and the week's orders if it is an order day.

### 2.2 Weekly order days

- On each session where kaibo sent weekly orders (a `kb_tape` fill of the multi-day rule that day), a **6 px tick
  mark below the plot, on the date axis**, in `--slate`, shaped as a small upward triangle (▲, no meaning of gain: it
  points at the day). Not on the line, so the line stays clean.
- The legend gains one item: "▲ Weekly orders".
- The read-out on that day adds: "Weekly orders · 2 sold, 0 bought".
- The table gains a column "Orders" with "2 sold · 0 bought" or empty.
- **Week ticks:** the date axis labels each Monday ("7 Dec", "14 Dec"); on a phone every second Monday when there
  are more than six weeks. First and last date always labelled.

### 2.3 Sizes

| Width | Plot height | Labels |
|---|---|---|
| 393 | 220 px | end labels inside the plot's right edge; axis labels only first and last tick on the y-axis |
| 820 | 280 px | three y ticks |
| 1440 | 320 px (cap from v4) | four y ticks; end labels outside the plot on the right |

### 2.4 What goes

Home's "Run drawdown" meter (in More on phones and in Home's Details on desktop; wrong figures until W4-02 #1185) is
replaced by the Below peak view. "Day vs stop" goes (retired-rule figure).

```
Phone, 393, Below peak view
┌──────────────────────────────────────────┐
│ 0% ───────────────────────────────────── │
│ ▔▔▔▔▔╲▁▁▁╱▔▔▔╲▁▁╱▔▔▔▔╲▁▁▁▁  3.2% below   │
│                               peak       │
│                                          │
│                                          │
│ ──────────────── kaibo ends the rule at 27% │
│ 16 Nov  ▲      ▲      ▲      ▲    11 Dec │
└──────────────────────────────────────────┘
[ $ | % | Below peak ]      [1W] [All]   Show table
```

## 3. Positions: sector weights against the cap

Placed on Positions under the summary line, above the table (desktop, tablet) or the rows (phone). On phones it is
a closed fold "By sector · largest Health care 31% of 40%" that opens to the bars.

```
By sector                                   no sector above 40% of the pot
Health care        31.0% ██████████████████████████████▏      │
Consumer staples   14.2% ██████████████                       │
Financials         13.0% █████████████                        │
Industrials         9.8% ██████████                           │
…                                                             │ 40% cap
Cash               10.9% (not a sector)
Largest stock      PG 5.9% ██████                    │ 20% cap
```

- Horizontal bars, one per sector, sorted by weight, value printed at the left of the bar (figure first, so it never
  depends on the bar). Bar fill `--control` (neutral: a sector weight is neither gain nor loss), 12 px tall, 8 px
  corners on the end only.
- **The cap** is one vertical 1 px `--slate` line through all bars at 40% with the label "40% cap" under the last
  bar (`--rule-strong` was tried: 1.9:1 on a dark card, too faint for a limit; section 6).
- **Near the cap:** a sector at 90% of the cap or more (36% and up) gets its figure in `--warn-text` and the words "near
  the cap" after it. Colour plus words.
- **Largest stock** is one bar against the level's per-stock cap (10 / 15 / 20%), same drawing.
- Sector names are names ("Consumer staples"), never fund tickers (XLP): the web maps the sector ETF code to the name
  (`lib/multiday.ts` `sectorText` already does part of this).
- The x-scale runs from 0 to 50% so the 40% line sits at 80% of the width and every bar is comparable.
- Table alternative: "Show table" with Sector · Share of pot · Value · Stocks.
- Data: `kb_book.positions[].sector` and `mark × qty`; the caps from the level (hand-off H2 of #1349).

## 4. The stock sheet: one stock's price

In the stock sheet, between the figures and "Sells when":

```
PG · Procter & Gamble
[ 90 sessions, 160 px tall ]
     ╱╲    ╱‾‾╲      ● First bought 1 Dec · average $156.02
 ___╱  ╲__╱    ╲___╱‾‾‾‾╲___  $151.10 now
 ‾ ‾ ‾ ‾ ‾ ‾ ‾ ‾ ‾ ‾ ‾ ‾ ‾   100-day average $149.80
 2 Sep                    11 Dec
Since bought ▼ −$89.28 (−1.6%)
```

- One axis (price, dollars, two decimals in labels because prices are small).
- **The price**: `--ink` 2 px solid (not blue: blue is the pot).
- **The 100-day average** (the rule sells below it): `--control` 1 px solid with its end label "100-day average
  $149.80". Not dotted: dotted belongs to the benchmark.
- **The buy**: a 8 px point in `--ink` with a 2 px `--surface` ring at the first buy's session, on the price line, label
  "First bought 1 Dec · average $156.02" (a stock bought on more than one day has no one price: R19-APP-2).
- The area between price and the average is not filled (no colour meaning to invent).
- Range: 90 sessions ending today, or from 10 sessions before the buy if that is longer ago.
- Table alternative: Date · Close · 100-day average.
- **Data missing:** there is no daily price answer for one stock in the database today. Hand-off H3 below.

## 5. States (all three charts)

| State | Pot chart | Sector bars | Stock chart |
|---|---|---|---|
| Loading | a block of the chart's height in `--surface-2`, breathing | three bar skeletons | a block of 160 px |
| Error | "Couldn't load the chart. Try again" in the block; the figures above stay | the fold says "Sector weights not loaded · Try again" | the sheet shows its figures without the chart and one line: "Price history not loaded" |
| One or two sessions | no chart; one line: "The chart starts after the second close." (as today) | shows | shows |
| Holding nothing | shows (the pot is cash) | "Nothing held: all cash." | n/a |
| Below peak 0% (at a new high) | the area is empty; label "At its peak" | n/a | n/a |
| Halted at the end line | the area touches the line; label "Reached 27%: kaibo ended the rule on Fri 5 Feb" | n/a | n/a |
| Reduced motion | no draw, no morph | no grow | no draw |

## 6. Contrast pairs to add to `brand/contrast_v1.md`

Measured with the WCAG 2 formula (the same as `gen/tokens.py`); non-text marks need 3:1.

| What | Dark | Light | Needs |
|---|---|---|---|
| Sector bar fill `--control` on a card | `#808692` on `#131519`: 5.00:1 | `#5D646F` on `#FFFFFF`: 5.97:1 | 3:1 |
| Cap line `--slate` on a card | `#C0C5CD` on `#131519`: 10.54:1 | `#40454F` on `#FFFFFF`: 9.62:1 | 3:1 |
| End line `--loss-line` on a card | `#AD4B48` on `#131519`: 3.37:1 | `#D14E4D` on `#FFFFFF`: 4.28:1 | 3:1 |
| Below-peak edge `--s-down` on a card | `#BC262F` on `#131519`: 3.01:1 (narrow pass) | `#A7021D` on `#FFFFFF`: 7.87:1 | 3:1 |
| Stock price line `--ink` on a card | 16.75:1 | 19.7:1 | 3:1 |
| Rejected: cap line in `--rule-strong` | `#40454F` on `#131519`: 1.90:1, **fails** | 3.66:1 | 3:1 |

The dark below-peak edge is the narrow pass already listed in the design system (3.01:1); the 24% area under it is
decoration and the end label carries the value, so nothing depends on it alone.

## 7. Hand-offs

- **H3 to Backend-quant and Data (read-only):** `kb_price_history(p_symbol text, p_sessions int default 90)` returning
  daily closes and the 100-day average for one stock from the daily store the engine already reads, point-in-time,
  owner-only. Issue #1354.
- The level's limits as data: H2 in #1349.
- Order days: from `kb_tape` today; `kb_results` (#1349) will carry them per week.

**To Frontend after approval:** `components/PotChart.tsx` (view switch, order ticks, week ticks, below-peak view, end
line); a new `components/Bars.tsx` (horizontal bars with a cap line, used by Positions); a `PriceChart` in the stock
sheet (`components/StockSummary.tsx` or the sheet in `pages/Positions.tsx`); tests like `potchart.test.tsx` and
`chartdraw.dom.test.tsx` for draw-once.

## For the owner

**What changes for you:** the one chart on Home learns two new views. **%** shows the pot and the same amount in SPY
as percentages from the start of the range. **Below peak** shows how far the pot has fallen from its high, with the
27% line where kaibo would end the rule drawn across, so you can see at a glance how far away it is. Small marks under
the dates show the Wednesdays when kaibo sent its weekly orders. On Positions you get a picture of the sectors
against the 40% limit, and in a stock's sheet a 90-day price line with the day it was bought.

**Choices for you:**

1. **The dotted comparison line.**
   - A. The same amount in SPY (what the invested part would have done in SPY). *(recommended: it is the fair comparison)*
   - B. SPY fully invested, as the chart shows today.
   - C. Both, as two dotted lines.
2. **Where "below peak" lives.**
   - A. As a third view of the main chart. *(recommended: one chart, no extra space)*
   - B. As a thin strip always shown under the main chart.
3. **Sector picture on the phone.**
   - A. A closed row "By sector" you open when you want it. *(recommended)*
   - B. Always open at the top of Positions.

**My recommendation:** 1A, 2A, 3A.
