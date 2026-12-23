// "In plain words" (the web's components/StockSummary.tsx): what the company does, its latest news, its next earnings.
// Server text is untrusted: it is only ever drawn as text.
import { useQuery } from "@tanstack/react-query";
import { View } from "react-native";
import { SUMMARY_FAILED, actionsLine, creditLine, earningsLine, newsMeta, newsNote, noSummary } from "@kaibot/shared/summary";
import { useTheme } from "../theme";
import { Bar } from "../ui/Skeleton";
import { T } from "../ui/Text";
import { api } from "../webapi";

/** `hideEmpty`: nothing at all when there is no card yet; where the summary is the whole sheet the sentence stays. */
export function StockSummary({ symbol, hideEmpty = false }: { symbol: string; hideEmpty?: boolean }) {
  const t = useTheme(), q = useQuery({ queryKey: ["stockSummary", symbol], queryFn: () => api.stockSummary(symbol), staleTime: 30 * 60_000, refetchOnWindowFocus: false, retry: false }), s = q.data;
  if (hideEmpty && q.isSuccess && !s) return null;
  const line = (x: string | null, muted = false) => (x ? <T size="sm" tone={muted ? "text2" : "text"}>{x}</T> : null);
  return (
    <View testID="summary" accessibilityState={{ busy: q.isPending }} style={{ gap: t.space[2], padding: t.space[4], borderWidth: 1, borderColor: t.c.line, borderRadius: t.radius.row, backgroundColor: t.c.surface2 }}>
      <T weight="600" accessibilityRole="header">In plain words</T>
      {q.isPending ? <View accessible accessibilityRole="progressbar" accessibilityLabel={`Loading the summary for ${symbol}`} style={{ gap: t.space[2] }}><Bar h={15} /><Bar h={15} w="70%" /></View>
        : q.isError ? <T size="cap" tone="text2" accessibilityLiveRegion="polite">{SUMMARY_FAILED}</T> : !s ? line(noSummary(symbol), true) : (
          <>
            {line(s.about)}
            {s.news.length > 0 ? s.news.map((n, i) => <View key={i} accessible style={{ gap: 2 }}><T size="sm">{n.text}</T><T size="cap" tone="text2">{newsMeta(n)}</T></View>) : line(newsNote(s), true)}
            {line(earningsLine(s))}{line(actionsLine(s))}
            <T size="cap" tone="text2">{creditLine(s)}</T>
          </>)}
    </View>
  );
}
