// The two public values the app needs, from apps/mobile/.env (EXPO_PUBLIC_*, inlined by Expo at build time). The
// same project and publishable key the web uses; row security and the owner-checked kb_* functions decide what they
// read. No secret key, no broker key, no live URL: paper only (CLAUDE.md).
export const SUPABASE_URL = process.env.EXPO_PUBLIC_SUPABASE_URL ?? "";
export const SUPABASE_KEY = process.env.EXPO_PUBLIC_SUPABASE_PUBLISHABLE_KEY ?? "";
/** The dashboard's own web address (https://...), for company logos, live prices, the ticker check and
 *  stock summaries: the app asks the same small functions
 *  there as the web does, signed in as the owner. Empty: tickers instead of logos, prices from the last close. */
export const WEB_URL = (process.env.EXPO_PUBLIC_WEB_URL ?? "").trim().replace(/\/+$/, "").replace(/^(?!https:\/\/).*$/, "");
export const configured = () => /^https:\/\//.test(SUPABASE_URL) && SUPABASE_KEY.length > 0;
