# Screens side by side (dev only)

Draws the phone app in a browser with react-native-web and photographs each screen beside the live web app: same size,
same made-up data, same fixed clock, dark and light. Never part of the app: a phone's bundle has none of it
(`check_bundle.py`, below).

```
cd apps/mobile
python3 tools/shots/shoot.py                              # every route in routes.json at 393 px
python3 tools/shots/shoot.py home --tall 2400             # the whole page at once
python3 tools/shots/shoot.py home --widths 360,393,412    # the phones we test
python3 tools/shots/shoot.py home --height 640            # a short screen
python3 tools/shots/shoot.py home --mock stress           # a crowded book; or: empty, or: path/file.py:Class
python3 tools/shots/shoot.py home --offline               # the connection is cut after the first answers
python3 tools/shots/shoot.py home --no-web-build --out /tmp/kb-shots-A --native-dist /tmp/kb-app-A --sheet .../sheet_A.png
```

- **Accessibility:** `--a11y` fails the app's side for a control without a name or role, text under 4.5:1 and anything
  tapped under 44 px (axe, as drawn); `--text 1.3 --widths 360 --height 640` draws it with the phone's larger text on the
  smallest phone and fails when words get cut. Run both before you say a screen is done.
- **On the shared machine** give your own `--out` and `--native-dist`, and use `--no-web-build` once the web app is built
  (`/tmp/kb-shots-web`). `--no-build` reuses your last export of the app.
- **Your screen:** add it to `routes.json`, or keep your own file and pass `--routes`:
  `{ "name": "pause", "web": "/safety", "app": "/safety", "steps": [{ "press": "Pause buying" }] }`.
  Steps, in order: `press` (a button by its name), `tap` (words), `type` ([label, text]), `scroll` (px), `wait` (ms);
  `webSteps` / `appSteps` for one side only; also `mock`, `clock: "closed"`, `signed: false`, `offline: true` (cut after
  the first answers) or `"start"` (opened again without a connection), `factor: true` (the authenticator code is due), `store: { key: value }`
  (what the device already keeps, as the rule builder's drafts in `routes_builder.json`).
- **Reading it:** page errors and sideways scroll are printed and fail the run for the app's side. The per cent is only a
  hint of where to look: two pictures shifted by one line differ a lot, a wrong word differs little.
- **What it cannot show:** a browser is not a phone. Fonts, safe areas, the keyboard, haptics, gestures, screen readers
  and speed are proved only on a real iPhone or Android phone.

`python3 tools/shots/check_bundle.py` exports the app as an iPhone and as an Android phone load it and fails when that
does not work, or when anything of this folder, react-native-web or a test is in it.
