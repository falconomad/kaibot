import colours from "../../web/src/data/logo_colors.json";
import { type TileColours, liveTiles } from "../../web/src/data/logodata";

const tiles: Record<string, TileColours> = liveTiles(colours as unknown as Record<string, TileColours>);
export default tiles;
