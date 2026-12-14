// The web's api.ts is read for its types only (packages/shared/src/types.ts); it names Vite's env, declared here so
// the app's type check can read it. Nothing in the app reads import.meta.env at run time.
interface ImportMeta { readonly env: Record<string, string | undefined> }
