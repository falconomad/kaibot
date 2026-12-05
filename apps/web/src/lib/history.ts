// #1015: the 10-year daily history of custom-list tickers (migration 0062). Saving a list with new tickers asks
// "Download 10 years of history for backtesting?"; Yes queues them (kb_request_history) and the Mac's night job
// downloads them with the index names' fetch. Each ticker then shows queued, downloading, ready, or failed with the
// reason (kb_history_status). Parsed defensively: anything unknown is "none", server text is plain text.

export type HistoryState = "none" | "queued" | "downloading" | "ready" | "failed";
export interface HistoryItem {
  symbol: string; status: HistoryState; reason: string | null; inIndex: boolean;
  firstBar: string | null; lastBar: string | null; sessions: number | null;
}

const STATES: HistoryState[] = ["none", "queued", "downloading", "ready", "failed"];
const text = (v: unknown) => (typeof v === "string" && v.trim() ? v : null);

export function parseHistory(raw: unknown): HistoryItem[] {
  const items = (raw as { items?: unknown } | null)?.items;
  if (!Array.isArray(items)) return [];
  return items.flatMap((x): HistoryItem[] => {
    const r = x as Record<string, unknown> | null;
    const symbol = text(r?.symbol);
    if (!r || !symbol) return [];
    const st = STATES.includes(r.status as HistoryState) ? (r.status as HistoryState) : "none";
    const n = Number(r.sessions);
    return [{ symbol: symbol.toUpperCase(), status: st, reason: text(r.reason), inIndex: r.in_index === true,
      firstBar: text(r.first_bar), lastBar: text(r.last_bar), sessions: r.sessions != null && Number.isFinite(n) ? n : null }];
  });
}

/** Tickers to offer the download for: those never asked (a failed one has its own "Ask again"). */
export const toAsk = (items: HistoryItem[]) => items.filter((i) => i.status === "none" && !i.inIndex).map((i) => i.symbol);
/** Still waiting for the night job: the statuses are asked again now and then. */
export const waiting = (items: HistoryItem[]) => items.some((i) => i.status === "queued" || i.status === "downloading");

export const QUESTION = "Download 10 years of history for backtesting?";
export const WHEN = "It downloads with the night's data refresh, before the next open.";
export const NO_DB = "History downloads need a database update that isn't applied yet. Your list is saved.";

/** The status words of one ticker (the visible line and its accessible name). */
export function historyWords(i: HistoryItem): { label: string; detail: string | null } {
  switch (i.status) {
    case "ready":
      if (i.inIndex) return { label: "Ready", detail: "downloaded every night with the index" };
      return { label: "Ready", detail: [i.firstBar && i.lastBar ? `${i.firstBar} to ${i.lastBar}` : null,
        i.sessions != null ? `${i.sessions.toLocaleString("en-US")} trading days` : null, i.reason].filter(Boolean).join(" · ") || null };
    case "queued": return { label: "Queued", detail: "downloads tonight" };
    case "downloading": return { label: "Downloading", detail: null };
    case "failed": return { label: "Failed", detail: i.reason ?? "The download failed." };
    default: return { label: "No history yet", detail: "not downloaded, so it can't be backtested" };
  }
}
