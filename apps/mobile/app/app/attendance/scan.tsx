import { ApiError } from "@schoolos/api-client";
import type { QrCheckInResult } from "@schoolos/types";
import { type BarcodeScanningResult, CameraView, useCameraPermissions } from "expo-camera";
import { useRouter } from "expo-router";
import { useCallback, useRef, useState } from "react";
import { Linking, StyleSheet, View } from "react-native";
import { Button } from "@/components/button";
import { Notice } from "@/components/notice";
import { Card, StatusPill, failureText, formatDay } from "@/components/ops";
import { Screen } from "@/components/screen";
import { Text } from "@/components/text";
import { api } from "@/lib/api";
import { useAuth } from "@/lib/auth/auth-context";
import { radius, space } from "@/theme";

const PREFIX = "SOSQR1.";

const MESSAGES: Record<string, string> = {
  qr_expired: "That code has expired. Scan the code currently on the screen.",
  qr_invalid: "That isn't a valid attendance code for your school.",
  session_closed: "This register is already closed. Ask your teacher.",
  not_on_register: "You aren't on this class's register. If that's wrong, tell your teacher.",
  student_inactive: "Your student record isn't active. Contact the school office.",
  rate_limited: "Too many attempts. Wait a minute and try again.",
};

type Phase = { kind: "scanning" } | { kind: "sending" } | { kind: "done"; result: QrCheckInResult } | { kind: "failed"; text: string };

/**
 * Student QR check-in. The code only proves the student saw the class screen recently: the
 * server records attendance for the signed-in student, and only if they're on the register.
 * Success is shown only after the server confirms.
 */
export default function ScanScreen() {
  const { can } = useAuth();
  const router = useRouter();
  const [permission, requestPermission] = useCameraPermissions();
  const [phase, setPhase] = useState<Phase>({ kind: "scanning" });
  const busy = useRef(false);

  const onScan = useCallback((scan: BarcodeScanningResult) => {
    if (busy.current) return;
    const token = scan.data?.trim() ?? "";
    busy.current = true;
    if (!token.startsWith(PREFIX)) {
      // Never send arbitrary QR contents (links, payments) to the server.
      setPhase({ kind: "failed", text: "That isn't a SchoolOS attendance code." });
      return;
    }
    setPhase({ kind: "sending" });
    api.attendance
      .checkIn(token)
      .then((result) => setPhase({ kind: "done", result }))
      .catch((err: unknown) =>
        setPhase({ kind: "failed", text: err instanceof ApiError && MESSAGES[err.code] ? MESSAGES[err.code]! : failureText(err) }),
      );
  }, []);

  const again = () => {
    busy.current = false;
    setPhase({ kind: "scanning" });
  };

  if (!can("attendance.qr.check_in"))
    return (
      <Screen>
        <Notice tone="danger">Only students check in with a class QR code.</Notice>
      </Screen>
    );

  return (
    <Screen>
      <Text variant="title" accessibilityRole="header">
        Scan class QR
      </Text>
      {!permission ? (
        <Text muted>Checking camera permission…</Text>
      ) : !permission.granted ? (
        <Notice title="Camera access needed">
          <Text>SchoolOS uses the camera only to read your class's attendance code. Nothing is recorded or uploaded.</Text>
          {permission.canAskAgain ? (
            <Button label="Allow camera" onPress={() => void requestPermission()} />
          ) : (
            <Button label="Open settings" variant="secondary" onPress={() => void Linking.openSettings()} />
          )}
          <Text variant="caption" muted>
            Can't use the camera? Ask your teacher to mark you present.
          </Text>
        </Notice>
      ) : phase.kind === "scanning" ? (
        <>
          <View style={styles.frame}>
            <CameraView
              style={StyleSheet.absoluteFill}
              facing="back"
              barcodeScannerSettings={{ barcodeTypes: ["qr"] }}
              onBarcodeScanned={onScan}
            />
          </View>
          <Text muted>Point your camera at the code your teacher is showing.</Text>
        </>
      ) : phase.kind === "sending" ? (
        <Notice title="Checking in…">Recording your attendance. Keep the app open.</Notice>
      ) : phase.kind === "done" ? (
        <Card>
          <Text variant="heading">{phase.result.status === "recorded" ? "You're checked in" : "Already checked in"}</Text>
          <StatusPill status={phase.result.attendance_status} />
          <Text muted>
            {phase.result.section_label} · {formatDay(phase.result.session_date)}
            {phase.result.period_name ? ` · ${phase.result.period_name}` : ""}
          </Text>
          <Button label="Done" onPress={() => router.replace("/app")} />
        </Card>
      ) : (
        <>
          <Notice tone="danger" title="Not checked in">
            {phase.text}
          </Notice>
          <Button label="Scan again" onPress={again} />
        </>
      )}
    </Screen>
  );
}

const styles = StyleSheet.create({
  frame: { aspectRatio: 1, width: "100%", borderRadius: radius.lg, overflow: "hidden", backgroundColor: "#000", marginTop: space[2] },
});
