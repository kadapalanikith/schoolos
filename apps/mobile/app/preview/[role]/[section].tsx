import type { Role } from "@schoolos/types";
import { useLocalSearchParams } from "expo-router";
import { PreviewSection } from "@/components/preview-section";

export default function RoleSection() {
  const { role, section } = useLocalSearchParams<{ role: Role; section: string }>();
  return <PreviewSection role={role} path={section} />;
}
