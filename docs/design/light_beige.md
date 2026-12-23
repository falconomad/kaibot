# The light theme in beige, and a glow that moves (owner, 23 Dec 2026)

The owner asked for "a beige or something like that", a light background but not white, and for the blue glow to move.

| Token | Was | Now | For |
| --- | --- | --- | --- |
| `--paper` | `#F4F5F7` | `#F1EADD` | the page: beige |
| `--surface` | `#FFFFFF` | `#FBF7EF` | cards, sheets, the header: cream |
| `--surface-2` | `#E4E6EA` | `#E8DFCF` | a raised or quiet part |
| `--rule`, `--rule-strong` | `#CDD1D9`, `#808692` | `#D9CFBD`, `#857C6D` | hairlines |
| `--slate`, `--stale`, `--control` | `#40454F`, `#5D646F` | `#46413A`, `#615A4F` | second and third text, borders |
| `--groove` | `#DDE0E6` | `#E2D8C7` | a picker's groove |
| `--raised`, `--thumb` | `#FFFFFF` | `#FFFDF9` | buttons: the lightest thing on the page |

- Text, brand blue, gains and losses keep their colours; `src/a11y/contrast.test.ts` holds every pair to WCAG AA. The
  light-theme pairs in `docs/design/brand/contrast_v1.md` are the old grey ones.
- The dark theme is unchanged. The light launch pictures and the browser bar have the new page colour.
- The glow makes a slow round about its place in `--d-drift` (16 s), on `translate` and `scale` only (nothing is
  repainted), on top of the drift between pages. It stands still when the device asks for reduced motion or
  Settings' Reduce motion is on.
