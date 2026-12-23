// Builds src/tokens.ts from the web's token CSS (apps/web/src/tokens.css and v4tokens.css), the one source of the
// colours, type scale, spacing and corners. Pure: the CLI (scripts/gen_tokens.ts) writes the file, and the app's test
// (apps/mobile/src/__tests__/tokens.test.ts) fails when the committed file and the CSS drift apart.

type Vars = Record<string, string>;

/** The custom properties of every rule whose selector list matches `sel` exactly. */
function block(css: string, sel: string): Vars {
  const out: Vars = {};
  // comments and @media blocks out: a media query's own `:root` is a width variant, read separately
  const clean = css.replace(/\/\*[\s\S]*?\*\//g, "").replace(/@media[^{]*\{(?:[^{}]*\{[^{}]*\})*[^{}]*\}/g, "");
  const re = /([^{}]+)\{([^{}]*)\}/g;
  let m: RegExpExecArray | null;
  while ((m = re.exec(clean))) {
    if (m[1].trim().replace(/\s+/g, " ") !== sel) continue;
    for (const d of m[2].split(";")) {
      const i = d.indexOf(":");
      const k = d.slice(0, i).trim();
      if (k.startsWith("--")) out[k.slice(2)] = d.slice(i + 1).trim();
    }
  }
  return out;
}

const camel = (k: string) => k.replace(/-([a-z0-9])/g, (_, c: string) => c.toUpperCase());
/** A value React Native's style can take: a colour (hex or rgba) or a pixel length. Gradients, fonts, shadows and
 *  curves are web only. */
const colour = (v: string) => /^#[0-9a-fA-F]{3,8}$/.test(v) || /^rgba?\([^)]*\)$/.test(v);
const pxOf = (v: string) => (/^-?\d+(\.\d+)?px$/.test(v) ? Number(v.slice(0, -2)) : null);

function resolve(v: string, scopes: Vars[], depth = 0): string {
  const m = /^var\(--([a-z0-9-]+)\)$/.exec(v);
  if (!m || depth > 8) return v;
  for (const s of scopes) if (s[m[1]] !== undefined) return resolve(s[m[1]], scopes, depth + 1);
  return v;
}

/** The classes that give an element its colours (`.t-blue`, `.hue-XLK`), each resolved: `{ "XLK": { h, ht, hl } }`. */
function classes(css: string, re: RegExp, scopes: Vars[]): Record<string, Record<string, string>> {
  const out: Record<string, Record<string, string>> = {};
  for (const m of css.replace(/\/\*[\s\S]*?\*\//g, "").matchAll(re)) {
    const o: Record<string, string> = {};
    for (const d of m[2].split(";")) {
      const i = d.indexOf(":"), k = d.slice(0, i).trim();
      if (!k.startsWith("--")) continue;
      const r = resolve(d.slice(i + 1).trim(), scopes);
      if (colour(r)) o[k.slice(2)] = r;
    }
    if (Object.keys(o).length) out[m[1]] = o;
  }
  return out;
}

export function buildTokens(tokensCss: string, v4Css: string, huesCss = "", tonesCss = "", ringCss = ""): string {
  const base = block(tokensCss, ":root");
  const dark = block(tokensCss, ':root, :root[data-theme="dark"]');
  const light = block(tokensCss, ':root[data-theme="light"]');
  const roles = block(v4Css, ":root");
  const wide = /@media \(min-width: 761px\) \{ :root \{ --t-hero: (\d+)px; \} \}/.exec(v4Css);

  const theme = (scope: Vars) => {
    const scopes = [scope, base];
    const out: Record<string, string> = {};
    for (const [k, v] of [...Object.entries(scope), ...Object.entries(roles)]) {
      const r = resolve(v, scopes);
      if (colour(r) && out[camel(k)] === undefined) out[camel(k)] = r;
    }
    return out;
  };
  const palette: Record<string, string> = {};
  for (const [k, v] of Object.entries(base)) if (colour(v)) palette[camel(k)] = v;
  const sized = (prefix: string) => {
    const out: Record<string, number> = {};
    for (const [k, v] of Object.entries(roles)) { const n = pxOf(v); if (k.startsWith(prefix) && n !== null) out[camel(k.slice(prefix.length))] = n; }
    return out;
  };
  const size: Record<string, number> = {};
  for (const k of ["tap", "tab-item", "row", "btn", "topbar"]) { const n = roles[k] !== undefined ? pxOf(roles[k]) : null; if (n !== null) size[camel(k)] = n; }
  const type = sized("t-");
  if (wide) type.heroWide = Number(wide[1]);
  const ms = (k: string) => { const m = /^(\d+)ms$/.exec(resolve(roles[k] ?? base[k] ?? "", [roles, base])); return m ? Number(m[1]) : null; };
  const duration: Record<string, number> = {};
  for (const k of [...new Set([...Object.keys(roles), ...Object.keys(base)])].filter((x) => x.startsWith("d-"))) { const n = ms(k); if (n !== null) duration[camel(k.slice(2))] = n; }

  // the page glow's two ends (tokens.css --glow): the light runs from this colour into the page's
  const glow = (scope: Vars) => { const m = /%, var\(--([a-z0-9-]+)\) 0%/.exec(scope.glow ?? ""); return m ? resolve(`var(--${m[1]})`, [scope, base]) : ""; };
  // the buttons' shadows (docs/design/buttons_soft.md): React Native's `boxShadow` reads the same words as CSS
  const shadows = (scope: Vars) => Object.fromEntries(["lift", "lift-main", "lift-end", "press"].filter((k) => scope[k] ?? base[k]).map((k) => [camel(k), resolve(scope[k] ?? base[k], [scope, base])]));
  const ease: Record<string, number[]> = {};
  for (const [k, v] of [...Object.entries(base), ...Object.entries(roles)]) {
    const m = /^cubic-bezier\(([^)]+)\)$/.exec(v);
    if (m && k.startsWith("ease")) ease[camel(k)] = m[1].split(",").map(Number);
  }
  const groups = (scope: Vars, hueScope: Vars) => ({
    tones: classes(tonesCss.replace(/--t([nftl]):/g, (_, k: string) => `--${k === "n" ? "c" : k}:`), /\.tn-([a-z]+)\s*\{([^}]*)\}/g, [scope, roles, base]),
    hues: classes(huesCss + ringCss, /\.hue-([A-Za-z]+)\s*\{([^}]*)\}/g, [hueScope, scope, roles, base]),
    glow: glow(scope), shadows: shadows(scope),
  });
  const hueDark = block(huesCss, ":root"), hueLight = block(huesCss, ':root[data-theme="light"]');

  const lit = (o: object) => JSON.stringify(o, null, 2).replace(/"([a-zA-Z0-9]+)":/g, "$1:");
  return `// GENERATED by packages/shared/scripts/gen_tokens.ts from apps/web/src/tokens.css and v4tokens.css. Do not edit:
// change the CSS and run \`npm run tokens\` in apps/mobile. The app's tokens test fails when this file and the CSS differ.

export const palette = ${lit(palette)} as const;

export const dark = ${lit(theme(dark))} as const;

export const light = ${lit(theme(light))} as const;

export type ThemeColours = { readonly [K in keyof typeof dark]: string };

/** Spacing, px: --sp-1 .. --sp-12 */
export const space = ${lit(sized("sp-"))} as const;

/** Type scale, px (type_shape_scale.md): --t-hero (44 on phones, heroWide from 761 px) .. --t-cap */
export const type = ${lit(type)} as const;

/** Corners, px: --r-tag .. --r-pill */
export const radius = ${lit(sized("r-"))} as const;

/** Touch and bar sizes, px */
export const size = ${lit(size)} as const;

/** Motion, ms */
export const duration = ${lit(duration)} as const;

/** Motion curves, as cubic-bezier's four numbers */
export const ease = ${lit(ease)} as const;

/** Colour groups per theme: a tone's text, tint, line and fill (components/tiles.css), a hue's text, tint and line
 *  (components/hues.css, potring.css), the page glow's colour and the buttons' shadows (boxShadow). */
export const groups = ${lit({ dark: groups(dark, hueDark), light: groups({ ...base, ...light }, hueLight) })} as const;
`;
}
