// Company names (symbols.json, scripts/sp500_names.py). Only the lazy pages show them (Positions, Position detail, Stock
// lists, the retired Strategy pages, Report), so the whole file stays out of the first load; a logo tile reads only its
// cut (data/logodata.ts). Lane sizeroom, 14 Dec 2026.
import meta from "../data/symbols.json";
import type { SymbolMeta } from "../data/logodata";

const META = meta as Record<string, SymbolMeta>;

/** The company's name, else the ticker itself. */
export const companyName = (s: string) => META[s]?.name ?? s;
