import { ROLE_LABELS, type Role, findNavItem } from "@schoolos/types";
import { Link } from "expo-router";
import { EmptyState } from "@/components/empty-state";
import { Screen } from "@/components/screen";
import { Text } from "@/components/text";
import { NavIcon } from "@/lib/icons";
import { useTheme } from "@/theme";
import { Badge } from "./badge";

/** Honest placeholder: real IA, empty state, and the phase in which it becomes functional. */
export function PreviewSection({ role, path }: { role: Role; path: string }) {
  const { colors } = useTheme();
  const item = findNavItem(role, path);
  if (!item) return null;
  return (
    <Screen>
      <Text muted>{ROLE_LABELS[role]} · preview</Text>
      <Text variant="title" accessibilityRole="header">
        {item.label}
      </Text>
      <Badge label={`Available in ${item.availableIn}`} />
      <EmptyState
        icon={<NavIcon name={item.icon} color={colors.primarySoftForeground} size={26} />}
        title={`${item.label} will appear here`}
        description={item.description}
      />
      <Link href="/" style={{ color: colors.primary, fontSize: 16, paddingVertical: 12 }}>
        ← All roles
      </Link>
    </Screen>
  );
}
