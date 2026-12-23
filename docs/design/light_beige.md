# The light theme in beige, and the glow on sign-in only (owner, 23 Dec 2026)

The owner asked for "a beige or something like that", a light background but not white. The blue glow stays, moving, on the
login screen only (sign-in and /register); every other page is plain, in both themes.

| Token | Was | Now | For |
| --- | --- | --- | --- |
| `--paper` | `#F4F5F7` | `#F9F6F0` | the page: beige |
| `--surface` | `#FFFFFF` | `#FFFDFA` | cards, sheets, the header: cream |
| `--surface-2` | `#E4E6EA` | `#EFE9DF` | a raised or quiet part |
| `--rule`, `--rule-strong` | `#CDD1D9`, `#808692` | `#E1DACE`, `#857C6D` | hairlines |
| `--slate`, `--stale`, `--control` | `#40454F`, `#5D646F` | `#46413A`, `#615A4F` | second and third text, borders |
| `--groove` | `#DDE0E6` | `#EBE5DA` | a picker's groove |
| `--raised`, `--thumb` | `#FFFFFF` | `#FFFEFC` | buttons: the lightest thing on the page |

- Text, brand blue, gains and losses keep their colours; `src/a11y/contrast.test.ts` holds every pair to WCAG AA. The
  light-theme pairs in `docs/design/brand/contrast_v1.md` are the old grey ones.
- The first version (`#F1EADD`) was "too much" for the owner; this is the lighter one.
- The dark theme is unchanged. The light launch pictures and the browser bar have the new page colour.
- The glow sweeps into the login screen's corner once, then makes a slow round in `--d-drift` (16 s), on `translate` and
  `scale` only (nothing is repainted). It stands still when the device asks for reduced motion or Settings' Reduce motion
  is on.
