// "In plain words" (the web's components/StockSummary.tsx): what the company does, its latest news, its next earnings.
// Server text is untrusted: it is only ever drawn as text.
import { useQuery } from "@tanstack/react-query";
import { View } from "react-native";
import { SUMMARY_FAILED, actionsLine, creditLine, earningsLine, newsMeta, newsNote, noSummary } from "@kaibot/shared/summary";
import { useTheme } from "../theme";
import { Ghost } from "../ui/Skeleton";
import { type Size, T } from "../ui/Text";
import { Arrive } from "../ui/arrive";
import { api } from "../webapi";

/** The card in grey, line for line as it mostly comes: what the company does, three headlines with their day, the earnings, the
 *  corporate action, who wrote it (owner, 26 Dec 2026: two bars became twelve lines and the whole sheet jumped up). */
const SHAPE = ["Company Holdings, Inc.: Health Care, listed on NEW YORK STOCK EXCHANGE, INC.", ...[0, 1, 2].map(() => ["Company Announces Its Third Quarter Fiscal 2027 Earnings Release Date", "Fool.at · Wed 23 Dec"] as const),
  "Next earnings: Mon 25 Jan 2027, after the close", "No corporate action announced"], CREDIT = "From Finnhub profile, Alpaca news, Finnhub earnings calendar and Alpaca corporate actions, Sat 26 Dec. Not reworded by AI.";
export function SummaryShape({ size, raised }: { size: Size; raised?: boolean }) {
  return <>{SHAPE.map((x, i) => (typeof x === "string" ? <Ghost key={i} size={size} raised={raised}>{x}</Ghost> : <View key={i} style={{ gap: 2 }}><Ghost size={size} raised={raised}>{x[0]}</Ghost><Ghost size="cap" raised={raised}>{x[1]}</Ghost></View>))}<Ghost size="cap" raised={raised}>{CREDIT}</Ghost></>;
}

/** `hideEmpty`: nothing at all when there is no card yet; where the summary is the whole sheet the sentence stays. */
export function StockSummary({ symbol, hideEmpty = false }: { symbol: string; hideEmpty?: boolean }) {
  const t = useTheme(), q = useQuery({ queryKey: ["stockSummary", symbol], queryFn: () => api.stockSummary(symbol), staleTime: 30 * 60_000, refetchOnWindowFocus: false, retry: false }), s = q.data;
  if (hideEmpty && q.isSuccess && !s) return null;
  const line = (x: string | null, muted = false) => (x ? <T size="sm" tone={muted ? "text2" : "text"}>{x}</T> : null);
  return (
    <View testID="summary" accessibilityState={{ busy: q.isPending }} style={{ gap: t.space[2], padding: t.space[4], borderWidth: 1, borderColor: t.c.line, borderRadius: t.radius.row, backgroundColor: t.c.surface2 }}>
      <T weight="600" accessibilityRole="header">In plain words</T>
      {q.isPending ? <View accessible accessibilityRole="progressbar" accessibilityLabel={`Loading the summary for ${symbol}`} style={{ gap: t.space[2] }}><SummaryShape size="sm" raised /></View>
        : q.isError ? <T size="cap" tone="text2" accessibilityLiveRegion="polite">{SUMMARY_FAILED}</T> : !s ? line(noSummary(symbol), true) : (
          <Arrive gap={t.space[2]}>
            {line(s.about)}
            {s.news.length > 0 ? s.news.map((n, i) => <View key={i} accessible style={{ gap: 2 }}><T size="sm">{n.text}</T><T size="cap" tone="text2">{newsMeta(n)}</T></View>) : line(newsNote(s), true)}
            {line(earningsLine(s))}{line(actionsLine(s))}
            <T size="cap" tone="text2">{creditLine(s)}</T>
          </Arrive>)}
    </View>
  );
}
