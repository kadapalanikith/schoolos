import { ApiError, errorMessage } from "@schoolos/api-client";
import type { SessionDetail } from "@schoolos/types";
import { useLocalSearchParams } from "expo-router";
import QRCode from "qrcode";
import { useEffect, useMemo, useState } from "react";
import { StyleSheet, View } from "react-native";
import Svg, { Path, Rect } from "react-native-svg";
import { Button } from "@/components/button";
import { Notice } from "@/components/notice";
import { Screen } from "@/components/screen";
import { Text } from "@/components/text";
import { api } from "@/lib/api";
import { space } from "@/theme";

/** Draws a QR matrix as one SVG path (no network, no image service). */
function QrSvg({ value, size }: { value: string; size: number }) {
  const { path, n } = useMemo(() => {
    const qr = QRCode.create(value, { errorCorrectionLevel: "M" });
    const count = qr.modules.size;
    let d = "";
    for (let r = 0; r < count; r++) for (let c = 0; c < count; c++) if (qr.modules.get(r, c)) d += `M${c + 1} ${r + 1}h1v1h-1z`;
    return { path: d, n: count + 2 };
  }, [value]);
  return (
    <Svg width={size} height={size} viewBox={`0 0 ${n} ${n}`} accessibilityLabel="Attendance QR code">
      <Rect width={n} height={n} fill="#fff" />
      <Path d={path} fill="#000" />
    </Svg>
  );
}

/**
 * Teacher shows a rotating QR code from their phone; the live count updates as students
 * check in. Students still need their own signed-in app to be recorded.
 */
export default function QrScreen() {
  const { session: sessionId } = useLocalSearchParams<{ session: string }>();
  const [token, setToken] = useState<string | null>(null);
  const [session, setSession] = useState<SessionDetail | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [expired, setExpired] = useState(false);
  const [nonce, setNonce] = useState(0);

  useEffect(() => {
    if (!sessionId) return;
    let cancelled = false;
    let timer: ReturnType<typeof setTimeout> | undefined;
    const tick = () => {
      api.attendance
        .qrToken(sessionId)
        .then((t) => {
          if (cancelled) return;
          setToken(t.token);
          setExpired(false);
          setError(null);
          timer = setTimeout(tick, Math.max(1, t.rotates_in) * 1000);
        })
        .catch((err: unknown) => {
          if (cancelled) return;
          if (err instanceof ApiError && err.code === "qr_expired") setExpired(true);
          else if (err instanceof ApiError && err.code === "session_closed") {
            setError("This register is closed. QR check-in has ended.");
            return;
          } else if (err instanceof ApiError && err.code === "qr_not_enabled") {
            // First time: switch this register to QR mode.
            api.attendance
              .session(sessionId)
              .then((s) =>
                api.attendance.open({ section_id: s.section_id, session_date: s.session_date, period_id: s.period_id, mode: "qr" }),
              )
              .then(
                () => !cancelled && tick(),
                (e: unknown) => setError(errorMessage(e)),
              );
            return;
          } else setError(errorMessage(err));
          timer = setTimeout(tick, 5000);
        });
    };
    tick();
    const live = setInterval(() => {
      api.attendance.session(sessionId).then(
        (s) => !cancelled && setSession(s),
        () => undefined,
      );
    }, 4000);
    return () => {
      cancelled = true;
      if (timer) clearTimeout(timer);
      clearInterval(live);
    };
  }, [sessionId, nonce]);

  return (
    <Screen>
      <Text variant="title" accessibilityRole="header">
        QR check-in
      </Text>
      {session ? (
        <Text muted>
          {session.section_label} · {session.counts.marked}/{session.counts.total} checked in or marked
        </Text>
      ) : null}
      {expired ? (
        <Notice title="The QR window has ended">
          <Button
            label="Restart QR check-in"
            onPress={() => {
              if (!sessionId) return;
              api.attendance.restartQr(sessionId).then(
                () => setNonce((n) => n + 1),
                (e: unknown) => setError(errorMessage(e)),
              );
            }}
          />
        </Notice>
      ) : token ? (
        <View style={styles.qr}>
          <QrSvg value={token} size={300} />
        </View>
      ) : (
        <Text muted>Preparing code…</Text>
      )}
      {error ? <Notice tone="danger">{error}</Notice> : null}
      <Text variant="caption" muted>
        The code changes every few seconds. Students without a phone can be marked by hand on the register.
      </Text>
    </Screen>
  );
}

const styles = StyleSheet.create({ qr: { alignItems: "center", padding: space[4], backgroundColor: "#fff", borderRadius: 16 } });
