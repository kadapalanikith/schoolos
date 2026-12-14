import {
  Activity,
  Award,
  Building2,
  CalendarCheck,
  ChartColumn,
  ClipboardList,
  House,
  IdCard,
  Inbox,
  Layers,
  LayoutDashboard,
  type LucideIcon,
  Megaphone,
  PencilLine,
  ScrollText,
  ShieldCheck,
  Settings,
  Sun,
  UserCog,
  Users,
  Wallet,
} from "lucide-react-native";

const map: Record<string, LucideIcon> = {
  activity: Activity,
  award: Award,
  "building-2": Building2,
  "calendar-check": CalendarCheck,
  "chart-column": ChartColumn,
  "clipboard-list": ClipboardList,
  house: House,
  "id-card": IdCard,
  inbox: Inbox,
  layers: Layers,
  "layout-dashboard": LayoutDashboard,
  megaphone: Megaphone,
  "pencil-line": PencilLine,
  "scroll-text": ScrollText,
  "shield-check": ShieldCheck,
  settings: Settings,
  sun: Sun,
  "user-cog": UserCog,
  users: Users,
  wallet: Wallet,
};

export function NavIcon({ name, color, size = 22 }: { name: string; color: string; size?: number }) {
  const Icon = map[name] ?? LayoutDashboard;
  return <Icon color={color} size={size} strokeWidth={2} />;
}
