# Type and corner scale: the decision, the mapping, the lint

Issue #1329 (UI-11, audit 5). Status: **Design decision, shown to the owner through Product before Frontend applies
it** (the change is visible: some text gets one pixel larger). Counts below were taken on main `bfa00cf` (12 Dec 2026)
with greps over `apps/web/src` (tests excluded); they are a snapshot for the Frontend story, not a promise that the
code has not moved since.

The scales themselves do not change. They are in [`brand/design_system_v1.md`](brand/design_system_v1.md) and
`apps/web/src/v4tokens.css` L10-L17:

- **Type:** Hero 44 (60 from 761 px) · Title 28 · Heading 20 · Body 17 · Small 15 · Caption 13. Nothing below 13 in
  the interface: the design system's floor of 12 dates from v4, before #294, and moves to 13 with this decision.
- **Corners:** 8 tag · 12 input · 16 row · 24 card and sheet · pill (999 px).

## 1. The decision: 14 and 16 px are drift, not steps

**Why:** the type scale was 16 / 14 / 12 in v4 (`mobile_first_v4.md`, "Tokens") and was moved **one step up** to
17 / 15 / 13 in #294 and confirmed by Product in #307 (18 Nov 2026). The places that used the token moved; the places
that wrote the number by hand did not. So 16, 14 and 12 px are the old Body, Small and Caption, not new steps. A
14 px step between 13 and 15 would also be useless: a 1 px difference is not a visible level of hierarchy on a phone.

**So:** 16 → 17 (Body), 14 → 15 (Small), 12 → 13 (Caption), as #294 intended. Every other off-scale value maps to its
nearest step in the direction of its role (below).

## 2. The type mapping

| Found | Where (count) | Map to | Token | Notes |
|---|---|---|---|---|
| 12 px | CSS 8 (`.pill`, `.hl-count`, `.er-src`, `.row-tag` under 340 px, the chip line under 400 px), inline 9 | 13 | `--t-cap` | PAPER pill keeps its caps and tracking |
| 13 px | CSS 36, inline 49 | 13 | `--t-cap` | already on the scale; replace the literal with the token |
| **14 px** | **CSS 31 (app.css 14, strategy.css 17), inline 81** (MyLists 11, Strategy 9, Report 9, ListHistory 7, Health 6, Gate 5, Live 4, FineTune 4, others 26) | **15** | `--t-sm` | the main change: second lines, table cells, notes |
| 15 px | CSS 20, inline 21 | 15 | `--t-sm` | token instead of literal |
| 16 px | CSS 11 (`body`, `button`, `nav.topnav`, `.stockcell-text b`, `.room-text`, strategy titles), inline 2 | 17 | `--t-md` | `button` and `body` are the two that matter: every button label gets 1 px larger |
| 17 px | CSS 1 (`.card h2`) | 17 | `--t-md` | token |
| 18 px | CSS 2 (`.kb-h2`, `.kb-stepper`), inline 10 (Strategy, Onboarding, SignIn) | 20 | `--t-lg` | headings; the stepper's +/− glyph is a symbol, see exceptions |
| 20 px | CSS 1 (the accordion chevron), inline 6 | 20 | `--t-lg` | |
| 24, 26 px | inline 2 (review dialog) | 28 | `--t-xl` | |
| 28 px | inline 1 | 28 | `--t-xl` | |
| 30, 34 px | `.kb-h1` (Strategy and Fine-tune titles) | 28 | `--t-xl` | every other page title is 28; these pages are retired with UI-02 anyway |
| 42 px | `.hero` under 760 px | 44 | `--t-hero` | the hero is 44 on phones by the scale |
| 60 px | `.hero` | 60 | `--t-hero` (761 px and up) | token |
| `.7em` | the ▲/▼ before a gain or loss figure | keep | exception | a glyph sized to the figure it marks, not text |

**SVG text in charts** (`PotChart.tsx` axis and end labels, `fontSize="12"`): 13 through a class (`.axis { font-size:
var(--t-cap) }`), not an attribute. The chart's viewBox scales on phones, so the class sets the size in CSS pixels.

**What the owner will see:** second lines, table cells and notes grow from 14 to 15 px; buttons and navigation from
16 to 17; captions from 12 to 13. Line lengths shrink by about 7%. The phone's first screen loses roughly one line of
text on Home and Positions; nothing is cut off because nothing has a fixed height (the "no height animates" and
"skeleton equals content" rules already hold).

## 3. The corner mapping

| Found | Where | Map to | Token |
|---|---|---|---|
| 2 px | legend swatch (`.legend .sw`), the Boldness tick | pill | `--r-pill` (a swatch is a short line) |
| 4 px | meter, bar track, `.pbar`, sheet grab handle | pill | `--r-pill` (thin bars have round ends, as the logo's stem) |
| 4 px | `.room-role`, `.evlist li` (retired pages) | 8 | `--r-tag` |
| 6 px | `.prog`, the number-tick wash, `summary:focus-visible` | pill (bar) · 8 (wash, focus) | `--r-pill` · `--r-tag` |
| 10 px | `.kb-off-note` | 16 | `--r-row` |
| 12 px | inputs (where already 12) | 12 | `--r-input` |
| 14 px | inputs (`input`, `select`), `.meter` box, `.book-strip`, table hover row ends, `.kb-stats`, `.kb-ml-empty`, `.kb-ml-warn` | 12 (inputs) · 16 (boxes and rows) | `--r-input` · `--r-row` |
| 18 px | `.banner` | 16 | `--r-row` (a banner is a status row) |
| 20 px | `.card` under 760 px, `.levels button`, `.kb-preset`, `.kb-dock`, `.kb-ml` | 24 (cards) · 16 (selectable boxes) | `--r-card` · `--r-row` |
| 24 px | sheets, cards | 24 | `--r-card` |
| 50% | avatar stack | pill | `--r-pill` |
| 22% | company tile (`.badge`) | keep | exception: the squircle is signed off as built (#307) |
| `0`, `inherit` | resets | keep | allowed |

**Skeletons** (inline radii 6, 12, 16, 20, 24 and pill): the design system says "8 px corners on every bar" and listed
the app as different. **Rule widened instead:** a skeleton takes the corner of what it stands for: a line of text 8,
a row 16, a card 24, a chip pill. That keeps "the skeleton has the shape of the page". Inline radii on skeletons move
to classes: `.sk-line`, `.sk-row`, `.sk-card`, `.sk-chip`.

**Raw shadows:** `app.css` L230 and `strategy.css` L141 use `rgba()` directly: map to `--elev-sheet` or remove (a card
has no shadow by rule).

## 4. Breakpoints

One phone/tablet line: **760 / 761 px**. Allowed set after this change: **360, 420** (small-phone tweaks), **760 / 761**,
**1100** (the header fold of `page_map_v5.md`), **1280**.

| Found | Map to |
|---|---|
| 720 px (`app.css` L347, L404) | 760 |
| 340 px | 360 |
| 380, 400 px (header chip tweaks) | 420 (and they mostly go with the page map's shorter chip) |
| 1000 px (`strategy.css`, retired page) | 1100 |

## 5. The lint

A check that runs in the web CI job (`npm test` in `apps/web`), so it fails a pull request, not a nightly:

- **File:** `apps/web/src/tokens.lint.test.ts` (a Vitest test, no new tool or dependency).
- **CSS:** read every `*.css` under `apps/web/src` except `tokens.css` and `v4tokens.css`. Fail on any `font-size` or
  `border-radius` value that is not `var(--…)`, `0`, `inherit`, or on an `@media` width outside the allowed set.
- **TSX:** read every `*.tsx` (tests excluded). Fail on `fontSize` or `borderRadius` in a `style={{…}}` object with a
  number or a px string, and on an SVG `fontSize=` attribute.
- **Exceptions** are written next to the value: `/* token-exempt: <reason> */` in CSS, `// token-exempt: <reason>` on
  the line in TSX. The test lists the exceptions it accepted, so a review sees them. Expected exceptions after the
  mapping: the ▲/▼ glyph (`.7em`), the company tile (22%), the stepper glyph if kept.
- **Message:** the file, the line, the value and the token to use: "app.css:199 font-size 16px: use var(--t-md)".
- **Inline styles in general** (383 today) are not failed by this lint; only the two properties above. Moving layout
  out of inline styles happens with the pages it belongs to (Strategy's go with UI-02; Report's with Results).

## 6. Hand-off to Frontend

One issue: apply sections 2 to 4 (literal → token, no other visual change) and add the lint of section 5. The
"The app today" table of `brand/design_system_v1.md` stays Design's: after the Frontend story merges, Design re-runs
`gen/designsystem.py` and adds the widened skeleton rule and the 13 px floor. Check: screenshots of the eleven main pages before and after
differ only by the mapped sizes and corners (the issue's acceptance check).

## For the owner

**What changes for you:** almost nothing you would name, but the app becomes consistent. Some small grey text grows
from 14 to 15 pixels, buttons from 16 to 17, the smallest captions from 12 to 13, so everything uses the six text
sizes and five corner shapes of the design system. A check is added so new pages cannot drift again.

**Choices for you:**

1. **The 14 px text (second lines, tables, notes).**
   - A. One pixel larger, to 15 (the size the design system already chose for it). *(recommended: easier to read on
     the phone)*
   - B. One pixel smaller, to 13 (denser; more fits on a screen, but harder to read).
   - C. Keep 14 as a seventh size.
2. **When to do it.**
   - A. Now, for every page. *(recommended)*
   - B. Only on pages that are redesigned anyway (Results, Rule), leaving the rest as is.

**My recommendation:** 1A and 2A.
