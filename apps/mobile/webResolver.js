/* global __dirname */
// How the web's own modules (apps/web/src, re-exported by packages/shared) resolve inside the phone app. Used by Metro
// (metro.config.js) and, as the same rules, by Jest (jest.config.js):
// - a package they import (react, @tanstack/react-query ...) is this app's copy: two Reacts would break every hook;
// - `lib/api`, which builds its client from Vite's settings, is src/webapi.ts: the same functions on this app's client; `lib/visible` is src/visible.ts (AppState);
// - the build's `virtual:` logo data is src/logometa.ts.
// The two short names (@/ and @kaibot/shared/) are here too: tsconfig's `paths` are for the type checker only, because
// they send `react` to its types.
const path = require("path");

const root = path.resolve(__dirname, "../..");
const WEB = path.join(root, "apps/web") + path.sep;
const SHARED = path.join(root, "packages/shared") + path.sep;
/** A file of the web that needs a browser -> what stands in for it here. */
const STAND_IN = { [path.join(root, "apps/web/src/lib/api")]: "src/webapi.ts", [path.join(root, "apps/web/src/lib/visible")]: "src/visible.ts" };
const outside = (origin) => origin.startsWith(WEB) || origin.startsWith(SHARED);

/** The file or package `name` stands for when `origin` imports it, or null for the ordinary rule. */
function webTarget(origin, name) {
  if (name.startsWith("virtual:kb-logo-")) return path.join(__dirname, name.endsWith("meta") ? "src/logometa.ts" : "src/logotiles.ts");
  if (name.startsWith("@/")) return { package: path.join(__dirname, "src", name.slice(2)) };
  if (name.startsWith("@kaibot/shared/")) return { package: path.join(SHARED, "src", name.slice("@kaibot/shared/".length)) };
  if (!outside(origin)) return null;
  if (name.startsWith(".")) { const f = STAND_IN[path.resolve(path.dirname(origin), name).replace(/\.ts$/, "")]; return f ? path.join(__dirname, f) : null; }
  return path.isAbsolute(name) ? null : { package: name };
}
module.exports = { webTarget, root };
