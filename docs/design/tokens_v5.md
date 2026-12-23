# Spacing, motion, layer and shadow tokens: the decision, the mapping, the lint

Issue #1668 (D7-9), audit 7. The sequel of `type_shape_scale.md`, which did the same for type and corners (#1329,
#1371). Design spec for Frontend; nothing in `apps/web` is changed here. Status: **proposed**, needs the stakeholder's
approval through Product before Frontend builds it. Measured on main at 2dcaf775 (17 Dec 2026).

Promise to the owner: no screen changes beyond a gap or a padding moving by 2 px to the nearest step of the 4 px grid,
and timings moving by at most 50 ms to the nearest named speed. The screenshots before and after each batch are compared.

## 1. The decision: 6, 10, 14, 18 and 22 px are drift, not steps

The spacing tokens `--sp-1 … --sp-12` (`v4tokens.css`) are used **0 times**; 568 CSS declarations and 292 inline
numbers write px instead. Counted in `apps/web/src/**/*.css` (margin, padding, gap, inset, top/right/bottom/left):

| Value | Uses | On the 4 px grid? |
|---|---|---|
| 8 | 130 | yes, `--sp-2` |
| 12 | 115 | yes, `--sp-3` |
| 4 | 85 | yes, `--sp-1` |
| **10** | 82 | no |
| 16 | 68 | yes, `--sp-4` |
| **6** | 62 | no |
| **14** | 60 | no |
| 2 | 42 | hairline, see below |
| 20 | 42 | yes, `--sp-5` |
| 1 | 37 | hairline |
| 3, 5, 7, 13, 15, 26, 4.5, 5.5, 6.5 | 34 together | no |
| 24 | 14 | yes, `--sp-6` |
| **18** | 14 | no |
| **22** | 7 | no |
| 28, 32 and larger | 15 together | 32 is `--sp-8`; the rest are layout sizes |

The scale stays what `brand_system_v1.md` and `mobile_first_v4.md` say: **4, 8, 12, 16, 20, 24, 32, 48** (`--sp-1` to
`--sp-12`, names unchanged). One step is added for the 1 and 2 px nudges that are optical, not rhythm:

| Token | Value | Use |
|---|---|---|
| `--sp-hair` | 2px | Optical nudges only: a glyph's baseline, a ring's offset, an avatar stack's overlap. Not a gap between blocks. |

A literal `1px` stays allowed in `inset` and borders (a hairline). Values of 40 px and more in these properties are
layout sizes (the header, the tab bar, a dock's lift) and use the size tokens (`--topbar`, `--tab-item`, `--row`,
`--btn`, `--tap`) or a `calc()` of them.

## 2. The spacing mapping

Every off-grid value goes to the nearest step. A value exactly between two steps (6, 10, 14, 18, 22) follows one rule:

- **Between blocks** (`gap`, `row-gap`, `column-gap`, `margin`, and `padding` of a card, a section or a page): **up**.
  6 → 8, 10 → 12, 14 → 16, 18 → 20, 22 → 24. The page gets a little more air; nothing gets smaller.
- **Inside a control** (`padding` of a button, chip, tag, input, segment, tab item, or of a row whose height is set by a
  `min-height`): **down**. 6 → 4, 10 → 8, 14 → 12, 18 → 16, 22 → 20. The control keeps its height (its `min-height`
  of 44 / 48 / 52 px still sets it) and its text keeps its room.
- Odd values: 3 → 4, 5 → 4, 7 → 8, 13 → 12, 15 → 16, 26 → 24, 28 → 24 (between blocks: 32), halves to the nearest
  step. 1 and 2 stay (hairline, `--sp-hair`).

Expected outcome: 0 spacing literals in CSS outside `tokens.css` and `v4tokens.css`, and the exceptions written on
their line (section 6).

**Inline styles in TSX** (474 `style={{…}}` blocks, 292 spacing numbers; most in Strategy 43, Report 33, Health 27,
MyLists 26; Strategy and the second My lists are being removed by #1771, which takes their share with them). Most of
them are the same three patterns, so a few utility classes in `app.css` replace them:

| Class | Is | Replaces |
|---|---|---|
| `.stack-1` … `.stack-6` | `display: flex; flex-direction: column; gap: var(--sp-n)` | `style={{ display: "flex", flexDirection: "column", gap: 8 }}` |
| `.row-1` … `.row-4` | `display: flex; align-items: center; gap: var(--sp-n)`; `.row-wrap` adds `flex-wrap: wrap` | `style={{ display: "flex", alignItems: "center", gap: 6 }}` |
| `.mt-0`, `.mt-2`, `.mt-3`, `.mt-4`, `.mt-6` | `margin-top: var(--sp-n)` | `style={{ marginTop: 12 }}` |
| `.t-cap`, `.t-sm`, `.t-md`, `.t-lg`, `.t-xl` | `font-size: var(--t-…)` (and the step's line height) | the 200 inline `fontSize: "var(--t-…)"` |
| `.t-2`, `.t-3` | `color: var(--text-2)`, `var(--text-3)` | inline second- and third-level colour |

An inline style that is left is one that depends on data (a width from a value, a colour from a symbol); it uses
`var(--sp-n)` where it sets spacing.

## 3. Motion: five speeds, four curves

About 22 different durations are written today (counted from `transition` and `animation` in the CSS: 150 ms x4,
180 x1, 200 x16, 240 x1, 250 x6, 300 x9, 320 x1, 350 x5, 400 x2, 450 x1, 500 x1, 600 x5, 680 x3, 800 x1, 900 x4,
1100 x2, 1600 x1, 2000 x2, 4000 x1; plus 0 s in reduced-motion rules), against 28 uses of `--d-*`.

**Interface speeds** (everything a tap causes):

| Token | Value | Use | Takes the literals |
|---|---|---|---|
| `--d-fast` | 120ms | press, select, a page leaving, a fade out | 100 – 160 ms |
| `--d-base` | 200ms | fades, colour changes, number tick, tab change, back | 161 – 220 ms |
| `--d-move` | 240ms | a page pushed forward, a sheet closing (`--d-sheet-out` becomes its alias) | 221 – 280 ms |
| `--d-slow` | 320ms | a sheet opening (`--d-sheet` becomes its alias), the shared tile, a chart morph | 281 – 450 ms |
| `--d-spring` | 440ms | a spring settle with `--ease-spring` (#1711) | springs only |

**Signal and data speeds** (named once, each for one thing; no other use):

| Token | Value | Use |
|---|---|---|
| `--d-point` | 180ms | the chart point's pop (exists) |
| `--d-wash` | 560ms | the number tick's colour wash fading out |
| `--d-glow` | 600ms | the glow between tabs; 900 ms from sign-in to Home becomes `calc(var(--d-glow) * 1.5)` |
| `--d-drift` | 16000ms | the glow's slow round about its place (`light_beige.md`) |
| `--d-draw`, `--d-grow` | 2500ms, 1650ms | the pot chart's draw, once per app start (#1772) (exist) |
| `--d-breathe` | 1600ms | the skeleton loop (exists as a literal in `kb-breathe`) |
| `--d-pulse` | 2000ms | the live dot's loop |
| `--d-logo` | 4000ms | the logo's idle hop (its loop is an open owner question, D7-17 in #1680) |

Literals from 451 to 1100 ms that are none of the above (500, 680, 800, 1100) are looked at one by one in the batch
that touches them: each becomes `--d-slow` or one of the named signals. None may become a new speed without Design.

**Curves:** `--ease` (entering), `--ease-out` (leaving), `--ease-pop` (the point) and `--ease-spring` (#1711). The three
literal `cubic-bezier`s and every `ease`, `ease-in-out` or `linear` keyword in a UI transition use these; `linear`
stays allowed for loops (the breathe and the pulse) and for progress.

## 4. Layers and shadows

Seven z-index literals today, one meaning each. Named, in order:

| Token | Value | Today |
|---|---|---|
| `--z-behind` | -1 | the glow (`body::before`), the tick's wash, the chip's ring |
| `--z-raised` | 5 | the rule builder's step bar (`rules.css`) |
| `--z-haltbar` | 9 | the sticky halt bar |
| `--z-header` | 10 | the sticky header |
| `--z-dock` | 15 | the floating dock |
| `--z-tabbar` | 20 | the tab bar |
| `--z-menu` | 30 | the header's More menu |
| `--z-sheet` | 50 | sheets and the skip link |
| `--z-toast` | 60 | the toast (new, `polish_p3_v5.md`, D7-19): above a sheet, so a sheet's own save confirms |

Shadows: `--elev-sheet` (exists) for sheets, the menu and the dock, and one new `--elev-1: 0 8px 24px rgba(0, 0, 0, .4)`
for the chart tooltip. The focus and selection rings drawn with `box-shadow: 0 0 0 2px …` are rings, not elevation;
they use `--focus` or the surface token they cut out and stay as they are.

**Colour aliases** (13 pairs such as `--ink` / `--text`): not changed in this story. New code uses the v4 names, as
`v4tokens.css` already says; renaming the rest is not worth the diff.

## 5. Order of the batches (screen by screen)

One pull request per batch, each with screenshots of its screens at 390 x 844 and 1440 x 900 before and after, light
and dark. Rebase between batches; several teams change pages today.

1. Tokens and utility classes (`v4tokens.css`, `app.css` utilities) and the lint in ratchet mode (section 6). No screen changes.
2. The shell: header, tab bar, halt bar, sheets, menu (`app.css` top half).
3. Home and its components (`potchart.css`, holdings).
4. Portfolio: Open, Closed, Activity, and a position.
5. Rules: Rules, Lists, the rule builder (`rules.css`).
6. Safety and the controls.
7. More, Results, Settings, Help, sign-in and start.
8. The lint switched from ratchet to zero.

## 6. The lint

Extend `apps/web/src/tokens.lint.test.ts` (#1371); no new tool.

- **CSS:** fail on a px literal in `margin*`, `padding*`, `gap`, `row-gap`, `column-gap`, `inset*`, `top`, `right`,
  `bottom`, `left` other than `0`, `1px` (in `inset` only) and `var(--…)` or `calc()` / `max()` / `min()` built from
  tokens and `env()`. Fail on a duration in `transition*` and `animation*` that is not `var(--d-…)` or `0s`, on a
  `cubic-bezier(` outside the token files, on a `z-index` that is not `var(--z-…)`, and on a `box-shadow` with an
  offset or blur (a ring, `0 0 0 Npx`, is allowed).
- **TSX:** fail on `margin*`, `padding*`, `gap`, `rowGap`, `columnGap` in a `style={{…}}` with a number or a px string
  (0 allowed), and on `transition` / `animation` strings with a literal duration.
- **Ratchet while the batches run:** the test holds the count of literals per file, as measured at the start
  (`tokens.baseline.json`, written by the test with `UPDATE_BASELINE=1`). A file may go down, never up, and a file not in
  the list must have none. Batch 8 empties the list and deletes it.
- **Exceptions** as today: `token-exempt: <reason>` on the line, listed by the test. Expected: the logo's drawn
  geometry, the company tile's fitted initials, the chart's axis offsets.
- **Message:** "app.css:274 padding 6px 16px: use var(--sp-1) var(--sp-4) (inside a control: down)".

## For the owner

1. Approve: 6, 10, 14, 18 and 22 px are not steps; between blocks they round up, inside controls down.
2. Approve the five interface speeds (120 / 200 / 240 / 320 ms and the 440 ms spring).

## Progress

- Batch 1 (#1820, 18 Dec): tokens, utility classes, ratchet lint.
- 21 Dec (D7-9 batch "lazy screens"): every stylesheet that loads with its own page, and the inline styles of ten
  components and pages no open pull request touches: `rules.css`, `rule.css`, `results.css`, `notices.css`,
  `ruletrack.css`, `bars.css`, `headlines.css`, `earnings.css`, `since.css`, `resultchart.css`; MfaCard, PushCard,
  ReconcileAccept, Skeleton, Onboarding, Controls, ListHistory, Member, CodeEntry, PotChart's table button. Mapped by
  section 2 (gap and margin up, a control's padding down, offsets to the nearer step, ties down). The selected choice
  tile and level card (`rules.css`, `rule.css`) drew their 2 px frame by a 2 px border and 1 px less padding; they now
  keep the 1 px border and add a 1 px inset ring, so the text does not move when one is chosen.
  Not yet: `app.css` and the other first-load stylesheets (the first-load CSS is over its 18.0 kB budget on main until
  #1860 lands, and a token is longer than a literal), `lists.css` (open #1844, #1851), and the inline styles of pages
  open pull requests change. The baseline is regenerated (`UPDATE_BASELINE=1`), so an open pull request that adds a
  literal to one of these files now has to use the token on rebase. `app.css` (357 after #1848 and #1849, re-based by
  #1865) comes down in the next batch, on top of #1860, which moves part of it out and frees first-load CSS room.
