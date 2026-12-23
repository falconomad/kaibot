# Buttons: "Soft" (owner's pick, 23 Dec 2026)

Shown to the owner as three styles on real screens; he picked Soft. After Apple's button guide (Human Interface
Guidelines, Buttons): one prominent style for the likely action, style and not size tells choices apart, a pressed
state on every button, a 44 px target, and a destructive action is never the prominent button of a question.

| Kind | Markup | Look |
| --- | --- | --- |
| Main | `className="primary"` | blue face, white words |
| Secondary | a plain `<button>`, `a.btn` | raised grey (dark) or white (light) |
| Danger, leads to a sale or a removal | `className="danger"` | red words on the raised face |
| Final step of a sale | `className="destructive"` | red face, white words |
| Picker (`.seg`, `.range`) | selected segment | a raised thumb in a groove |
| Filter chip | `.chip-btn` | raised; the selected one is ink |

- Tokens in `apps/web/src/tokens.css`: `--raised`, `--face-main`, `--face-end`, `--on-main`, `--groove`, `--thumb`,
  shadows `--lift`, `--lift-main`, `--lift-end`, `--press`. The rules are in `app.css`, "controls".
- No outline, except in high contrast (`forced-colors`, `prefers-contrast: more`), where the border comes back.
- Pressed: the shadow turns inward and the button gives a little. Not available: no shadow, 45% opacity.
- The gradient and shadow are for buttons only. Cards, rows and open groups stay plain (`nofill.test.ts`).
- A button that is a row, a tile, a tab or a bare icon keeps its own look. A new push button with a class of its own
  must be added to the list in `app.css`, or carry one of the classes above.
- In a sheet, the answers to a question are the same width, one under the other (`.sheet-actions`).

## The iPhone and Android app

- Same colours and shadows: `npm run tokens` reads them from the web's CSS (`theme.shadow`, `theme.c`), and
  `apps/mobile/src/ui/soft.ts` draws the five faces: `raised`, `main`, `end`, `on` (a chosen filter), `thumb`.
- Use `Button`, `Chip`, `Segmented` or `StepButton`. Anything else that is a button: `<Press face="raised">`. A `Press`
  without a face is a row, a tile or a bare icon and stays flat.
- A row of buttons that scrolls sideways needs 12 px above and below, or the phone cuts the shadows.
- Android 9 draws the outer shadow only; Android 8 and older draw none (React Native's `boxShadow`).

## Icons in buttons

- An icon in a button is a line icon of 17 to 19 px in the colour of the button's words, 8 px before them. No circle, tile
  or colour of its own behind it (owner, 23 Dec 2026), and no typed "+" beside
  words: draw it.
- "Next: ..." and "Back" carry no icon.
