// The logo data a tile needs, cut from the web's two data files as its build does (vite.config.ts `logoData`).
import symbols from "../../web/src/data/symbols.json";
import { type LogoMeta, type SymbolMeta, logoMeta } from "../../web/src/data/logodata";

const meta: Record<string, LogoMeta> = logoMeta(symbols as Record<string, SymbolMeta>);
export default meta;
