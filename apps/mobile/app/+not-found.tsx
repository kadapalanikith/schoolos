import { Link } from "expo-router";
import { EmptyState } from "@/components/empty-state";
import { Screen } from "@/components/screen";

export default function NotFound() {
  return (
    <Screen>
      <EmptyState title="This screen isn't here" description="The link may be old or mistyped." />
      <Link href="/">Go home</Link>
    </Screen>
  );
}
