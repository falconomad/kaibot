import type { ReactNode } from "react";
import { View } from "react-native";
import { useTheme } from "../theme";
import { T } from "./Text";
/** One name and its value on a line (the web's `.kv`), a hairline above every one but the first. */
export function KV({ k, children, first = false }: { k: ReactNode; children: ReactNode; first?: boolean }) {
  const t = useTheme();
  return (
    <View accessible style={{ flexDirection: "row", alignItems: "baseline", justifyContent: "space-between", gap: t.space[4], paddingVertical: t.space[2], borderTopWidth: first ? 0 : 1, borderTopColor: t.c.line }}>
      {typeof k === "string" ? <T size="sm" tone="text2" style={{ flexShrink: 1 }}>{k}</T> : k}
      {typeof children === "string" || typeof children === "number" || Array.isArray(children) ? <T size="sm" weight="600" style={{ textAlign: "right", flexShrink: 1 }}>{children}</T> : children}
    </View>
  );
}
