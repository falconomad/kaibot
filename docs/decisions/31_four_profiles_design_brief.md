# Decision 31, appendix: design brief "Profiles v1" (Product's brief to Design)

Product's input for Design's story. Design owns the screens: it adopts this brief as `docs/design/profiles_v1.md`
in its own PR (Product does not write in `docs/design/`), changes what it must, and asks the owner for approval
before Frontend builds. Settings and rules: decision 31 sections 2-4.

## 1. What we learned from the no-code platforms (what we take, what we do not)

| Product | Pattern | Take |
|---|---|---|
| Composer | Symphony editor: blocks (if/then, weight, filter) with the result preview beside the editor | Grouped blocks, each in plain words; the consequence beside the control |
| Capitalise.ai | Strategies written in plain English sentences | Every control reads as a sentence ("Buy only while SPY is above its 200-day average") |
| TrendSpider | Strategy tester with entry, exit and risk sections; a summary rail | A left rail of sections and a summary of what is on/off |
| Tradetron | Keyword "conditions" plus a separate "risk & exits" panel per strategy; deploy several strategies | Exits and risk as their own group; several deployments listed with their status |
| Streak (Zerodha) | Entry, exit, stop loss / target as separate fields; "deploy" with a confirmation | Explicit "when to sell" group; a deliberate start step |
| QuantConnect (no-code / strategy explorer) | Templates first, then parameters | Start from a profile card, then adjust |
| Alpaca / Wealthfront / Betterment | One risk dial with named steps; paper badge everywhere | The level as a named 3-step dial; "Paper" always visible |

Not taken (decision 25 section 3, decision 26): an "optimise" button, sorting variants by return, unlimited
backtests, a free canvas or code.

## 2. Screens

1. **Profile picker** (new run, and "Add a profile"). Four cards **left to right**: Kaibo default, Guided, Flexible,
   Custom. Each card: name, one-line promise, a "you choose" count (0 / 1 / 2 / everything), and a row of small
   shield icons for the nets (all filled for 1-3). Desktop: four in a row, the default card pre-selected. 390 px: a
   horizontal snap carousel with dots, or a vertical stack in the same order; the order must read as "more control →".
2. **Kaibo default sheet.** "Kaibo does it all." Below: every safety net as a row (icon, name, one sentence, its
   number), grouped: Which stocks · How it buys · When it sells · Limits · Safety nets · Always on. One button:
   "Start with Kaibo default". Reuse `Sheet` and the Safety page's words (Backup guard, last-resort stop).
3. **Guided.** One control: the level, a 3-step segmented dial (Steady / Balanced / Hunter) with the consequences
   under it (up to N% in stocks, at most N% in one stock, sells all at N% below the peak). Everything else as the
   default sheet, locked rows.
4. **Flexible.** Guided's dial plus one switch: "Market filter". Turning it off opens a short explanation and a
   confirmation; the run then carries "Market filter off".
5. **Custom wizard.** Step 1 Stocks (universe picker), step 2 Rule, step 3 When to sell, step 4 Limits, step 5 Safety
   nets, step 6 Review (a sentence summary and the list of nets off). Each step: Back / Next; Next is always
   allowed (defaults are complete).
6. **Custom dashboard** (after the wizard, and to edit later). Desktop: left rail of the groups with an on/off
   summary, the controls in the middle, a sticky summary card right ("What this run does", nets off, "Save as
   version N"). 390 px: groups as accordions, the summary as a bottom bar. Controls: toggles for nets, sliders with
   number fields for limits, segmented controls for cadence, the universe picker. A control the engine does not read
   yet (the server's capability list) is shown greyed with "arrives with the next engine release", never active.
7. **Universe picker.** Tabs: S&P 500 · Sectors (11 chips) · My lists (from Stock lists) · Pick stocks (search with
   `kb_check_ticker`) · Exclude. A live count "N stocks".
8. **Run switcher.** In the header, the current run's name, its profile chip, and "Paper"; the menu lists every run
   with Main / Side run labels, its badge and today's change. "Add a profile" at the bottom.
9. **Badges.** "Safety nets off" (warning tone, not the red alarm) with the count; tapping lists which. "Market filter
   off". "Side run: simulated" on side runs. Shown on Home, the switcher, Positions, Results, Safety.

## 3. States

Empty (no profile yet: the picker is the first screen), loading (skeletons), error (retry, the server's refusal in
words), saving, saved (version N), refused by the server (which field and why), capability not live yet, a side
run not yet simulated ("first numbers after tonight's run"), a run with nets off, engine offline.

## 4. Accessibility

WCAG 2.1 AA. Cards are radio buttons in a radiogroup; switches are `role="switch"` with the net's name; sliders have
a number input twin; every warning is text, not colour only; focus order follows left to right; targets at least
44 px; the typed confirmation has a label and an error message; reduced motion respected.

## 5. Budgets

First-load JS at most **204,000 B** and CSS at most **18,000 B** gzip, as today. The picker and the default sheet may
be in the Onboarding chunk; the **Custom wizard and dashboard are lazy-loaded** (their own route chunk), and so is the
universe picker.

## 6. Mobile 390 px and desktop

Both designed, every screen. No horizontal scroll at 390 px except the picker's carousel if chosen.
