# packages/shared

Pure TypeScript shared by the web app (`apps/web`) and the native app (`apps/mobile`): decision 29, section 3.
No DOM, no React Native, no env, no package imported at run time.

- `src/<module>.ts` that re-export `apps/web/src/lib/<module>.ts`: shared in place while six web lanes edit
  `apps/web`. They move here later (M33 issue "move the pure modules"), and the web then imports them from here.
- `src/kbapi.ts`, `queryKeys.ts`, `chart.ts`, `engine.ts`: written for the app; the web adopts them when its lanes
  settle.
- `src/tokens.ts`: generated from `apps/web/src/tokens.css` and `v4tokens.css` by `scripts/gen_tokens.ts`
  (`npm run tokens` in `apps/mobile`); the app's tests and its CI job fail when it and the CSS differ.
- `src/types.ts`: the `kb_*` answer types, as the web declares them (types only).
