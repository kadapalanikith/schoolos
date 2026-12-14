import {
  Activity,
  Briefcase,
  CalendarDays,
  Clock,
  Plane,
  SlidersHorizontal,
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
} from "lucide-react";

/** Explicit map keeps bundles small (no dynamic import of every lucide icon). */
const map: Record<string, LucideIcon> = {
  activity: Activity,
  briefcase: Briefcase,
  "calendar-days": CalendarDays,
  clock: Clock,
  plane: Plane,
  "sliders-horizontal": SlidersHorizontal,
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

export function NavIcon({ name, className }: { name: string; className?: string }) {
  const Icon = map[name] ?? LayoutDashboard;
  return <Icon className={className} aria-hidden />;
}

export const iconNames = Object.keys(map);
