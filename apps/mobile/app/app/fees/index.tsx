import { FamilyFees, OfficeSummary, OwnFees } from "@/components/fees";
import { Notice } from "@/components/notice";
import { Screen } from "@/components/screen";
import { Text } from "@/components/text";
import { useAuth } from "@/lib/auth/auth-context";

export default function Fees() {
  const { can } = useAuth();
  return (
    <Screen>
      <Text variant="title" accessibilityRole="header">
        Fees
      </Text>
      {can("fees.manage") ? (
        <OfficeSummary />
      ) : can("fees.read.linked_children") ? (
        <FamilyFees />
      ) : can("fees.read.self") ? (
        <OwnFees />
      ) : (
        <Notice tone="danger">You don&apos;t have access to this page.</Notice>
      )}
    </Screen>
  );
}
