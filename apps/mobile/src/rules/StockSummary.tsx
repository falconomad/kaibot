// What a company is, its news and dates, in plain words (the web's StockSummary; display only, never a trade).
import { useQuery } from "@tanstack/react-query";
import { View } from "react-native";
import { NAME } from "@kaibot/shared/brand";
import { day } from "@kaibot/shared/fmt";
import { actionsLine, creditLine, earningsLine, newsNote } from "@kaibot/shared/summary";
import { SummaryShape } from "../portfolio/StockSummary";
import { T } from "../ui/Text";
import { Arrive } from "../ui/arrive";
import { api } from "../webapi";
import { Note } from "./parts";

export function StockSummary({ symbol, hideEmpty = false }: { symbol: string; /** a stock's own sheet leaves the block out when there is no card */ hideEmpty?: boolean }) {
  const q = useQuery({ queryKey: ["stockSummary", symbol], queryFn: () => api.stockSummary(symbol), staleTime: 30 * 60_000, refetchOnWindowFocus: false, retry: false }), s = q.data;
  if (hideEmpty && q.isSuccess && !s) return null;
  return (
    <View style={{ gap: 8 }}>
      <T weight="600" accessibilityRole="header">In plain words</T>
      {q.isPending ? <View accessible accessibilityRole="progressbar" accessibilityLabel={`Loading the summary for ${symbol}`} style={{ gap: 8 }}><SummaryShape size="md" /></View>
        : q.isError ? <Note>{"Couldn't load the summary. The rest of this page is unaffected."}</Note>
        : !s ? <T tone="text2">{`No summary for ${symbol} yet. ${NAME} writes one the first time a stock is opened on a trading day, when summaries are switched on.`}</T>
        : <Arrive gap={8}>
          {s.about ? <T>{s.about}</T> : null}
          {s.news.length > 0 ? s.news.map((n, i) => <View key={i} accessible><T>{n.text}</T><T size="cap" tone="text2">{`${n.source ? `${n.source} · ` : ""}${day(n.date)}`}</T></View>) : <T tone="text2">{newsNote(s)}</T>}
          <T>{earningsLine(s)}</T><T>{actionsLine(s)}</T><T size="cap" tone="text2">{creditLine(s)}</T>
        </Arrive>}
    </View>
  );
}
