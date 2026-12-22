// The two public values the app needs, from apps/mobile/.env (EXPO_PUBLIC_*, inlined by Expo at build time). The
// same project and publishable key the web uses; row security and the owner-checked kb_* functions decide what they
// read. No secret key, no broker key, no live URL: paper only (CLAUDE.md).
export const SUPABASE_URL = process.env.EXPO_PUBLIC_SUPABASE_URL ?? "";
export const SUPABASE_KEY = process.env.EXPO_PUBLIC_SUPABASE_PUBLISHABLE_KEY ?? "";
export const configured = () => /^https:\/\//.test(SUPABASE_URL) && SUPABASE_KEY.length > 0;
/** The web app's own address (https://…, no key): live prices, the ticker check and stock summaries come from its server.
 *  Empty: the app works without them and says so. */
export const WEB_ORIGIN = /^https:\/\//.test(process.env.EXPO_PUBLIC_WEB_ORIGIN ?? "") ? process.env.EXPO_PUBLIC_WEB_ORIGIN!.replace(/\/+$/, "") : "";
