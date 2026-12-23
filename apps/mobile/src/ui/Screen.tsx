// A page: the glow, the header, the scrolling column with the web's phone margins, and (on a page pushed over the tabs)
// the tab bar. Pull to refresh when the page can.
import { router } from "expo-router";
import { type ComponentProps, type ReactNode, useContext, useState } from "react";
import { KeyboardAvoidingView, RefreshControl, ScrollView, View } from "react-native";
import { type Anchor } from "@kaibot/shared/glow";
import { useTheme } from "../theme";
import { AppHeader } from "./AppHeader";
import { Credit } from "./Credit";
import { ErrorBoundary } from "./ErrorBoundary";
import { Icon } from "./Icon";
import { PageGlow } from "./PageGlow";
import { Press } from "./Press";
import { TabBar } from "./TabBar";
import { T } from "./Text";
import { InTabs } from "./inTabs";
import { keyboardBehavior, useEdges } from "./platform";

export interface ScreenProps { children: ReactNode; anchor?: Anchor; /** the page's name, as an h1 */ title?: string; /** "‹ Portfolio": where the page came from */ back?: string | { label: string; to?: string };
  /** a page over the tabs draws the tab bar itself (default: when it has `back`) */ tabs?: boolean; header?: "app" | "plain" | "none"; onRefresh?: () => unknown; refreshing?: boolean;
  /** stays under the scrolling part: a page's one action */ footer?: ReactNode; scrollRef?: ComponentProps<typeof ScrollView>["ref"]; /** no scrolling of its own (a list that scrolls itself) */ fixed?: boolean; /** and no margins: the list has them */ flush?: boolean; /** stays at the top while the page scrolls under it, and what comes after it (the Custom wizard's picture over its controls) */ sticky?: ReactNode; after?: ReactNode; /** what stands in when the page itself breaks (Safety) */ fallback?: (retry: () => void) => ReactNode; testID?: string }

export function Screen({ children, anchor = "more", title, back, tabs = back !== undefined, header = "app", onRefresh, refreshing, footer, scrollRef, fixed = false, flush = false, sticky, after, fallback, testID }: ScreenProps) {
  // without a tab bar below it the page itself keeps clear of the phone's own bar (Android's buttons, the iPhone's home line)
  const t = useTheme(), [pulling, setPulling] = useState(false), alone = !useContext(InTabs) && !tabs, edge = useEdges(), under = alone ? edge.bottom : 0;
  const pull = onRefresh && (() => { setPulling(true); void Promise.resolve(onRefresh()).finally(() => setPulling(false)); });
  const top = (
    <>
      {back !== undefined && <BackLink {...(typeof back === "string" ? { label: back } : back)} />}
      {title !== undefined && <T size="xl" weight="600" accessibilityRole="header">{title}</T>}
    </>
  );
  const inside = <ErrorBoundary name={title ?? anchor} fallback={fallback}>{children}</ErrorBoundary>;
  const pad = { padding: t.space[4], gap: t.space[4] };
  return (
    <View style={{ flex: 1 }} testID={testID}>
      <PageGlow anchor={anchor} />
      {header !== "none" && <AppHeader run={header === "app"} />}
      <KeyboardAvoidingView behavior={keyboardBehavior} style={{ flex: 1 }}>
        {fixed ? <View style={[{ flex: 1 }, !flush && pad, !footer && under > 0 && { paddingBottom: under }]}>{top}{inside}</View> : (
          <ScrollView testID="screen-scroll" ref={scrollRef} stickyHeaderIndices={sticky ? [1] : undefined} style={{ flex: 1 }} contentContainerStyle={[!sticky && pad, { flexGrow: 1, paddingBottom: t.space[2] + (footer ? 0 : under) }]} keyboardShouldPersistTaps="handled" keyboardDismissMode="on-drag" showsVerticalScrollIndicator={false}
            refreshControl={pull ? <RefreshControl refreshing={refreshing ?? pulling} onRefresh={pull} tintColor={t.c.text3} colors={[t.c.accent]} progressBackgroundColor={t.c.surface} /> : undefined}>
            {sticky ? [<View key="top" style={pad}>{top}{inside}</View>,
              <View key="sticky" style={{ paddingHorizontal: t.space[4], paddingVertical: t.space[2], backgroundColor: t.c.bg, borderBottomWidth: 1, borderBottomColor: t.c.line }}>{sticky}</View>, <View key="after" style={pad}>{after}</View>] : <>{top}{inside}</>}
            {header === "app" && <View style={{ flexGrow: 1, justifyContent: "flex-end" }}><Credit /></View>}
          </ScrollView>
        )}
        {footer && <View testID="screen-footer" style={{ paddingHorizontal: t.space[4], paddingTop: t.space[3], paddingBottom: Math.max(t.space[3], under && under + t.space[1]), backgroundColor: t.c.bg, borderTopWidth: 1, borderTopColor: t.c.surface2 }}>{footer}</View>}
      </KeyboardAvoidingView>
      {tabs && <TabBar />}
    </View>
  );
}
/** "‹ Portfolio": back to where the owner came from, or to `to` when the page was opened on its own. */
export function BackLink({ label, to }: { label: string; to?: string }) {
  const t = useTheme();
  return (
    <Press accessibilityRole="link" accessibilityLabel={`Back to ${label}`} onPress={() => { if (router.canGoBack()) router.back(); else router.replace((to ?? "/") as never); }}
      style={{ flexDirection: "row", alignItems: "center", alignSelf: "flex-start", minHeight: t.size.tap, marginVertical: -8, gap: 2 }}>
      <Icon d="back" size={16} color={t.c.accentText} /><T size="sm" tone="accent">{label}</T>
    </Press>
  );
}
