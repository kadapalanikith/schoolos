import Svg, { Circle, Rect } from "react-native-svg";
import { useTheme } from "@/theme";

/** The SchoolOS "Day Grid" symbol (see assets/branding/logo). */
export function LogoSymbol({ size = 40 }: { size?: number }) {
  const { colors } = useTheme();
  return (
    <Svg width={size} height={size} viewBox="0 0 64 64" accessibilityLabel="SchoolOS" accessibilityRole="image">
      <Rect x={6} y={6} width={24} height={24} rx={7} fill={colors.primary} />
      <Rect x={6} y={34} width={24} height={24} rx={7} fill={colors.primary} />
      <Rect x={34} y={34} width={24} height={24} rx={7} fill={colors.primary} />
      <Circle cx={46} cy={18} r={12.5} fill="#F5A524" />
    </Svg>
  );
}
