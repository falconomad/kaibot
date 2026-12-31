# Page transitions and page-shaped skeletons (v5)

Issues #1660 (D7-1) and #1669 (D7-10), audit 7. Design spec for Frontend; nothing in `apps/web` is changed here.
Written on 17 Dec 2026 against PR #1772 (kept tab pages, one Suspense above the page area, navigations as transitions,
the pot chart drawn once per app start), which Frontend builds on. Status: **proposed**, needs the stakeholder's
approval through Product before Frontend builds it.

What stays as it is: the motion rules of `brand/design_system_v1.md` ("Motion") and `mobile_first_v4.md` ("Motion"):
only `transform` and `opacity` move, the top bar and the tab bar never move, no data motion loops, reduced motion turns
everything off. This spec adds direction, an exit, one shared element, and a skeleton per page.

## 1. Page transitions (D7-1)

### What the user sees

| Navigation | Leaving page | Arriving page | Total |
|---|---|---|---|
| **Tab to tab** (Home, Portfolio, Rules, Safety, More, and the segments Open / Closed / Activity, Rules / Lists) | fades out, 120 ms, `--ease-out` | fades in with a 4 px rise, 200 ms, `--ease` (today's `kb-in`) | 200 ms |
| **Forward** (a row opens its detail: a position, a rule card, Results from More) | moves 8 px left and fades out, 120 ms, `--ease-out` | slides in from 24 px right and fades in, 240 ms, `--ease` (today's `kb-push`) | 240 ms |
| **Back** (browser or swipe back, the page's own back link, a tab tapped while on a detail page of that tab) | slides 24 px right and fades out, 200 ms, `--ease-out` | comes in from 8 px left and fades in, 200 ms, `--ease` | 200 ms |
| **Shared tile** (forward and back between a holding row and its position page) | the company tile and the ticker beside it move and scale from the row to the page header (and back) | | 320 ms, `--ease` |

- **Direction comes from the history, not from the address depth.** Today `navKind` (Shell.tsx) calls any address with
  two or more parts a push, so Back from `/rule/rules/x` to `/rule/rules` slides in from the right like a push. The new
  rule: compare the history index of the new entry with the old one (React Router keeps it in `window.history.state.idx`).
  Lower = back; higher with a deeper or different detail address = forward; a change between two kept tab pages = tab,
  whatever the index says. A `replace` navigation (a redirect, a segment that rewrites the query) does not animate.
- **Only the page area moves.** The header, the halt bar, the tab bar and any open sheet are outside the animated area:
  give the page area `view-transition-name: kb-page` and switch the root's own animation off
  (`::view-transition-old(root), ::view-transition-new(root) { animation: none }`).
- **Taps are never held up.** A View Transition draws an overlay over the page while it runs; set
  `::view-transition { pointer-events: none }` so a tap goes to the live page underneath. This matters on Safety: Pause
  buying and Sell everything must answer the first tap, also mid-transition. A new navigation during a transition skips
  the running one to its end (the browser does this; nothing to build).
- **Shared tile, where cheap:** only the company tile (`StockBadge`) and the ticker text, named `kb-tile-<SYMBOL>` and
  `kb-sym-<SYMBOL>` on the tapped row and on the position page's header. Not the whole card: a card that grows into a
  page (Robinhood's pattern) needs the detail laid out at the row's size first, which is not cheap here. Rules:
  - a name may exist once on the shown page: Home's holdings and Portfolio's rows are separate pages, and the hidden
    one is inside `<Activity mode="hidden">` (`display: none`), so it is not captured. If a page ever lists the same
    symbol twice (Activity lists a symbol per order), that page does **not** set the names;
  - the name goes on the row only while the navigation runs (set on press, cleared after), so a long list does not
    carry hundreds of names;
  - a position opened from Activity, a link or a deep link has no shared tile: it uses the plain forward slide.
- **Live figures** are captured as pictures for at most 320 ms; a tick that lands in that time shows when the
  transition ends. Accepted.

### How to build it (for Frontend)

- React 19.3.1 in the repo exports `ViewTransition` and `addTransitionType` (checked with Node on 17 Dec 2026), and
  #1772 already makes every navigation a transition. Wrap the page area that `KeptPages` renders in one
  `<ViewTransition>`, and map transition types to classes: `default="none"` plus
  `update / enter / exit` = `{"nav-tab": "kb-tab", "nav-forward": "kb-fwd", "nav-back": "kb-back"}`. The `<Activity>`
  visible/hidden switch of a kept page counts as its enter and exit.
- Add the type in the navigation itself (a small wrapper around `navigate` and the tab and row links, calling
  `addTransitionType` inside the transition), from the index rule above.
- Keyframes in CSS, transform and opacity only, durations from tokens: `--d-fast` 120 ms (leave), `--d-base` 200 ms
  (tab in, back), `--d-move` 240 ms (forward in) and `--d-slow` 320 ms (the tile), as named in `tokens_v5.md` (#1668).
- **Fallback** where the browser has no same-document View Transitions: keep today's `kb-in` / `kb-push` entrance, with
  `data-nav` taken from the same index rule (so Back no longer slides in from the right). No exit animation there.
- **Reduced motion** (the device setting, and the app's own switch where it sets the same media rule): no View Transition
  at all, pages swap at once, as today.
- **Size:** no new package. The wrapper and the type helper are expected under 1 kB gzip; first-load JS must stay
  at or under 204,000 B gzip (it is 200.7 kB with #1772). The keyframes are CSS.
- **Checks to add:** a DOM test that Back from `/rule/rules/x` sets the back type and tab-to-tab sets the tab type; a
  Chromium check that the header and tab bar have no running animation during a navigation, that a tap on Pause
  buying 50 ms after a navigation reaches the button, and that with reduced motion `document.getAnimations()` is empty.

### Signing in and out (owner, 24 Dec 2026)

Built in `apps/web/src/lib/door.ts` and `navtransitions.css`; the phone app fades its pages the same way.

| Moment | What the user sees | Time |
|---|---|---|
| **Sign out**, at the tap | the page dims at once; after 320 ms "Signing out…" shows under it, or why it did not work | until the session has ended |
| **Sign out**, then | the dashboard steps back and fades, sign-in's light sweeps in, the card rises | 240 ms, then 440 ms |
| **Email to code to authenticator code** | the card stays where it is, its words cross-fade and its height follows | 240 ms |
| **Sign in** | the card stays, "Checking…", until the server has answered; then it lifts away, its light fades, and the dashboard is there. No loading page between | 440 ms |

A tapped Sign out also resets the address, so the next sign-in opens Home. Reduced motion: the same pages, without the motion.
The e-mail's link starts a new page load in the browser, so it has the start's own frame, not this movement.

## 2. Skeletons per page (D7-10)

### When a skeleton shows

1. **Never on a tab switch to a page already visited**: #1772 keeps those pages mounted.
2. **Not when the last visit's figures are on the phone** (owner, 17 Dec 2026): the page shows them with
   "as of HH:MM · updating" instead.
3. **On a cold start at an address** (reload, deep link, launch from the home screen) and on a page's **first** data
   load: the shell stays (header and tab bar drawn, Frontend's m37-d story) and the page area shows that page's own
   skeleton.
4. **Only after 300 ms.** A page whose code and first data arrive within 300 ms shows no skeleton at all: the page area
   stays empty for that moment (or the previous page stays, on an in-app navigation). Once shown, the real content
   replaces the skeleton with the normal 200 ms fade; nothing else moves, because the skeleton has the page's shape.
5. A card that loads on its own inside a drawn page (an evidence table, a price chart) uses a skeleton of that card's
   height, never the word "Loading…". Today's plain "Loading…" paragraphs on Safety (LLM budget, Controls) become two
   `.sk` lines. A button that is busy keeps its label ("Older" becomes "Loading…" on the button: allowed, it is a
   button state in `design_system_v1.md`).
6. An empty result is never a skeleton left running: the page's `<Empty>` sentence takes its place.

### Nothing moves while a page loads (owner, 24 Dec 2026)

"There shouldn't be any layout shifts while loading." Every part of a page has its place before its answer is here:

1. **One known part**: a grey block of its own height (`.sk`), in the place where it will be.
2. **A part that may or may not come** (Home's lines, a note on Safety): `Reserve` keeps the height it had the last time on
   this device, only while its answer is on its way. An answer with nothing in it gives the space back at once.
3. **Several such parts one under the other**: `InOrder`. Each shows once it and all above it are complete; one grey block
   stands for the rest; no part holds the others for more than 4 s. In a list of groups, a group waits for the ones above.
4. **A page's first figures** (Home): asked for together, drawn together, after 2.5 s at the latest. The last visit's figures
   stay, under their time, until all the new ones are here.
5. **A line that comes and goes** ("updating", "loading") sits beside something, never on a line of its own above content.
6. **The footer** is not drawn while anything above it is still grey.
7. `content-visibility` with a guessed height is for rows far below the first screen only.
8. **A line of words that is on its way** (the extended-hours estimate, a stock's name): the same lines in grey, as long as
   the longest answer (`.ext-pot`, `.sk-t`; phone: `Ghost`, `Kept`), each a bar of its own: 0.72 x the text's size in the middle
   of its line, so two lines never read as one block. It keeps its height with and without an answer.
9. **A company logo**: a grey tile until the picture is drawn (`.badge.wait`; phone: `CompanyTile`). The ticker's letters are
   only for a stock with no logo, never a stand-in that a logo then replaces.
10. **A page of several lists** (Rules): drawn once, whole. Until then the same groups in grey, each as long as the last time on
    this device (`lib/rulesshape.ts`, 4 s at most).

11. **A sheet whose answers come after it opens** (a stock's): `hold` on `Sheet`, on web and phone. It stands on the bottom of the
    screen, so whatever grows in it pushes its top up; with `hold` it is as tall from the start as it can be. The price chart
    keeps its own room, part for part, before its answer, with it and when there are no closes; the summary card is drawn in
    grey line for line. On a card that is `--surface-2` itself a grey bar is `--rule`, or it is not seen (owner, 26 Dec 2026).
12. **The page behind a sheet** (owner, 31 Dec 2026): it does not scroll while the sheet is on the screen, and it keeps the room of
    the scrollbar that goes away (`lockScroll` in `components/Sheet.tsx`), so opening and closing never moves it sideways.
    `check:shift` opens and closes one beside a scrollbar that takes room.

Safety's two controls and the red halt bar never wait. On a device's very first visit during a halt the bar and the reason
therefore still come in above them; later visits keep their place. `npm run check:shift` (every night) opens every page with
slow answers in several orders, on four days: a calm one, one with a halt, one before the market opens and one after it closed
(the extended-hours lines are only there then). It fails above a layout shift of 0.01, and when anything moves up or down by
more than 12 px in one step, except the chart's own scale. A new address the pages ask must be answered in the check's mock: what
it does not answer, it cannot see arriving late.

### How a skeleton is drawn

`--surface-2` bars, 8 px corners. **A wave** (owner, 24 Dec 2026: "a smooth waving animation"; it replaces the breathe): a soft
band in `--rule` passes from left to right in 1.6 s (`kb-wave`), over every grey block, logos too. It is a layer moved by
`transform`; a moving `background-position` repaints every frame. Phone: `Bar`. Still under reduced motion.

**What takes a skeleton's place fades in**, 320 ms, opacity only (owner, 24 Dec 2026: "right now it's a sudden shift"). One place
does it for every page: `lib/arrive.ts`; phone: `ui/arrive.tsx`. A page or card with its answers already here does not fade.

The shapes below were measured in v5 and are out of date; the ones in use were measured on 24 Dec 2026 and stand in
`components/PageShapes.tsx` (phone: `ui/PageShape.tsx`). A change to a page's first screen changes its shape there too.
 Added rules:

- **A text line** is a bar 0.72 × the text's font size high, vertically centred in the line, as wide as typical text
  (measured widths below). A **title** is one bar, 20 px high on phones (the 28 px title).
- **A card or list** is drawn as itself (`--surface`, its hairline, its corner radius) with bars inside. Rows keep their
  real height (74 px for a holding row) and their divider. The skeleton fills the **first screen only**, plus one row.
- **A company tile** is a squircle bar at the tile's size; **a control** (segment control, chip, button) is a bar with
  the control's own height and radius (pills stay pills).
- **Leave out what depends on data**: the halt, decision and experiment notices, chips of a halt, "Holding 4 of 5". They
  appear with the data (200 ms fade). They are rare, and guessing them would be wrong more often than right.
- One `role="status"` per page with the label "Loading <page name>"; every bar `aria-hidden`.

### The shapes, measured

`loading_v5/gen/page_shapes.py` renders each page with the repo's mock at 390 x 844 and 1440 x 900, reads its cards,
rows, lines, tiles and controls, and draws the skeleton from those boxes. The pictures in `loading_v5/proof/` show the
page on the left and its measured skeleton on the right; `loading_v5/shapes.json` holds the numbers. Frontend writes
each skeleton from its row below (first screen, phone; desktop follows the same order in its columns).

| Page | Phone skeleton, top to bottom (390 px; y from the top of the page area) | Proof |
|---|---|---|
| **Home** | caption line 80 x 12; hero figure 220 x 32; two change lines 137 and 114 x 12; legend two lines 160 and 290 x 12; chart box full width x 170; segment control 216 x 54 pill; range pair, two pills full width x 48; title line 120 x 20; card with 3 holding rows of 74 px (tile 40, two lines left, two right). Desktop: the chart left (about 2/3), the holdings card right (380 px, 3 rows), the below-peak card top right (332 x 92). | [390](loading_v5/proof/home-390.png), [1440](loading_v5/proof/home-1440.png) |
| **Portfolio, Open** | title 107 x 20; summary line 334 x 12; segment control 259 x 54 pill (3 parts); card with 4 rows of 74 px (tile 40; name and shares lines left; value and change lines right). | [390](loading_v5/proof/portfolio-390.png), [1440](loading_v5/proof/portfolio-1440.png) |
| **Portfolio, Closed** | as Open, with rows of 74 px and the day caption line inside the card. | [390](loading_v5/proof/portfolio-closed-390.png) |
| **Portfolio, Activity** | title; segment control; a row of 5 filter chips (pills, 44 px); card with a day caption and 5 rows of 75 px (tile 40, three lines). | [390](loading_v5/proof/activity-390.png), [1440](loading_v5/proof/activity-1440.png) |
| **Rules** | title 64 x 20; two buttons side by side (Describe an idea 186 x 52, New rule 108 x 52, pills); segment control 151 x 54 (Rules / Lists); the tests-left line 330 x 12; caption line 270 x 11; card of 99 px with one rule row (name line, one detail line, chevron). | [390](loading_v5/proof/rules-390.png) |
| **Lists** | title; the two buttons; segment control 151 x 54; three intro lines 340 x 11; segment control 198 x 54 (My lists / Themes); the My lists card with a heading line, two text lines and a row of list tiles (about 170 x 110 each). | [390](loading_v5/proof/lists-390.png) |
| **Rule** | back link line 52 x 12; title 52 x 20; the rule card: name line, a 32 px pill for the experiment tag, then pairs of caption and text lines (a caption 60 x 11, two to three text lines 300 x 13). The halt notice above the card is data and is left out. | [390](loading_v5/proof/rule-390.png), [1440](loading_v5/proof/rule-1440.png) |
| **Safety** | title 81 x 20; state lines 298 x 14, 103 x 12, 54 x 11; Controls card 318 px with a heading line, four text lines and two 52 px button bars (pills) at their real places. The two buttons must sit exactly where Pause buying and Sell everything will appear. | [390](loading_v5/proof/safety-390.png), [1440](loading_v5/proof/safety-1440.png) |
| **More** | title 64 x 20; card 216 px with 3 rows of 68 px (title line, one detail line, chevron); the paper-only line 250 x 11; the Sign out pill 120 x 44. | [390](loading_v5/proof/more-390.png) |
| **Results** | title 86 x 20; segment control full width x 54 (3 parts); caption 165 x 11; the summary card 248 px as a 2 x 2 grid of cells (caption line and figure line each); the chart card 401 px with its legend lines and a 44 px pill top right. | [390](loading_v5/proof/results-390.png), [1440](loading_v5/proof/results-1440.png) |
| **Settings** | title 99 x 20; caption 97 x 9; Theme card 185 px (heading line, two text lines, a 3-part 54 px segment control); Reduce motion card 140 px (heading, three lines, a switch 32 x 20 on the right); caption; the next card. | [390](loading_v5/proof/settings-390.png) |
| **A position** (detail) | back link line 60 x 12; header card 242 px (tile 40 left; name two lines 20 px; one detail line; a figure line; two date lines); the second card 544 px with label and value pairs (left and right lines). Replaces today's `variant="detail"` (a 32 px title and two 300 px cards). | [390](loading_v5/proof/position-390.png), [1440](loading_v5/proof/position-1440.png) |

Every proof is from the mock with its own sample data; row counts above are the first screen, not the data's count.

### For Frontend

- Replace `Skeleton variant="list"` (title, three 92 px cards, five rows; used by the Suspense above the page area and
  by Tape, Positions and Gate) with one skeleton per page, chosen by address, so the cold start at `/safety` shows
  Safety's shape. `variant="dashboard"` becomes Home's shape above.
- The skeleton component is small (bars from a list of boxes); it must not pull a page's code into the first load.
- Check: a Chromium test that renders each page's skeleton and the loaded page at 390 px and fails when the first card's
  top differs by more than 8 px (the measurement script here shows how to read the boxes).

Phone app (`apps/mobile`): the same rules with `ui/InOrder.tsx`. A late card calls `useHold(query.isLoading)`; `InOrder` shows it once it and every
card above it have an answer (four seconds at most), with one grey block for the rest. Home draws its first figures together (2.5 s at most), and
rows that come later keep their place (`RowWait`, `ListLoading`).

## Open for the stakeholder (through Product)

1. Approve the four transitions and their timings (tab 200, forward 240, back 200, shared tile 320 ms).
2. Approve the shared tile limited to the tile and the ticker (no growing card).
3. Approve the 300 ms delay before a skeleton shows.
