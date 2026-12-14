import { type ThemeColors, fontSize, radius, space, theme as tokens, touchTarget } from "@schoolos/tokens";
import { createContext, useContext } from "react";
import { useColorScheme } from "react-native";

export interface AppTheme {
  scheme: "light" | "dark";
  colors: ThemeColors;
}

const ThemeContext = createContext<AppTheme | null>(null);

export function ThemeProvider({ children }: { children: React.ReactNode }) {
  const scheme = useColorScheme() === "dark" ? "dark" : "light";
  return <ThemeContext.Provider value={{ scheme, colors: tokens[scheme] }}>{children}</ThemeContext.Provider>;
}

export function useTheme(): AppTheme {
  const ctx = useContext(ThemeContext);
  if (!ctx) throw new Error("useTheme must be used inside <ThemeProvider>");
  return ctx;
}

export const fonts = {
  regular: "Figtree_400Regular",
  medium: "Figtree_500Medium",
  semibold: "Figtree_600SemiBold",
  bold: "Figtree_700Bold",
  display: "BricolageGrotesque_700Bold",
} as const;

export { fontSize, radius, space, touchTarget };
