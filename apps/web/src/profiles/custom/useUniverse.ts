// Which stocks (#1914): the picker's state, the owner's lists and one ticker's check, without DOM, for both apps. A picked
// stock goes through the same check as Stock lists; only an accepted ticker can be added.
import { useQuery } from "@tanstack/react-query";
import { api } from "../../lib/api";
import { rulesRpc } from "../../lib/rulesRpc";
import { savedSymbols } from "../../lib/tickers";
import { type ListRef } from "./universe";

/** The owner's lists: ids from kb_rules, members from kb_ticker_lists (by name). */
export function useLists() {
  return useQuery({
    queryKey: ["profiles", "universe-lists"],
    queryFn: async (): Promise<ListRef[]> => {
      const lib = (await rulesRpc.rules()) as { lists?: { id: number; name: string; size: number }[] } | null;
      const names = await api.tickerLists().catch(() => null);
      return (lib?.lists ?? []).map((l) => {
        const full = names?.lists.find((x) => x.name === l.name);
        return { id: Number(l.id), name: String(l.name), size: Number(l.size), symbols: full ? savedSymbols(full) : undefined };
      });
    },
    staleTime: 60_000,
  });
}
