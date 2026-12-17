# Page map and navigation v6

Issues #1600 (N7-1), #1601 (N7-2) and #1602 (N7-3), audit 7. Status: **built from the owner's decision of 17 Dec 2026**
(card, recorded on #1600 and #1602). Replaces [`page_map_v5.md`](page_map_v5.md); its sections on states (9) and
accessibility (10) still apply where this page says nothing new.

## 1. The owner's decision

> The iPhone tab bar is **Home · Portfolio · Rules · Safety · More**. Portfolio merges Positions (open, closed) and
> Activity; Rules holds the current rule, the rules library, stock lists and themes, with New rule as the main button
> and Describe an idea beside it; More holds Results, Settings, Help, Sign out.

And on #1602: the retired screens (the old Strategy, Fine-tune, the second My lists and Themes) and their links are
removed. One My lists and one Themes remain, inside the Rules tab.

## 2. The places

| Place | Holds | Address (first page) | Other addresses in it |
|---|---|---|---|
| **Home** | the pot, the chart, the next action, notices | `/` | |
| **Portfolio** | segments **Open · Closed · Activity** | `/positions` | `/positions?show=closed`, `/activity`, `/positions/:id` (a position) |
| **Rules** | head: **New rule** (main button) and **Describe an idea**; segments **Rules · Lists**. Rules: the current rule's card first, then experiments, tested rules, drafts, retired rules and the test budget. Lists: **My lists · Themes** | `/rule/rules` | `/rule/lists`, `/rule` (the current rule: card, level, evidence, other rules tested), `/rule/rules/new`, `/rule/rules/:id` and its steps |
| **Safety** | status, Pause buying, Sell everything, checks, halts | `/safety` | |
| **More** (phone) | Results, Settings, Help, then Sign out | `/more` | `/results`, `/settings`, `/how` |

The builder is **two taps** from any page on a phone: the Rules tab, then New rule (four before: More, Rule, Your rules,
New rule).

## 3. Each screen size

```
Phone, up to 760 px (tab bar)
  ⌂ Home   ≡ Portfolio   ⚙ Rules   ◇ Safety   ⋯ More

Tablet, 761-1099 px (one row)
  kaibo  Home · Portfolio · Rules · Safety · More ▾ (Results)        chip  ⚙ (Settings, Help, Sign out)

Desktop, 1100 px and up (one row)
  kaibo  Home · Portfolio · Rules · Safety · Results                 chip  ⚙ (Settings, Help, Sign out)
```

- Safety is a tab and a link at every size, with its dot (red: halted; amber: not running in market hours). More ▾
  carries no dot now that Safety is never folded.
- A tab is the active one on every page under it (Portfolio on `/activity` and on a position; Rules on `/rule` and in
  the builder). The phone's More is active on Results, Settings and Help.
- A tab opens the page its owner left it on in this visit (Portfolio on Activity, Rules on Lists); a tap on the tab
  that is already open goes to its first page.

## 4. Segments

Segments are links (`nav` with `aria-current="page"` on the current one), so each has its own address: the back
button, a reload and a shared link land on it.

| Tab | Segments | Addresses |
|---|---|---|
| Portfolio | Open · Closed · Activity | `/positions` · `/positions?show=closed` · `/activity` |
| Rules | Rules · Lists | `/rule/rules` · `/rule/lists` (inside it: My lists · Themes, `?themes=1`) |

The current rule's page (`/rule`) has "‹ Rules" at the top.

## 5. Old addresses

Each redirects with `replace`; the query string is kept.

| Old | New |
|---|---|
| `/portfolio` | `/positions` |
| `/rules`, `/rules/lists` | `/rule/rules`, `/rule/lists` |
| `/strategy`, `/strategy/*` (retired Strategy, Fine-tune) | `/rule/rules` |
| `/rule/retired`, `/rule/retired/*` (retired Strategy, Fine-tune, `?lists=1`) | `/rule/rules` |
| `/trades`, `/tape`, `/holdings`, `/trades/:id` | `/positions`, `/activity`, `/positions`, `/positions/:id` (unchanged) |
| `/report`, `/gate`, `/health` | `/results`, `/rule#evidence`, `/safety` (unchanged) |

## 6. Page titles

`Portfolio · kaibo · paper` on Open, Closed and Activity; `Rules · …` on the library and Lists; `Rule · …` on the current
rule; Results, Safety, Settings, Help and More as before. Home keeps the app's own title.

## 7. Removed (#1602)

The retired day rules' pages and every link to them: Strategy, Fine-tune and their My lists and Themes
(`pages/Strategy.tsx`, `FineTune.tsx`, `StrategyShared.tsx`), the Results fold "Retired day-rule pages"
(`pages/Report.tsx`), the Rule fold "Retired day-rule settings", the Settings table "Retired day rules", the Safety card
"Day scan (retired dip rule)" and the library row "Dip rule · SPY late-day rule". The list editor's styles moved to
`pages/lists.css`. "Other rules tested" (the ten-year verdicts) stays on the current rule's page.

## 8. Not in this change

- A "Rules" row on Home's visible part (proposed in #1600): Home is being reworked in another lane; the tab makes the
  builder two taps away without it.
