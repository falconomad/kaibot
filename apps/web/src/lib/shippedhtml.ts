// X7-9 (#1681): what the build does to index.html after Vite has filled in the env. Used by vite.config.ts only.
// - The developer comments (issue numbers, how the theme script's CSP hash is kept) stay in the source and are not
//   shipped: they were a third of the page's bytes.
// - A build without the data API's address must not ship the literal "%VITE_SUPABASE_URL%" as a preconnect target: the
//   hint is dropped. On Vercel such a build fails instead (the app could not reach its data at all).

const COMMENT = /<!--(?!\[if)[\s\S]*?-->\s*/g;
const PLACEHOLDER_PRECONNECT = /\s*<link rel="preconnect" href="%VITE_[A-Z_]+%"[^>]*>/g;

export function tidyHtml(html: string): string {
  return html.replace(COMMENT, "").replace(PLACEHOLDER_PRECONNECT, "");
}

/** The env a deployed build needs; the names missing from `env`, or [] when it is not a Vercel build. */
export function missingDeployEnv(env: Record<string, string | undefined>): string[] {
  if (env.VERCEL !== "1") return [];
  return ["VITE_SUPABASE_URL", "VITE_SUPABASE_PUBLISHABLE_KEY"].filter((k) => !env[k]?.trim());
}
