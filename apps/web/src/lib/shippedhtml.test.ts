// X7-9 (#1681): no developer comments and no unfilled env placeholder in the shipped page.
import { describe, expect, it } from "vitest";
import src from "../../index.html?raw";
import { missingDeployEnv, tidyHtml } from "./shippedhtml";

describe("the shipped index.html", () => {
  it("has no HTML comment, and keeps every tag and the theme script as they are", () => {
    const out = tidyHtml(src);
    expect(src).toMatch(/<!--/);
    expect(out).not.toMatch(/<!--|-->/);
    const tags = (h: string) => (h.match(/<(?!!--)[a-z][^>]*>/g) ?? []);
    const filled = (h: string) => h.replace("%VITE_SUPABASE_URL%", "https://p.supabase.co");
    expect(tags(tidyHtml(filled(src)))).toEqual(tags(filled(src).replace(/<!--[\s\S]*?-->/g, "")));
    const script = (h: string) => /<script>([\s\S]*?)<\/script>/.exec(h)?.[1];
    expect(script(out)).toBe(script(src));
  });
  it("drops a preconnect whose address the env did not fill in; keeps a filled one", () => {
    expect(tidyHtml(src)).not.toContain("%VITE_SUPABASE_URL%");
    const filled = src.replace("%VITE_SUPABASE_URL%", "https://p.supabase.co");
    expect(tidyHtml(filled)).toContain('<link rel="preconnect" href="https://p.supabase.co" crossorigin />');
  });
  it("a Vercel build without the data API's address or key fails; a local build does not", () => {
    expect(missingDeployEnv({})).toEqual([]);
    expect(missingDeployEnv({ VERCEL: "1" })).toEqual(["VITE_SUPABASE_URL", "VITE_SUPABASE_PUBLISHABLE_KEY"]);
    expect(missingDeployEnv({ VERCEL: "1", VITE_SUPABASE_URL: "https://p.supabase.co", VITE_SUPABASE_PUBLISHABLE_KEY: " " })).toEqual(["VITE_SUPABASE_PUBLISHABLE_KEY"]);
    expect(missingDeployEnv({ VERCEL: "1", VITE_SUPABASE_URL: "https://p.supabase.co", VITE_SUPABASE_PUBLISHABLE_KEY: "k" })).toEqual([]);
  });
});
