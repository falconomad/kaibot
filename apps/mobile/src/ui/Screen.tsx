import type { ReactNode } from "react";
import { RefreshControl, ScrollView, View, type ViewStyle } from "react-native";
import { useTheme } from "../theme";

/** A page: the paper background, the 16 px side margin, pull to refresh when the page can. */
export function Screen({ children, onRefresh, refreshing = false }: { children: ReactNode; onRefresh?: () => void; refreshing?: boolean }) {
  const t = useTheme();
  return (
    <ScrollView style={{ flex: 1, backgroundColor: t.c.bg }} contentContainerStyle={{ padding: t.space[4], gap: t.space[4] }}
      refreshControl={onRefresh ? <RefreshControl refreshing={refreshing} onRefresh={onRefresh} tintColor={t.c.text3} /> : undefined}>
      {children}
    </ScrollView>
  );
}
export function Card({ children, style }: { children: ReactNode; style?: ViewStyle }) {
  const t = useTheme();
  return <View style={[{ backgroundColor: t.c.surface, borderRadius: t.radius.card, padding: t.space[4], gap: t.space[2] }, style]}>{children}</View>;
}
