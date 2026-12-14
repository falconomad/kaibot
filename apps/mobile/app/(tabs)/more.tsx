// More (page map v5 section 5): Results, Rule, Settings, Help, then Sign out.
import { Link, type Href } from "expo-router";
import { Pressable, View } from "react-native";
import { useAuth } from "@/auth";
import { useTheme } from "@/theme";
import { Button } from "@/ui/Button";
import { Screen } from "@/ui/Screen";
import { T } from "@/ui/Text";

const ROWS: [Href, string, string][] = [
  ["/results", "Results", "How it has done, week by week"],
  ["/rule", "Rule", "What kaibo follows; your level"],
  ["/settings", "Settings", "Appearance, people, sign-in, runs"],
  ["/help", "Help", "How kaibo decides, and the words"],
];

export default function More() {
  const t = useTheme();
  const { signOut } = useAuth();
  return (
    <Screen>
      <View style={{ backgroundColor: t.c.surface, borderRadius: t.radius.card }}>
        {ROWS.map(([href, title, sub]) => (
          <Link key={title} href={href} asChild>
            <Pressable accessibilityRole="link" style={{ minHeight: t.size.row, paddingHorizontal: t.space[4], justifyContent: "center",
              borderBottomColor: t.c.line, borderBottomWidth: 1 }}>
              <T weight="600">{title}</T>
              <T size="sm" tone="text2">{sub}</T>
            </Pressable>
          </Link>
        ))}
      </View>
      <Button label="Sign out" onPress={() => void signOut()} />
    </Screen>
  );
}
