import { errorMessage } from "@schoolos/api-client";
import { ActivityIndicator, View } from "react-native";
import { useTheme } from "@/theme";
import type { AsyncState } from "@/lib/use-async";
import { Button } from "./button";
import { Notice } from "./notice";

/** Loading / error / content for a useAsync result. */
export function AsyncView<T>({ state, children }: { state: AsyncState<T>; children: (data: T) => React.ReactNode }) {
  const { colors } = useTheme();
  if (state.error) {
    return (
      <Notice tone="danger" title="Couldn't load this">
        {errorMessage(state.error)}
        <Button label="Try again" variant="secondary" onPress={state.reload} />
      </Notice>
    );
  }
  if (state.data === undefined) {
    return (
      <View style={{ padding: 24 }}>
        <ActivityIndicator color={colors.primary} accessibilityLabel="Loading" />
      </View>
    );
  }
  return <>{children(state.data)}</>;
}
