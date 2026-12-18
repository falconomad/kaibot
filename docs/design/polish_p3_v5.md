# Area D polish (P3): Design's answers to D7-13 to D7-19

Issue #1680, audit 7. For each item: what Design decides, what Frontend builds, and what only the stakeholder can
decide. Nothing in `apps/web` is changed here. Status: **proposed**, needs the stakeholder's approval through Product
before Frontend builds it.

| Item | Design's answer | Frontend | Stakeholder |
|---|---|---|---|
| D7-13 accessibility gaps | Fix as proposed; titles below | yes | no |
| D7-14 type floor, weight 800, Inter | Drop Inter; 800 → 700; order mark → `--t-cap`; tile initials keep 12 px as a picture | yes | no |
| D7-15 iPhone safe areas, keyboard | Fix as proposed | yes | no |
| D7-16 non-compositor animations | Fix two; the rule is sharpened (below) | yes | no |
| D7-17 logo idle loop | Recommend: three hops after load, then rest | after the decision | **yes** (it was the stakeholder's choice, 25 Nov) |
| D7-18 phone chrome height | **Won't do**: the 72 px header is the stakeholder's decision (16 Nov) and the halt bar is a safety notice | no | to confirm the won't-do |
| D7-19 toast and optimistic updates | A toast pattern, and the list of actions that may update first | yes | approve the list |

## D7-13 Accessibility

- **Page titles** (the tab title, and what a screen reader says on arrival): "Rules", "New rule", "Lists",
  "<rule name> · Rules", "<TICKER> · Portfolio" for a position, "Activity" and "Closed" for those segments. The suffix
  stays " · kaibo · paper". Retired and Fine-tune are removed by #1771, so they need none.
- **Headings:** a page has one `h1`; a card's title is `h2`; a heading inside a card is `h3`. The position page's
  "In plain words" becomes `h2` (it is a card's title). The two "My lists" sections get different labels, or one goes
  (#1771 already keeps one My lists).
- **Sign-in** inside `<main>`.
- **The pot for screen readers:** a Settings switch, "Read out the pot", off by default; when on, Home says the pot and
  today's change politely, at most once a minute, only while Home is shown. Never the individual prices.
- The page behind an open sheet gets `inert` (with #1711, the sheet story).

## D7-14 Type

- **Inter** is never needed: Outfit is self-hosted and preloaded, and its fallback is a measured Arial. Remove the
  stylesheet link from `index.html`, `Inter` from the font stack, and the two Google hosts from the CSP. One request
  fewer on every cold start.
- **Weight 800** (three uses in `strategy.css`): 700. Outfit is loaded at 400 to 700. (Strategy's screens are removed by
  #1771; whatever remains takes 700.)
- **The chart's order mark** (`.chart-ordermark`, 0.75 em = 11.25 px): `var(--t-cap)`, 13 px. Check that it still fits
  above its bar at 320 px.
- **Company tile initials stay at a 12 px minimum.** They are a picture of the ticker, not text to read: every row and
  page that shows a tile shows the ticker in full beside it, at 15 px or more. The tile is marked `aria-hidden` (or
  its label is the ticker once), and the 13 px floor of `type_shape_scale.md` applies to text, not to this picture.
  `brand_system_v1.md` section 5 already says "never under 12 px"; it stays.

## D7-15 iPhone details

As the audit proposes: the header and `main` use `max(<their padding>, env(safe-area-inset-left / right))` at every
width, so the notch never covers the logo or the first letters in landscape. A sheet's `max-height` follows
`visualViewport.height` while the keyboard is open, so its field and its button stay above the keyboard.

## D7-16 Animated properties

- The ladder dot moves with `transform: translateX` (not `left`). The hover `filter: brightness()` on buttons becomes a
  background token (`--surface-2` on secondary, `--blue-500` on the primary blue). The chart's `d` morph stays (short
  and rare, the audit agrees).
- **The rule, sharpened** (replaces "only `transform` and `opacity`" in `design_system_v1.md` and
  `mobile_first_v4.md` at their next edit): anything that moves, grows or fades uses only `transform` and `opacity`.
  A control may change `color`, `background-color` or `border-color` on press, hover or select, over at most
  `--d-base`, because that is one small area repainted for a few frames. Never animate `width`, `height`, `top`,
  `left`, `filter`, `box-shadow` or a page-sized background.

## D7-17 The logo's idle hop (stakeholder)

The design system says nothing loops but the skeleton breathe and the live dot (#307). The hop every 4 s was the
stakeholder's choice on 25 Nov, and Settings' "Reduce motion" stops it. Design recommends: **the dot hops three times
after the app opens (from 2 s, every 4 s), then rests for the rest of the visit.** The logo still greets on every
start, and a page that is left open for an hour is still. If the stakeholder keeps the loop, Design adds "the logo's
hop" as a third allowed loop in the design system instead.

## D7-18 Chrome on phones: won't do

The audit asks for a 56 px header and for the halt bar to fold into the header on scroll. Design does not propose
either:

- the header was 56 px and the stakeholder found it too small on 16 Nov 2026; it went to 64 and then 72 px
  (`brand/design_system_v1.md`, "The app today");
- the halt bar is the one place where "kaibo halted buying" stays visible on every page while a halt is in force; it
  shows only during a halt, which is rare. Hiding it on scroll would hide a safety notice when it matters.

21 % of an 844 px screen for chrome during a halt, 16 % otherwise, is accepted. To tick as "won't do" once Product
confirms.

## D7-19 Toast and optimistic updates

**The toast:** one line, at most 48 px, `--surface-2` fill with a `--line-strong` hairline, `--r-row` corners,
`--elev-sheet`. Text `--t-sm` in `--text`; an optional action on the right ("Undo") in `--accent-text`. Placed 12 px
above the tab bar on phones (above the home indicator where there is no tab bar), bottom left with 24 px margins on
desktop. One at a time: a new one replaces the shown one. It stays 3 s (6 s with an action), and while a pointer or
focus is on it. It rises 8 px and fades in over `--d-base`, fades out over `--d-fast`; with reduced motion it just
appears and goes. It sits in a polite live region (`role="status"`) that is in the page from the start, so the words
are read. Swipe down or Escape dismisses it. Layer `--z-toast` (60, `tokens_v5.md`), above an open sheet.

Words: past tense, what happened, no exclamation mark: "List saved", "NVDA removed from AI infrastructure · Undo",
"Theme set to Light".

**What may update first (optimistic), with Undo where it can be undone:**

- adding or removing a ticker in a list, renaming a list, deleting a list (Undo for 6 s, then it is sent);
- the rule builder's draft fields (a draft is not a rule until it is frozen and tested);
- the theme and the motion switches (already local).

**What never updates first and never offers Undo** (the server's answer is shown, as today and as audit 6 praised):
Pause buying, Sell everything, a level change, freezing or testing a rule, starting a run, and anything that sends a
command to the engine. Their confirmation stays inline at the control that was pressed; a toast may repeat it after
the server has answered, never before.

## Hand-off

Frontend: D7-13, D7-14, D7-15, D7-16 now; D7-19 after approval; D7-17 after the stakeholder's answer.
