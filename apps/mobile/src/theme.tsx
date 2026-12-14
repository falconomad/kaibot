// Dark and light, from the web's tokens (packages/shared/src/tokens.ts, generated from apps/web/src/tokens.css).
// The system setting decides, as the web's "System" theme does; Settings' own choice comes with the Settings issue.
import { createContext, useContext, type ReactNode } from "react";
import { useColorScheme } from "react-native";
import { dark, light, radius, size, space, type } from "@kaibot/shared/tokens";

export type Colours = { [K in keyof typeof dark]: string };
export interface Theme { scheme: "dark" | "light"; c: Colours; space: typeof space; type: typeof type; radius: typeof radius; size: typeof size }
export const makeTheme = (scheme: "dark" | "light"): Theme => ({ scheme, c: scheme === "light" ? light : dark, space, type, radius, size });

const Ctx = createContext<Theme>(makeTheme("dark"));
export function ThemeProvider({ children, scheme }: { children: ReactNode; scheme?: "dark" | "light" }) {
  const sys = useColorScheme();
  return <Ctx.Provider value={makeTheme(scheme ?? (sys === "light" ? "light" : "dark"))}>{children}</Ctx.Provider>;
}
export const useTheme = () => useContext(Ctx);
