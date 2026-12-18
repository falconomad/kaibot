# Page map and navigation v5

> **Replaced by [`page_map_v6.md`](page_map_v6.md)** (the owner's decision of 17 Dec 2026, #1600).

Issue #1322 (UI-04, audit 5). Status: **Proposal, waits for the owner's approval through Product.** Frontend builds
the full map only after approval. One interim step needs no approval and is a separate Frontend issue, #1347.

Replaces the "Navigation" section of [`mobile_first_v4.md`](mobile_first_v4.md) once approved. Words follow
[`content_guide.md`](content_guide.md). Sources: audit 5 report sections 5.1, 5.10 and 7.1; screenshots `d_home`,
`t_home`, `p_more`, `p_settings`, `d_home_details` in `audit5/shots/` (workspace); `apps/web/src/components/Shell.tsx`
(`NAV`, `TABS`, `UNDER_MORE`), `pages/More.tsx`, `main.tsx`, `app.css` L529-L545.

## 1. What is wrong today

```
Desktop top bar (8):  Home · Positions · Activity · Report · Go / no-go · Engine · Strategy · Run & settings
Desktop footer:       New run · Sign out
Phone tabs (5):       Home · Positions · Activity · Engine · More
Phone More:           [two meters] Report · Go / no-go · Strategy · Run & settings · How kaibo decides · New run · Sign out
Only by link:         How kaibo decides (desktop), Fine-tune, My lists, position detail
```

- Eight equal destinations in the order the engine was built, three about retired rules.
- Pause and Sell everything sit in the second of ten cards on "Run & settings".
- "How kaibo decides" is not in the desktop navigation.
- "New run", which sells every stock, is a footer link beside "Sign out" (UI-01, #1319).
- From 761 to 1279 px the header wraps to three rows (logo; eight links; the chip): about 175 px on an 820 px tablet.

## 2. The seven destinations

Named for what the owner wants to know or do.

| Page | Answers | Holds | Replaces | Address |
|---|---|---|---|---|
| **Home** | How much, compared with what, anything wrong, what next | pot, change, the same amount in SPY, next action, chart, movers, one notices row, the experiment row | Home | `/` |
| **Positions** | What do I hold | table on desktop and tablet, rows on phones; Open / Closed; by sector | Positions | `/positions` |
| **Activity** | What did kaibo do | decisions and orders, one row per order | Activity | `/activity` |
| **Results** | How has it done | week / month / since the start; against SPY; week by week; what helped and hurt; against the test; downloads (`results_page.md`, #1321) | Report; the performance half of Go / no-go | `/results` |
| **Rule** | What does kaibo follow and what can I change | the rule card, the level, what is locked, what happens next, evidence, other rules tested, how kaibo decides (`rule_page.md`, #1338) | Strategy, Fine-tune, My lists, Go / no-go, How kaibo decides | `/rule` |
| **Safety** | Is it running and safe; stop it | one status sentence; **Pause buying**; **Sell everything and end the run**; the five checks; recent halts; Technical details | Engine; the controls from Run & settings | `/safety` |
| **Settings** | How the app behaves for me | Appearance (theme, motion), This device (install), People (invites), Sign-in (two-factor), Runs (this run, history, **Start over…**), Account (sign out) | Run & settings; New run | `/settings` |

**Help** is not a destination of its own: it is the page "How kaibo decides" (`/how`, kept) with the glossary of
`content_guide.md` section 9 added at its end. It is reached from the Rule page's card, from More on phones and from the
account menu on desktop.

**Two-step rule:** every page is at most two steps from any other, on every width (matrix in section 6).

## 3. Desktop, 1100 px and up: one row, 72 px

```
┌──────────────────────────────────────────────────────────────────────────────────────────────────────────┐
│ kaibo [PAPER]   Home  Positions  Activity  Results  Rule  Safety•        [● All good · market closed] (⚙)│
└──────────────────────────────────────────────────────────────────────────────────────────────────────────┘
```

- Height 72 px (unchanged), one row, wordmark 28 px tall (unchanged).
- Six text links, 17 px / 500, 44 px tall, 16 px apart. Active: text colour plus the 6 px point under the label (two
  cues, as the tab bar). Resting: third-level colour.
- **Safety** carries the same dot as the phone tab: red while halted, amber while kaibo is not running in market hours.
- **The chip** keeps its place and links to Safety. Words from `content_guide.md` section 6 ("All good · market
  closed", "Checking…", "Not running", "Halted").
- **(⚙) the account menu**, a 44 px icon button with the label "Settings and help" for screen readers. It opens a small
  menu (the design system's sheet on phones, a popover from 761 px): **Settings**, **Help: how kaibo decides**,
  **Sign out**. Focus moves into it; Escape closes it and returns focus.
- **The footer** loses "New run" and "Sign out": `Paper trading only · simulated money · Help`. The claim "times ET
  (CET in brackets)" goes; the time rule is in `content_guide.md` section 4.

## 4. Tablet and small desktop, 761 to 1099 px: one row, 64 px

```
┌────────────────────────────────────────────────────────────────────────────────┐
│ kaibo [PAPER]  Home  Positions  Activity  Results  More ▾      [● All good] (⚙) │
└────────────────────────────────────────────────────────────────────────────────┘
                                                    More ▾ ┌──────────┐
                                                           │ Rule      │
                                                           │ Safety •  │
                                                           └──────────┘
```

- One row at every width from 761 px. At 820 px the header is **64 px** (the issue's check: at most 72).
- The first four links show; Rule and Safety fold into **More ▾**, a popover menu with the same items and the same
  active cue. When the current page is in the menu, the More label shows it: "Rule ▾". If Safety carries a dot, More
  carries it too.
- The chip drops its second part ("All good", "Halted", "Not running", "Checking…") and keeps its link to Safety, so a
  halted owner is one tap from the controls.
- The fold is set by breakpoint, not measured at run time: fewer moving parts, and the same words fit in every
  language we use (English only).
- The 720 px rules in `app.css` (L347, L404) move to 760 so there is one phone/tablet line (with #1329).

## 5. Phone, up to 760 px

```
┌──────────────────────────────────────────┐
│ kaibo [PAPER]          [● All good · closed]│   56 px, one row (unchanged)
├──────────────────────────────────────────┤
│                                          │
│                 page                     │
│                                          │
├──────────────────────────────────────────┤
│  ⌂        ≡          ≣         ◇•      ⋯  │   tab bar, 76 px with safe area
│ Home  Positions  Activity   Safety   More │
└──────────────────────────────────────────┘
```

Tabs: **Home · Positions · Activity · Safety · More**. Engine becomes Safety, same icon family, same dot.

**More** (the page, `/more`):

```
More
┌──────────────────────────────────────────┐
│ Results        How it has done, week by week   >│
│ Rule           What kaibo follows; your level  >│
│ Settings       Appearance, people, sign-in, runs >│
│ Help           How kaibo decides, and the words >│
└──────────────────────────────────────────┘
Sign out
```

- The two meters at the top of More today ("Day vs stop", "Run drawdown") go: one is a retired-rule figure (W4-02),
  the other becomes the "below peak" view of the chart (#1331) and a line on Rule and Safety.
- The run picker leaves More and goes to Settings › Runs (section 7).
- "New run" leaves More (UI-01).
- More stays the active tab on Results, Rule, Settings and Help (`UNDER_MORE`).

## 6. Reachability: at most two steps

From any page: Home, Positions, Activity are one step everywhere. The rest:

| To | Desktop ≥1100 | Tablet 761–1099 | Phone |
|---|---|---|---|
| Results | 1 (link) | 1 (link) | 2 (More › Results) |
| Rule | 1 (link) | 2 (More ▾ › Rule) | 2 (More › Rule) |
| Safety | 1 (link, or the chip) | 1 (the chip) or 2 (More ▾) | 1 (tab, or the chip) |
| Settings | 2 (⚙ › Settings) | 2 (⚙ › Settings) | 2 (More › Settings) |
| Help | 2 (⚙ › Help) | 2 (⚙ › Help) | 2 (More › Help) |
| Pause buying / Sell everything | 1 + the button on Safety | 1 (chip) + button | 1 (tab) + button |
| Start over… | 2 + Settings › Runs | same | same |

A halt is at most two taps from "Pause buying" on a phone: the red halt bar (every page) opens Safety, whose first
block is the two controls.

## 7. Where things move

| Thing | Today | After |
|---|---|---|
| Pause entries, Flatten and stop | Run & settings › Controls (card 2 of 10) | **Safety**, first block under the status sentence; renamed "Pause buying", "Sell everything and end the run…" (#1323) |
| The level drop-down | Run & settings › Controls | **Rule** › What you can change › "Change level" sheet (#1338, R2) |
| "The levels" table | Run & settings | Rule (the Change level sheet shows the three levels) |
| This run (status, start date, scheduled change) | Run & settings, first card | Settings › Runs, as sentences: "This run started on Mon 16 Nov with $95,000 at Hunter." |
| All runs, run picker | Run & settings; More (phone); header (desktop) | Settings › Runs. While a past run or a replay is shown, a slim row under the header on every page: "Looking at: replay of 2025 · Back to the live run" |
| New run | footer, More, Run & settings (blue button) | Settings › Runs › **Start over…** (a plain row, destructive sheet; #1319) |
| How kaibo decides | More (phone); Home › Details (desktop) | Help (⚙ menu, More) and the Rule card's link |
| Go / no-go | its own page | Rule › Evidence and Other rules tested; Results › Against the test |
| Strategy, Fine-tune, My lists | own pages | Rule › "Retired day-rule settings (do not affect trading)" row, or removed (owner's choice in #1320 / #1337) |
| Theme, motion, install, invites, two-factor | Run & settings | Settings, in that order under four headings |

Settings after the move (phone, each section one card):

```
Settings
Appearance      Theme: Dark ▾ · Reduce motion ( )
This device     Install kaibo on this phone
People          Invite someone · 2 invites open
Sign-in         Two-factor sign-in: on
Runs            This run started Mon 16 Nov · $95,000 · Hunter
                All runs (3) >          Start over… >
Account         Signed in as … · Sign out
```

## 8. Old addresses

Each old address redirects with `replace`, as `/trades` and `/tape` do today; the query string is kept.

| Old | New |
|---|---|
| `/report` | `/results` |
| `/gate` | `/rule#evidence` |
| `/strategy` | `/rule` |
| `/strategy/fine-tune` | `/rule` (while the retired pages exist: `/rule/retired/fine-tune`) |
| `/health` | `/safety` |
| `/start` | unchanged when no run exists; with a run in progress it opens on the step-0 warning of #1319 |
| `/how` | unchanged (Help) |

`routes.test.ts` covers each row. Page titles (`document.title`) follow the new names.

## 9. States of the navigation

| State | Desktop / tablet | Phone |
|---|---|---|
| Loading (no answer yet) | chip "Checking…", grey dot, no Safety dot | same; no tab dot |
| Halted | chip red "Halted"; Safety link and More ▾ carry the red dot; the red halt row on Home and Safety | red halt bar on every page; Safety tab red dot |
| Not running, market hours | chip amber "Not running"; amber dot on Safety | amber dot on the Safety tab |
| Offline (device) | the existing offline strip under the header | same |
| Past run or replay shown | "Looking at" row under the header | same |
| Member (not owner) | Home, Positions, Activity, Results, Rule (read-only); no Safety, no Settings beyond Appearance and Sign-in (waits for #896) | tabs: Home, Positions, Activity, More |

## 10. Accessibility

- `nav` with `aria-label="Main"`; the active link has `aria-current="page"`.
- More ▾ and ⚙ are buttons with `aria-expanded` and `aria-haspopup="menu"`; items are links; arrow keys move, Escape
  closes and returns focus. No link inside a button and no button inside a link (fixes the three cases in 7.6 of the
  audit).
- Dots are never the only cue: the Safety link's accessible name becomes "Safety, halted" or "Safety, not running".
- Every target 44 px; the tab bar's items 48 px.

## 11. Hand-off to Frontend (after approval)

Tokens and components only from the design system: header heights 56 / 64 / 72; `--t-md` for links; the tab bar
as built; the sheet on phones and a popover from 761 px (a new component: "menu", same surface, corner 16, hairline,
`--elev-sheet` shadow). Files: `components/Shell.tsx` (NAV, TABS, UNDER_MORE, footer), `pages/More.tsx`, `main.tsx`
(routes and redirects), `app.css` L529-L545, `routes.ts`, `routes.test.ts`. The Results and Rule pages, Safety's
controls and Settings' new order are their own stories (#1321, #1338, #1323, #1319).

## For the owner

**What changes for you:** fewer, clearer pages. Seven places instead of eight, named for what you want to know:
Home, Positions, Activity, **Results** (how it has done), **Rule** (what kaibo follows and your level), **Safety**
(is it running, and the two stop buttons), **Settings**. "Pause" and "Sell everything" move from the middle of the
settings page to the top of Safety, one tap from the red halt bar. "Start over" leaves the footer and lives only in
Settings. On a tablet the header becomes one slim row.

**Choices for you:**

1. **Page names.**
   - A. Results · Rule · Safety. *(recommended: short, plain, each says what it answers)*
   - B. Performance · Strategy · Controls (the words other apps use).
   - C. Keep Report and Engine, rename only Go / no-go and Strategy.
2. **The fourth phone tab.**
   - A. Safety (the stop buttons one tap away). *(recommended)*
   - B. Results (how it has done one tap away; Safety still one tap through the status chip).
3. **Settings on desktop.**
   - A. A gear icon at the right, with Help and Sign out. *(recommended: keeps the row short)*
   - B. "Settings" as a seventh text link.

**My recommendation:** 1A, 2A, 3A. In the meantime, without waiting for you, Frontend will put "How kaibo decides"
in the desktop navigation and make the tablet header one row (no names change).
