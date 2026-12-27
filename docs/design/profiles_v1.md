# Profiles v1: four profiles, the Custom dashboard and the run switcher

Issue #1904 (M38 D1). Design spec for Frontend (#1911 F1, #1912 F2, #1913 F3, #1914 F4, #1915 F5). It adopts
Product's brief `docs/decisions/31_four_profiles_design_brief.md` (decision 31, PR #1918) and changes it where noted
("Changed from the brief"). Settings, ranges and guardrails come from decision 31 sections 2-4; this spec never widens
them. Nothing in `apps/web` changes here.

- **Status: proposed.** The owner approves the screens through Product before Frontend builds (target 23 Dec 2026).
- **Mockup:** the key screens at 390 px and desktop, dark v3 tokens, in one self-contained page
  (`docs/design/profiles_v1/mockup.html`; open it in a browser, the buttons on top switch screen and width). It is a
  picture of the screens, not code to copy.
- Words follow `content_guide.md` (the app is **kaibo**, lowercase; "idea tested", not "trial"; "the written test
  plan", not "pre-registration"; "below peak"; "Backup guard"; "Last-resort stop"). Motion follows
  `motion_loading_v5.md` and `tokens_v5.md`: only `transform` and `opacity` move, five speeds, reduced motion turns it
  off. Colours, type, radii and spacing are the v4 role tokens (`apps/web/src/v4tokens.css`); no new colour.

## 0. What the owner sees, in one paragraph

A new run starts with four cards from left to right: **kaibo default**, **Guided**, **Flexible**, **Custom**. Each card
says how much you choose (nothing, one thing, two things, everything) and shows the safety nets as a row of small
shields. kaibo default opens a sheet that lists every safety net in plain words with its number. Guided adds the level
dial. Flexible adds the market filter switch. Custom opens a six-step wizard and then a dashboard where every setting
and every safety net is a control; all of them start on, and turning any net off is a deliberate act with a typed
confirmation. A run with a net off carries a **Safety nets off** badge everywhere it appears. Several profiles can run:
one main run trades on the Alpaca paper account and the others are side runs simulated each evening.

## 1. Names (for the owner's approval)

| # | Working name | Proposed final name | One-line promise on the card | You choose |
|---|---|---|---|---|
| 1 | Kaibo default | **kaibo default** | "kaibo does it all. Every safety net on." | nothing |
| 2 | Guided | **Guided** | "Pick how bold. kaibo does the rest." | 1 thing: the level |
| 3 | Flexible | **Flexible** | "Pick how bold, and call the market yourself." | 2 things: the level and the market filter |
| 4 | Custom | **Custom** | "Every dial is yours. Paper only." | everything |

Why these: one word each (they fit a chip in the run switcher at 390 px), they read as a scale from left to right,
and none is a risk word (no "Safe", "Pro" or "Expert", which would promise an outcome). Alternatives if the owner
prefers: 2 "Steered" or "Level only"; 3 "Hands-on" or "Your call". "kaibo default" keeps the app's lowercase name.

## 2. The settings each profile shows

The table in decision 31 section 3 is the source. On screen it becomes **seven groups**, the same in every profile,
the same order everywhere (sheet, Guided/Flexible "everything else", wizard steps, dashboard rail):

1. **Which stocks** · 2. **How it buys** (the rule, how many stocks, size per stock, how often, the market filter) ·
3. **When it sells** (leaves the top band, trend breaks, the run end) · 4. **Limits** (in stocks overall, one stock,
one sector, cash aside, overnight gap test, daily loss cap, orders per pass) · 5. **Safety nets** (emergency stops,
Backup guard, Last-resort stop, automatic halts, show me first) · 6. **Always on** (not switchable) · 7. **The pot and
the name** (facts of the run, asked in every profile, as today).

The words for each row (name, sentence, number at Balanced) are fixed here so the sheet, the dashboard and the badges
say the same thing:

| Group | Row name | Sentence | kaibo default value |
|---|---|---|---|
| Which stocks | Which stocks | "The S&P 500 as it is each day." | about 500 stocks |
| How it buys | The rule | "Trend momentum: buys the stocks that have risen most steadily, holds them for weeks." | Trend momentum |
| | How many stocks at most | "It buys nothing new while it holds this many. A lower number sells nothing by itself." | 30 |
| | Size per stock | "Each stock is sized so one ordinary day moves the pot by at most this much." | 0.1% of the pot |
| | How often it decides | "Once a week, after the close." | weekly |
| | Market filter | "Buys only while SPY is above its 200-day average." | on |
| When it sells | Leaves the top | "Sells a stock when it drops out of the top of the list." | top band |
| | Trend breaks | "Sells a stock when its own trend turns down." | on |
| | Run end | "If the pot falls this far below its peak, kaibo sells everything and ends the run." | 21% below peak |
| Limits | In stocks overall | "Up to this share of the pot is invested." | 60% |
| | One stock | "No stock above this share of the pot." | 15% |
| | One sector | "No buy takes a sector above this share of the pot. What is already held stays." | 40% |
| | Cash aside | "Kept in cash when it buys. Never less than 3%, for costs." | 3% |
| | Overnight gap test | "Buys less, or not at all, when all stocks falling 10% or more overnight would cost more than this share of the pot." | 15% |
| | Daily loss cap | "Stops new buys for the rest of the day after this loss. Nothing is sold." | 1.5% (Steady 0.75%, Hunter 3%) |
| | Orders per pass | "A backstop: at most this many orders in one decision." | 120 |
| Safety nets | Emergency stops | "If kaibo goes quiet, a stop order goes under each stock held, 10% below its last price." | on |
| | Backup guard | "A separate process watches kaibo and acts if it goes quiet." | on |
| | Last-resort stop | "If kaibo has not checked in for 3 minutes, the database acts, even with the Mac off (15:56 ET)." | on |
| | Automatic halts | "kaibo stops buying when a check fails: bad data, a stock split, a broken limit." | on |
| | Show me first | "Before the open, you see the plan and can stop it." | as today |
| Always on | Paper only · one kaibo at a time · records checked against the broker · clock check · prices as they were known then · no AI sets price, size, stop or exit · long only, no borrowing · every change logged · your **Stop and sell** button | one line each | always |

The level changes three numbers (exact values from `BOOK_LEVELS`): Steady 30% / 10% / ends at 13% below peak;
Balanced 60% / 15% / 21%; Hunter 100% / 20% / 27%.

## 3. Screens

Layout tokens: page max width 880 px for the picker and the sheets (as Onboarding today), 1200 px for the Custom
dashboard. Breakpoint as today: phone layout up to 760 px, desktop from 761 px. Every screen is drawn at 390 px and
1440 px in the mockup.

### 3.1 Profile picker (F1)

Where: the first step of **Start over…** (Settings › Runs) and of **Add a profile** (the run switcher). For a user
with no run yet it is the first screen after sign-in (empty state).

- **Heading:** "How much do you want to choose?" Sub-line: "All four trade paper money only. You can add another
  profile later and run it side by side."
- **Four cards, left to right**, a `radiogroup` (section 6). kaibo default is pre-selected.
  Each card, top to bottom:
  1. A **control meter**: four short bars, 1 to 4 filled (`--accent`), so the scale reads at a glance.
  2. Name (`--t-lg`, 600) and the promise (`--t-sm`, `--text-2`).
  3. **"You choose:"** nothing / the level / the level and the market filter / everything.
  4. **The shield row:** 12 small shields, one per switchable net and limit (section 2, groups 4-5 plus the market
     filter and the run end). kaibo default, Guided: 12 filled. Flexible: 11 filled and 1 outlined ("Market filter:
     yours"). Custom: 12 outlined with a dot ("All start on. Each is yours to switch."). The row has one text twin
     for screen readers: "All 12 safety nets on and locked."
  5. Custom only: a **Paper only** tag and "Results are labelled Custom paper run: not tested."
- **Selected card:** 2 px `--accent` border, a check in a 24 px circle top-right, `--accent-tint` behind the meter.
- **Footer:** "Next" (primary). For kaibo default Next opens the default sheet; Guided and Flexible their settings
  page; Custom the wizard.
- **Desktop:** four cards in a row, equal width, 16 px gap. A thin line under the cards with an arrow and
  "more you choose →" under Custom, so the order has a meaning.
- **390 px (changed from the brief):** a **vertical stack** in the same order, not a carousel. Four cards fit in two
  screens; a carousel hides three of the four and makes "more control →" a swipe the owner may never make. The
  arrow line becomes a 2 px `--line` rail at the left of the stack with "more you choose ↓" at its foot.
  Cards drop the promise to one line and keep the meter, "You choose" and the shield row.

### 3.2 kaibo default sheet (F1)

Opens from the picker (Next on kaibo default) and from "What is in kaibo default?" on any profile. Uses `Sheet`
(bottom sheet at 390 px, centred dialog of 640 px on desktop).

- **Title:** "kaibo does it all." Sub-line: "You choose the pot. kaibo chooses the stocks, buys, sells and watches
  itself. Every safety net is on and cannot be switched off in this profile."
- **Groups 1-6** of section 2 as headed lists. Each row: a 20 px icon (the group's), the name (600), the sentence
  (`--text-2`) and the value right-aligned in tabular figures (`.num`). Rows are 64 px minimum (`--row`); on 390 px
  the value moves under the name when the line would wrap.
- Safety nets rows carry a small **"On · locked"** tag (`--accent-text` on `--accent-tint`, with a lock glyph and the
  words, never the colour alone).
- "Always on" is one quieter card at the end: "These keep kaibo honest. No profile can switch them off."
- **Footer (sticky):** the pot field (as Onboarding step 1, compact), then "Start with kaibo default" (primary).
  With a run in progress the button follows the content guide: "Sell 24 stocks and start the new run", and the start-
  over warning of Onboarding shows above it.

### 3.3 Guided (F2)

One page with one control.

- **The level dial:** a 3-step segmented control (`.seg`, `role="radiogroup"`): Steady · Balanced · Hunter.
  Under it, three consequence lines that change with the choice, figures animating by a 4 px rise and fade (no
  counting up): "Up to **60%** of the pot in stocks", "No stock above **15%**", "Sells everything at **21%** below
  peak (about −$1,050 on $5,000)".
- **Everything else:** a closed fold "Everything else is kaibo default (12 safety nets on)" that opens the same rows
  as the default sheet, all locked. Desktop: the fold is open by default in a right column.
- Footer: pot, then "Start with Guided · Balanced".

### 3.4 Flexible (F2)

Guided's page plus one row under the dial:

- **Market filter** switch (`role="switch"`), on by default, with its sentence.
- **Turning it off** opens a short sheet (not a toast): title "Switch off the market filter?", the sentence "Without
  it, kaibo keeps buying while SPY is below its 200-day average, as in the falls of 2008 and 2022. The run end at
  21% below peak still applies.", buttons "Keep the filter on" (primary, default focus) and "Switch it off".
- When off: the row shows a **Market filter off** badge, and the start button reads "Start with Flexible ·
  Balanced · filter off". If the server's capability list does not yet include the market filter per run (#1906 not
  live), the switch is greyed with "arrives with the next kaibo release" and stays on.

### 3.5 Custom wizard (F3, lazy)

Six steps; a stepper with the step names (desktop: across the top; 390 px: "Step 2 of 6 · Rule" with a 4 px progress
bar that grows by `scaleX`). Each step has Back and **Next, always allowed**: every value starts at kaibo default's,
so the wizard is complete from the first screen. A "Skip to review" link on every step.

1. **Stocks:** the universe picker (3.7), starting on S&P 500.
2. **Rule:** Trend momentum or 12-1 momentum band as two choice cards (plain name, one sentence, "tested: idea N of M"
   from the written test plan), then how many stocks (1-50), buy from the top / keep while in the top (two sliders),
   size per stock (0.05%-1%), how often (weekly / monthly) and the market filter.
3. **When to sell:** leaves the top (slider), trend breaks (switch), run end (2-100%, switch "off ok").
4. **Limits:** section 2's limits, sliders with number twins, each with its "off ok" switch where the decision allows.
   The daily loss cap starts **on** at the level's own value (0.75 / 1.5 / 3%), which every run has today; 0.5-20%, or
   off with the typed confirmation, and then really off (Product, 22 Dec 2026).
5. **Safety nets:** the five nets as switches, all on. Backup guard and Last-resort stop say "main run only" and are
   greyed on a side run.
6. **Review:** a sentence summary ("Buys up to 30 stocks of the S&P 500 by Trend momentum, once a week, while SPY is
   above its 200-day average; sells everything at 21% below peak; no stock above 15% ..."), the list of nets off
   (or "Every safety net is on"), the run's name, the pot, and **"Save and test"** (primary): saving runs a test
   replay that counts as an idea tested in Custom's own family. Under it: "Results of this run are labelled
   Custom paper run: not tested."

### 3.6 Custom dashboard (F3, lazy)

After the wizard, and from the run switcher's "Edit settings" for a Custom run.

- **Desktop (≥ 761 px), three columns:** a 240 px **left rail** of the seven groups, each with its count ("Safety nets
  · 5 of 5 on", "Limits · 6 of 7 on", the count turning `--warn-text` with a warning glyph when any is off); the
  **controls** in the middle (max 560 px); a 320 px **summary card** on the right, sticky: "What this run does" (the
  review sentence, live), the nets-off list, "Version 3 · saved Mon 21 Dec" and **"Save as version 4"**.
- **390 px:** the groups are **accordions** in the same order, each header showing its count; the summary is a
  **bottom bar** (56 px above the tab bar) with "3 changes · 1 net off" and "Review and save", which opens the summary
  as a sheet.
- **Controls:** switches for nets and on/off limits; sliders with a number field twin for values (the field accepts
  typing, the slider follows; out of range shows the range in words); segmented controls for cadence; choice cards
  for the rule; the universe picker as a row that opens it ("S&P 500 minus 3 · 497 stocks").
- **A changed value** gets a 3 px `--accent` bar at its left edge and "was 15%" under it until saved.
- **A net switched off** (Custom only): the switch flips at once; under the row an amber panel (`--amber-tint`,
  `--warn-line` border) fades in with what the net protects against in one sentence and one number where there is one
  ("Without the run end, a 1987-style day could cost about a third of the pot."). The rail count and the summary
  update. Nothing is saved yet.
- **Capability not live:** a control whose setting the engine does not read yet (the server's capability list) is
  drawn at `opacity .45`, not focusable as a control, with "arrives with the next kaibo release" in its row. Never
  active, never hidden (the owner sees what is coming).
- **Save with any net off:** a confirmation sheet (3.9) with the typed word.

### 3.7 Universe picker (F4, lazy)

A full-height sheet on 390 px, a 720 px dialog on desktop. Tabs (`role="tablist"`, scrollable on 390 px):
**S&P 500 · Sectors · My lists · Pick stocks · Exclude**. A live count at the top: "**497 stocks**", changing with a
fade.

- **S&P 500:** one switch, "The whole S&P 500 as it is each day".
- **Sectors:** the 11 sectors as chips (`.chip-btn`, `aria-pressed`), each with its count ("Energy 22").
- **My lists:** the user's stock lists (from Stock lists) as checkable rows with their counts; empty: "No lists yet.
  Make one under Stock lists."
- **Pick stocks:** a search field; each result is checked with `kb_check_ticker`: "Checking…", then the stock with a
  plus button, or "Not tradable on paper" / "Not found" in words.
- **Exclude:** the same search, the excluded stocks listed with a remove button.
- Zero stocks: the count reads "0 stocks: pick at least one", and Done is disabled with that sentence beside it.

### 3.8 Run switcher and badges (F5)

- **In the header**, after the logo and PAPER: a button with the current run's name and its profile chip
  ("Main run · kaibo default ▾"). 390 px: the name truncates at 14 characters; the chip stays.
- **The menu** (desktop: a 360 px popover under the button; 390 px: a sheet). One row per run: name, profile chip,
  **Main** or **Side run** label, its badge if any, today's change (▲/▼ and sign, never colour alone). The current
  run has a check. At the bottom: "Add a profile" (opens the picker) and, for the current Custom run, "Edit settings".
- **Badges** (one component, three kinds):
  - **Safety nets off · 3**: warning tone (`--amber-tint` background, `--warn-line` border, `--warn-text` text, a
    shield-with-slash glyph). Not the red alarm: red stays for halts and losses. Tapping opens a sheet listing which
    nets are off and since when, with "Edit settings".
  - **Market filter off**: the same tone, no count.
  - **Side run: simulated**: neutral (`--exp-bg`, `--exp-line`), with "Simulated with kaibo's paper fill model, not
    sent to Alpaca" in its sheet.
  - Where: Home (under the pot line), the run switcher rows, Positions, Results and Safety headers.

### 3.9 Typed confirmation (Save with nets off)

A sheet titled "Save with 2 safety nets off?". It lists the nets off, each with its one-sentence risk. Then a text
field labelled **"Type turn off to confirm"**; the confirm button "Save version 4 with 2 nets off" (destructive style)
stays disabled until the field holds exactly `turn off` (case-insensitive, trimmed). A wrong entry shows "Type the
two words turn off" under the field (`aria-describedby`). The safe button: "Keep the nets on" (it switches them back
and closes).

## 4. States

| State | What shows | Where |
|---|---|---|
| Empty (no profile yet) | the picker is the first screen; heading "Start your first paper run" | picker |
| Loading | page-shaped skeletons after 300 ms (`motion_loading_v5.md` §2): four card shapes; the sheet's rows as `.sk` lines; the dashboard's rail and three control rows | all |
| Error | `ErrorState` with "Try again" and the server's refusal in words ("The profiles could not be read: …") | all |
| Saving | the save button reads "Saving and testing…"; controls stay readable, not editable | dashboard, wizard review |
| Saved | "Version 4 saved. The test replay runs tonight." (status line, `role="status"`); the changed-value bars go | dashboard |
| Refused by the server | the field it names scrolls into view with a red-line border and the reason under it ("One stock: at most 100%"); the summary lists it | dashboard, wizard |
| Capability not live | greyed control, "arrives with the next kaibo release" | dashboard, Flexible |
| Side run not simulated yet | the run's figures read "First numbers after tonight's run" instead of a change | switcher, Home |
| Nets off | the Safety nets off badge (3.8) and the rail count in warning tone | everywhere listed |
| Engine offline | banner "kaibo is not running. Your changes are saved and apply when it starts." Saving still works | dashboard, picker |
| A new run already waiting | as Onboarding today: "A new run is already waiting for kaibo"; start disabled | picker footer |
| Capability list missing (older server) | every Custom control greyed; Custom card shows "Arrives with the next kaibo release" and is not selectable | picker |

## 5. Motion

All on existing tokens; only `transform` and `opacity` move.

| What | Motion | Token |
|---|---|---|
| Card selected | border colour change `--d-base`; the check scales 0.6 → 1 | `--d-spring`, `--ease-spring` |
| Picker → next screen | forward page transition (24 px from the right) | `--d-move` |
| Sheets | as `Sheet` today | `--d-sheet`, `--d-sheet-out` |
| Level consequences change | old figure fades out, new rises 4 px and fades in | `--d-base` |
| Switch | the knob slides (`.kb-tog` today) | 250 ms as built |
| Warning panel under a net | fades in with a 4 px rise; leaves by fading | `--d-base` / `--d-fast` |
| Accordion (390 px) | the content fades in with a 4 px rise; no height animation | `--d-base` |
| Wizard progress | bar grows by `scaleX` | `--d-move` |
| Universe count | number cross-fades | `--d-fast` |
| Badge appears | fades in once; never pulses or loops | `--d-base` |

Reduced motion: no movement at all; values swap at once.

## 6. Accessibility (WCAG 2.1 AA)

- **Picker:** `role="radiogroup"` labelled by the heading; each card `role="radio"` with `aria-checked`; arrow keys
  move and select (roving tabindex); focus order left to right (desktop) and top to bottom (390 px), same as the
  visual order. Each card's accessible name: "Guided. Pick how bold. You choose 1 thing: the level. All 12 safety nets
  on and locked."
- **Switches:** `role="switch"`, `aria-checked`, the accessible name is the net's name ("Run end"); the warning panel
  is linked with `aria-describedby` and announced through a polite live region when it appears.
- **Sliders:** a native `input[type=range]` with a visible number field twin (`input inputmode="decimal"`) sharing one
  label; `aria-valuetext` in words ("15% of the pot").
- **Segmented level:** `role="radiogroup"` with three `role="radio"` buttons.
- **Accordions:** buttons with `aria-expanded` and `aria-controls`; headings stay headings.
- **Tabs (universe picker):** `tablist` / `tab` / `tabpanel`, arrow keys.
- **Badges:** text always present ("Safety nets off · 3"); the glyph is `aria-hidden`; the badge is a button where it
  opens the list.
- **Typed confirmation:** a visible label, the error text tied by `aria-describedby`, `aria-invalid` on a wrong
  entry; the confirm button's disabled reason in words next to it.
- **Targets:** 44 px minimum (`--tap`); switches 48 by 44 as built. Contrast: only existing token pairings. Warning
  text on its tint is in `brand/contrast_v1.md` (8.48:1 dark, 5.24:1 light); measured for this spec: `--accent-text`
  on `--accent-tint` 7.68:1 dark, 6.33:1 light; `--text-2` on `--surface` 10.54:1 dark, 9.62:1 light.
- Disabled (capability not live) controls carry their reason as text, not only the grey.

## 7. Budgets and chunks

- First-load JS at most **204,000 B** gzip and first-load CSS at most **18,000 B** gzip; never raised.
- **In the first load:** only the badge (a small component and about 0.2 kB of CSS: Home shows it) and the run
  switcher button in the header. The switcher's menu loads on first open.
- **Onboarding chunk:** the picker, the default sheet, Guided and Flexible (they reuse `.seg`, `Sheet` and
  `.kb-tog`).
- **Lazy route chunk** (`/profiles/custom`): the Custom wizard and dashboard with their own `profiles.css`.
  **The universe picker** is its own chunk loaded when opened.

## 8. Patterns taken from the no-code platforms (research, 21 Dec 2026)

| Product | What we saw | What we take |
|---|---|---|
| Composer | the symphony editor builds a strategy from nested blocks (weights, if/else conditions, filters) with a run-backtest preview; guardrails block incompatible combinations | plain-word groups; the live summary sentence beside the controls; refuse an impossible value at the field, not on save |
| Capitalise.ai | a strategy wizard: entry, exit, then confirm before it runs; a separate total stop loss | the wizard, with Review as the confirm step; the run end as its own clear row |
| Tradetron | one advanced-settings panel grouping execution, trailing stop, check interval and trading window; a "Live Offline" step that records trades without sending them | one dashboard of groups; side runs labelled "simulated, not sent to Alpaca" |
| Streak (Zerodha) | a four-page builder (positions, entry, exit, review); stop loss and target are mandatory; deploy offers paper or live in one dialog | a fixed step order ending in Review; the run end starts on; Paper is the only mode and always labelled |
| TrendSpider | strategy settings, entry conditions and exit conditions as separate sections; exits include take profit, stop, trailing stop, "# candles passed" | "When to sell" is its own group with each exit as a row |
| QuantConnect | strategy explorer with templates and detail pages, clone then adjust | start from a profile card, then adjust |

Not taken (decisions 25 and 26): an optimise button, ranking variants by return, unlimited test runs, a free canvas
or code.

## 9. Changed from the brief

1. 390 px picker: vertical stack, not a carousel (3.1).
2. A control meter (1-4 bars) on each card, in addition to the "you choose" count.
3. The shield row counts 12 switchable nets and limits, so Flexible shows one outlined shield.
4. Every switched-off net shows its risk inline before saving, and the typed confirmation lists them again (3.9).
5. "Show me first" is a switch in every Custom state but stays "as today" in profiles 1-3.

## 10. Questions for the owner (through Product)

1. Approve the four names (section 1).
2. Approve the vertical stack on the phone instead of a carousel.
3. ~~The daily loss cap starts off in Custom.~~ Settled by Product, 22 Dec 2026: it starts on at the level's own daily
   stop. The live book has had that stop all along; the earlier "kaibo default has none" was wrong.
4. Decision 31 question 3 (what "truly everything" covers) is drawn as Product reads it: the "Always on" group is
   locked in every profile. If the owner widens it, those rows become switches in the same group.

## Sources

Composer help, "Create a Symphony"; Capitalise.ai help, "The Strategy Wizard"; Tradetron blog, "Advanced settings";
Zerodha Z-Connect, "Introducing Streak v4", and Streak help, "Create (Basic)"; TrendSpider help, "Creating a new
strategy"; QuantConnect, Strategy Explorer. Read 21 Dec 2026.
