// The live check of a stock list's tickers (the web's RuleListPick), under a picked theme.
import { router } from "expo-router";
import { View } from "react-native";
import { LIST_MIN, type ListInfo } from "@kaibot/shared/rules";
import { type Item } from "@kaibot/shared/tickers";
import { useTheme } from "../theme";
import { Button } from "../ui/Button";
import { CompanyTile } from "../ui/CompanyTile";
import { T } from "../ui/Text";
import { Note, useSaid } from "./parts";
import { listHref } from "./nav";

const order = (i: Item) => (i.state === "refused" || i.state === "error" ? 0 : i.state === "slow" || i.state === "checking" ? 1 : 2);
/** A tally, then the refused and still-checking tickers with their reason, then the rest. */
export function ListCheck({ items, info, retry, editLink = true, holds = null }: { items: Item[]; info: ListInfo; retry: (s: string) => void; editLink?: boolean; /** the rule's "Buys from the top" */ holds?: number | null }) {
  const t = useTheme(), need = Math.max(LIST_MIN, holds ?? LIST_MIN);
  const tally = `${info.accepted} accepted${info.refused.length ? ` · ${info.refused.length} refused` : ""}${info.checking ? ` · ${info.checking} checking` : ""}${info.accepted < need && !info.checking ? (holds ? ` · the rule holds ${holds}, so it needs at least ${need}` : ` · a rule needs at least ${need}`) : ""}`;
  useSaid(info.checking ? "" : tally);
  return (
    <View style={{ gap: t.space[3] }}>
      <Note>{tally}</Note>
      <View accessibilityLabel={`Tickers in ${info.name}`} style={{ flexDirection: "row", flexWrap: "wrap", gap: t.space[2] }}>
        {[...items].sort((a, b) => order(a) - order(b)).map((i) => {
          const no = i.state === "refused" || i.state === "error", wait = i.state === "checking" || i.state === "slow";
          return (
            <View key={i.symbol} accessible={i.state !== "slow"} accessibilityLabel={i.state === "accepted" ? `${i.symbol}, accepted` : i.state === "checking" ? `${i.symbol}, checking` : i.state === "slow" ? `${i.symbol}, waiting for the checker` : `${i.symbol}, refused: ${i.reason ?? ""}`}
              style={{ flexDirection: "row", alignItems: "center", gap: t.space[2], minHeight: t.size.tap, maxWidth: "100%", paddingHorizontal: t.space[3], paddingVertical: t.space[1], borderRadius: no ? t.radius.row : t.radius.pill, borderWidth: 1, borderStyle: wait ? "dashed" : "solid", borderColor: no ? t.c.lossLine : t.c.line, backgroundColor: no ? t.c.lossTint : t.c.surface2 }}>
              {i.state === "accepted" && <CompanyTile symbol={i.symbol} size={28} />}
              <T size="sm" weight="600" style={i.state === "refused" ? { textDecorationLine: "line-through" } : undefined}>{i.symbol}</T>
              {i.state === "checking" && <Note>Checking</Note>}
              {i.state === "slow" && <><Note>Waiting for the checker</Note><Button kind="link" label="Retry" onPress={() => retry(i.symbol)} /></>}
              {no && <T size="cap" style={{ flexShrink: 1 }}>{`${i.state === "error" ? "Not checked" : "Refused"} · ${i.reason}`}</T>}
            </View>
          );
        })}
      </View>
      {editLink && <View><Note>To change this list, edit it in My lists.</Note><Button kind="link" go label="My lists" onPress={() => router.push(listHref(info.name) as never)} /></View>}
    </View>
  );
}
