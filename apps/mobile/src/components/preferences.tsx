import { CHANNEL_LABEL, type ChannelPreference } from "@schoolos/types";
import { useState } from "react";
import { StyleSheet, Switch, View } from "react-native";
import { useAction } from "@/components/academics";
import { AsyncView } from "@/components/async-view";
import { Button } from "@/components/button";
import { Notice } from "@/components/notice";
import { Card } from "@/components/ops";
import { Text } from "@/components/text";
import { TextField } from "@/components/text-field";
import { api } from "@/lib/api";
import { useAsync } from "@/lib/use-async";
import { space } from "@/theme";

/** Where the school may write to this person, besides the app. */
export function ContactPreferences() {
  const state = useAsync(() => api.communication.preferences(), []);
  const [changed, setChanged] = useState<ChannelPreference[] | null>(null);
  const [sent, setSent] = useState(false);
  const [code, setCode] = useState("");
  const { busy, error, run } = useAction();
  return (
    <AsyncView state={{ ...state, data: changed ?? state.data }}>
      {(list) => (
        <Card>
          <Text variant="heading">Messages from your school</Text>
          <Text muted>You always see everything here. These only tell you that something is waiting.</Text>
          {error ? <Notice tone="danger">{error}</Notice> : null}
          {list.map((c) => (
            <View key={c.channel} style={styles.gap}>
              <View style={styles.row}>
                <View style={styles.flex}>
                  <Text variant="label">
                    {CHANNEL_LABEL[c.channel]}
                    {c.address_hint ? ` · ${c.address_hint}` : ""}
                  </Text>
                  <Text variant="caption" muted>
                    {!c.address_hint
                      ? "No address is recorded. Ask the school office to add it."
                      : !c.offered
                        ? "Not used by your school."
                        : c.blocked
                          ? "Messages to this address bounced."
                          : c.consent_text}
                  </Text>
                </View>
                <Switch
                  accessibilityLabel={`Messages by ${CHANNEL_LABEL[c.channel]}`}
                  value={c.allowed}
                  disabled={!!busy || !c.address_hint || (!c.offered && !c.allowed)}
                  onValueChange={(allowed) =>
                    void run(c.channel, () => api.communication.savePreference({ channel: c.channel, allowed }).then(setChanged))
                  }
                />
              </View>
              {c.channel === "email" && c.needs_confirmation && c.address_hint ? (
                sent ? (
                  <>
                    <TextField label="Code from the email" keyboardType="number-pad" maxLength={6} value={code} onChangeText={setCode} />
                    <Button
                      label="Confirm"
                      loading={busy === "confirm"}
                      disabled={!/^\d{6}$/.test(code)}
                      onPress={() => void run("confirm", () => api.communication.confirmEmail(code).then(setChanged))}
                    />
                  </>
                ) : (
                  <Button
                    label="Confirm this email address"
                    variant="secondary"
                    loading={busy === "send"}
                    onPress={() => void run("send", () => api.communication.sendEmailCode().then(() => setSent(true)))}
                  />
                )
              ) : null}
            </View>
          ))}
        </Card>
      )}
    </AsyncView>
  );
}

const styles = StyleSheet.create({
  row: { flexDirection: "row", alignItems: "center", gap: space[3] },
  flex: { flex: 1, gap: 2 },
  gap: { gap: space[2] },
});
