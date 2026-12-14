// The four states every screen has, in the web's words (components/States.tsx, Skeleton.tsx, the offline strip).
import { ActivityIndicator, View } from "react-native";
import { useTheme } from "../theme";
import { Button } from "./Button";
import { Card } from "./Screen";
import { T } from "./Text";

export function Loading({ what }: { what: string }) {
  const t = useTheme();
  return (
    <View accessibilityRole="progressbar" accessibilityLabel={`Loading ${what}`} style={{ padding: t.space[8], alignItems: "center", gap: t.space[3] }}>
      <ActivityIndicator color={t.c.text3} />
      <T size="sm" tone="text3">{`Loading ${what}…`}</T>
    </View>
  );
}
export function ErrorState({ what, error, retry }: { what: string; error: unknown; retry?: () => void }) {
  const msg = error instanceof Error ? error.message : String(error ?? "");
  return (
    <Card>
      <T accessibilityRole="alert" size="lg" weight="600">{`${what} could not be loaded`}</T>
      {msg ? <T size="sm" tone="text2">{msg}</T> : null}
      {retry && <Button label="Try again" onPress={retry} />}
    </Card>
  );
}
export function Empty({ title, children }: { title: string; children?: string }) {
  return <Card><T size="lg" weight="600">{title}</T>{children ? <T size="sm" tone="text2">{children}</T> : null}</Card>;
}
/** The strip under the header while this device is offline: the figures are the last ones read, and say when. */
export function OfflineStrip({ since }: { since: number | null }) {
  const t = useTheme();
  const at = since ? new Intl.DateTimeFormat(undefined, { hour: "2-digit", minute: "2-digit" }).format(since) : null;
  return (
    <View accessibilityRole="alert" style={{ backgroundColor: t.c.amberTint, borderRadius: t.radius.row, padding: t.space[3] }}>
      <T size="sm" tone="amber">{`Offline. ${at ? `These figures are from ${at}.` : "Nothing could be read yet."} They update when the connection is back.`}</T>
    </View>
  );
}
