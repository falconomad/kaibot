// The build's cut of the logo data (vite.config.ts `logoData`, src/data/logodata.ts).
declare module "virtual:kb-logo-meta" {
  const meta: Record<string, import("./logodata").LogoMeta>;
  export default meta;
}
declare module "virtual:kb-logo-tiles" {
  const tiles: Record<string, import("./logodata").TileColours>;
  export default tiles;
}
