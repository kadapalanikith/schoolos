import type { Role } from "@schoolos/types";
import { useLocalSearchParams } from "expo-router";
import { PreviewSection } from "@/components/preview-section";

export default function RoleHome() {
  const { role } = useLocalSearchParams<{ role: Role }>();
  return <PreviewSection role={role} path="" />;
}
