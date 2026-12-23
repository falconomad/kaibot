# iOS launch screen and the light theme's browser colours

Issue #1667 (D7-8), audit 7. Design spec for Frontend; nothing in `apps/web` is changed here. Status: **proposed**,
needs the stakeholder's approval through Product before Frontend builds it.

## The problem

Opened from the iPhone home screen, the app shows an empty white screen until it draws: there is no
`apple-touch-startup-image`, and web.dev says that without one "a white screen will appear instead" and that the image
"must have the exact window size that your PWA will have on opening" (https://web.dev/learn/pwa/enhancements, cited in
the audit). The `theme-color` tag and the manifest are dark only.

## The launch image: the app's first frame, not a splash

Apple's guidance for launch screens is to look like the first screen of the app, without words or a logo animation,
so the launch feels instant. Ours draws exactly what the app draws first, and nothing that is data:

- the page colour (`--paper`) and its glow, in the theme of the device (dark and light files, chosen by
  `prefers-color-scheme` in the link's `media`);
- the header bar in its place and height, with the wordmark and the PAPER tag exactly where the app draws them. The
  PAPER tag stays: it is never absent from the app and says from the first frame that the money is simulated;
- the empty tab bar (its colour and hairline, no icons and no labels: words are not translated and the icons would
  look tappable before they are);
- above it, the status bar band, black (see below).

Then the app's first frame adds the content (or the page's skeleton, `motion_loading_v5.md`) and nothing moves.

![dark and light, 390 x 844](launch_v5/proof/launch-390x844-dark.png) ![light](launch_v5/proof/launch-390x844-light.png)

The pictures are made by `launch_v5/gen/launch_images.py` from the production build itself (the repo's mock, the real
header and tab bar CSS, the real logo files), so a later header change is picked up by running it again.

## Sizes

One image per iPhone screen size, portrait, at the device's pixel ratio, in both themes: 10 sizes x 2 themes = 20
files (the list is in the generator, from 375 x 667 @2x to 440 x 956 @3x). iPads are not covered: the app is used on
phones; an iPad gets the plain white screen as today. Check the size list against Apple's current device list before
shipping; a size that matches no device is simply never used.

## For Frontend

1. Run `python3 docs/design/launch_v5/gen/launch_images.py --web apps/web --dist apps/web/dist --all --out
   apps/web/public/launch` after a mock build, commit the 20 PNGs (crush them; expect 30 to 150 kB each), and paste
   the tags from `links.html` into `index.html`. Or port the generator into `scripts/gen_icons.py` and add the launch
   images to its lock file, as the icons are.
2. **Do not precache** `/launch/*` in the service worker: iOS reads the image at launch from its own store, and 20
   images would add megabytes to the first install. The installable-web-app check must agree.
3. **`theme-color`:** two tags instead of one, so the first paint is right before any script runs:
   `<meta name="theme-color" media="(prefers-color-scheme: dark)" content="#0A0B0D">` and
   `<meta name="theme-color" media="(prefers-color-scheme: light)" content="#F1EADD">`. The script that follows the
   saved choice in Settings keeps setting the colour after that, as today.
4. **Status bar on iPhone:** keep `apple-mobile-web-app-status-bar-style` at `black`. It takes one value for both
   themes, read when the app is installed: `default` would put a white band over the dark theme, and
   `black-translucent` draws white clock text over the page, which is unreadable on the light header. A black band is
   right in dark and acceptable in light; the launch image draws the same band, so nothing changes at launch.
5. **Manifest (Android):** the manifest's `background_color` and `theme_color` take one value; there is no theme
   variant that browsers read today. Keep `#0A0B0D`: the splash is shown under a second, and the dark one is the
   brand's own. A light-theme user on Android sees a dark splash, then the light app. Accepted.
6. Check on a real iPhone (not possible from here): install, open from the home screen in dark and in light, and confirm
   the image shows and lines up with the first frame. The status bar heights in the generator are UNVERIFIED and are
   the only numbers to correct if the header jumps by a few pixels.

## For the stakeholder (through Product)

1. Approve the launch image as "the app's first frame" (header, wordmark, PAPER, empty tab bar), not a centred logo.
2. Agree to keep the black status bar band in both themes, and the dark splash on Android.
