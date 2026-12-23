// The kb_* answer shapes, as the web declares them (apps/web/src/lib/api.ts). Types only: importing api.ts as a value
// would build the web's Supabase client from Vite's env, which the native app does not have.
export type {
  Daily, Halt, Health, Heartbeat, Ledger, LedgerPos, Level, Me, Overview, Run, Trade, PackItem, Room, RoomSession, TradeDetail } from "../../../apps/web/src/lib/api";
