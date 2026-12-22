import { defineConfig } from "vitest/config";
import type { Plugin } from "vite";
import react from "@vitejs/plugin-react";
import tailwindcss from "@tailwindcss/vite";
import { MANIFEST_PATH, brandHtml, manifestJson } from "./src/brand/assets";
import { SW_PATH, type Output, shellPlan, swSource } from "./src/pwa/sw";
import { readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { firstTiles, logoMeta } from "./src/data/logodata";
import { missingDeployEnv, tidyHtml } from "./src/lib/shippedhtml";
import { FRAME_SLOT, frameHtml } from "./src/boot/frame";
import { parseMark } from "./src/brand/mark";

/** The first screen's cut of the logo data (src/data/logodata.ts): `virtual:kb-logo-meta` (logo and domain from
 *  symbols.json) and `virtual:kb-logo-tiles` (those stocks' sampled entries of logo_colors.json). The data files stay the one
 *  source; the whole symbols.json is read only by the lazy pages (lib/companies.ts, components/Book.tsx). */
function logoData(): Plugin {
  const file = (name: string) => fileURLToPath(new URL(`./src/data/${name}`, import.meta.url));
  const cuts: Record<string, [string[], (...files: never[]) => unknown]> = {
    "virtual:kb-logo-meta": [["symbols.json"], logoMeta],
    "virtual:kb-logo-tiles": [["logo_colors.json", "symbols.json"], firstTiles],
  };
  return {
    name: "kb-logo-data",
    resolveId: (id) => (id in cuts ? `\0${id}` : undefined),
    load(id) {
      const cut = id.startsWith("\0") ? cuts[id.slice(1)] : undefined;
      if (!cut) return undefined;
      const paths = cut[0].map(file);
      for (const p of paths) this.addWatchFile(p);
      return `export default ${JSON.stringify(cut[1](...paths.map((p) => JSON.parse(readFileSync(p, "utf8")) as never)))};`;
    },
  };
}

/** The display name in the two files that are not React (#254): the title and meta tags of index.html (%BRAND%) and the
 *  web app manifest. Both are written from src/brand/brand.ts, so the name exists in one place. */
function brand(): Plugin {
  return {
    name: "kb-brand",
    transformIndexHtml: { order: "pre", handler: (html) => brandHtml(html) },
    configureServer(server) {
      server.middlewares.use(`/${MANIFEST_PATH}`, (_req, res) => {
        res.setHeader("Content-Type", "application/manifest+json");
        res.end(manifestJson());
      });
    },
    generateBundle() {
      this.emitFile({ type: "asset", fileName: MANIFEST_PATH, source: manifestJson() });
    },
  };
}

/** The installable web app's service worker (M13 4.7, #481; src/pwa/sw.ts): written last, from the names of the files
 *  the build made, so its list is the app shell of exactly this build. The dev server has none. */
function pwa(): Plugin {
  return {
    name: "kb-pwa",
    apply: "build",
    enforce: "post",
    generateBundle(_options, bundle) {
      // P7-5 (#1636): the first screen's files at install; the tab pages' code when the page is idle; the rest on first use
      const plan = shellPlan(Object.values(bundle) as unknown as Output[]);
      this.emitFile({ type: "asset", fileName: SW_PATH, source: swSource(plan.first, plan.later) });
    },
  };
}

/** P7-7 (#1638): the app's frame in index.html's #root (src/boot/frame.ts), so the first paint is the app's shape. */
function appFrame(): Plugin {
  const word = fileURLToPath(new URL("./src/brand/logo/wordmark-on-dark.svg", import.meta.url));
  return {
    name: "kb-app-frame",
    transformIndexHtml: { order: "pre", handler: (html) => html.replace(FRAME_SLOT, frameHtml(parseMark(readFileSync(word, "utf8")).box)) },
  };
}

/** X7-9 (#1681): the shipped page without developer comments or an unfilled env placeholder (src/lib/shippedhtml.ts); a
 *  Vercel build without the data API's address or key stops here. */
function shippedHtml(): Plugin {
  return {
    name: "kb-shipped-html",
    apply: "build",
    configResolved(config) {
      const missing = missingDeployEnv({ ...process.env, ...config.env });
      if (missing.length) throw new Error(`Missing ${missing.join(" and ")}: the app could not reach its data.`);
    },
    transformIndexHtml: { order: "post", handler: (html) => tidyHtml(html) },
  };
}

/** A code-splitting test for these packages' folders (by package folder, not by import name: `react-dom/client` and
 *  `scheduler` are separate entry files, and listing only "react-dom" left 190 kB of React inside the app chunk). */
const VENDOR = (pkgs: string[]) => (id: string) => {
  const m = /[\\/]node_modules[\\/]((?:@[^\\/]+[\\/])?[^\\/]+)/.exec(id);
  return !!m && pkgs.includes(m[1].replace("\\", "/"));
};

// Vendor code changes rarely: separate chunks stay cached across deploys of the app code.
export default defineConfig({
  plugins: [react(), tailwindcss(), brand(), appFrame(), pwa(), logoData(), shippedHtml()],
  // Tests read app.css as text (`?raw`) to check the focus and reduced-motion rules; by default vitest blanks CSS.
  // #1328: clock times are written in the viewer's zone first ("21:50 (15:50 ET)"); the tests run as the owner's
  // browser does, in Berlin, on every machine (CI's default is UTC).
  test: { css: { include: /\.css/ }, env: { TZ: "Europe/Berlin" },
    setupFiles: ["src/test-setup.ts"] },
  build: {
    rollupOptions: {
      output: {
        // By package folder, not by import name: `react-dom/client` and `scheduler` are separate entry files, and
        // listing only "react-dom" left 190 kB of React inside the app chunk, re-downloaded on every deploy.
        // P7-13 (#1678): code-splitting groups (rolldown) instead of manualChunks, so the app's own first-load modules
        // can be one "app" chunk: as a dozen small shared chunks they compressed worse and cost a request each. The
        // vendor groups win by priority, so React, Supabase and Query stay in their own long-cached files.
        codeSplitting: {
          groups: [
            { name: "react", test: VENDOR(["react", "react-dom", "scheduler", "react-router", "react-router-dom"]), priority: 50 },
            // The price stream's code (lib/supa.ts) is fetched on demand: in the "supabase" chunk it would be first load again.
            { name: "realtime", test: VENDOR(["@supabase/realtime-js", "@supabase/phoenix"]), priority: 40 },
            // the edge-functions client is imported on demand (lib/supa.ts), so it is not first load either: no group
            { name: "supabase", test: (id: string) => /[\\/]node_modules[\\/]@supabase[\\/]/.test(id)
              && !/[\\/]@supabase[\\/](functions-js|realtime-js|phoenix)[\\/]/.test(id), priority: 30 },
            { name: "query", test: /[\\/]node_modules[\\/]@tanstack[\\/]/, priority: 30 },
            { name: "app", test: (id: string) => /[\\/]src[\\/]/.test(id) && !/[\\/]node_modules[\\/]/.test(id), tags: ["$initial"], priority: 10 },
          ],
        },
      },
    },
  },
});
