import { errorMessage } from "@schoolos/api-client";
import type { AttendanceStatus, SessionDetail } from "@schoolos/types";
import { type Href, useRouter } from "expo-router";
import { useCallback, useEffect, useMemo, useState } from "react";
import { Alert, StyleSheet, View } from "react-native";
import { Button } from "@/components/button";
import { Notice } from "@/components/notice";
import { Card, StatusPicker, StatusPill, failureText, formatDay } from "@/components/ops";
import { Text } from "@/components/text";
import { TextField } from "@/components/text-field";
import { api } from "@/lib/api";
import { space, useTheme } from "@/theme";

/**
 * Mobile register. Marks stay a local draft (shown as "unsaved") until the server confirms
 * the save; a failed save keeps the draft so nothing typed is lost.
 */
export function MobileRegister({ sessionId }: { sessionId: string }) {
  const router = useRouter();
  const { colors } = useTheme();
  const [session, setSession] = useState<SessionDetail | null>(null);
  const [loadError, setLoadError] = useState<unknown>(null);
  const [draft, setDraft] = useState<Record<string, AttendanceStatus>>({});
  const [saving, setSaving] = useState(false);
  const [message, setMessage] = useState<{ tone: "success" | "danger"; text: string } | null>(null);
  const [reason, setReason] = useState("");

  const load = useCallback(() => {
    setLoadError(null);
    api.attendance.session(sessionId).then(setSession, setLoadError);
  }, [sessionId]);
  useEffect(load, [load]);

  const changes = useMemo(
    () =>
      session
        ? session.roster
            .filter((e) => draft[e.student_id] && draft[e.student_id] !== e.record?.status)
            .map((e) => ({ student_id: e.student_id, status: draft[e.student_id]! }))
        : [],
    [draft, session],
  );

  if (loadError && !session)
    return (
      <Notice tone="danger" title="Couldn't open the register">
        <Text>{errorMessage(loadError)}</Text>
        <Button label="Try again" variant="secondary" onPress={load} />
      </Notice>
    );
  if (!session) return <Text muted>Opening register…</Text>;
  const closed = session.status === "closed";

  const save = () => {
    setSaving(true);
    setMessage(null);
    api.attendance
      .mark(session.id, { records: changes, reason: closed ? reason : null })
      .then((s) => {
        setSession(s);
        setDraft({});
        setReason("");
        setMessage({ tone: "success", text: `Saved ${changes.length} mark(s).` });
      })
      .catch((err: unknown) => setMessage({ tone: "danger", text: failureText(err) }))
      .finally(() => setSaving(false));
  };

  const close = () =>
    Alert.alert(
      "Close this register?",
      "Unmarked students become absent (or excused if on approved leave). You can still correct marks with a reason.",
      [
        { text: "Cancel", style: "cancel" },
        {
          text: "Close register",
          style: "destructive",
          onPress: () => {
            setSaving(true);
            api.attendance
              .close(session.id)
              .then((s) => {
                setSession(s);
                setMessage({ tone: "success", text: "Register closed." });
              })
              .catch((err: unknown) => setMessage({ tone: "danger", text: failureText(err) }))
              .finally(() => setSaving(false));
          },
        },
      ],
    );

  return (
    <View style={styles.gap}>
      <Card>
        <Text variant="heading">
          {session.section_label}
          {session.period_name ? ` · ${session.period_name}` : ""}
        </Text>
        <Text variant="caption" muted>
          {formatDay(session.session_date)} · {closed ? "closed" : "open"} · {session.counts.marked}/{session.counts.total} marked ·{" "}
          {session.counts.absent} absent
        </Text>
        {session.can_edit && !closed ? (
          <View style={styles.row}>
            <Button
              label="Mark unmarked present"
              variant="secondary"
              onPress={() => {
                const next = { ...draft };
                for (const e of session.roster) if (!e.record && !e.on_leave) next[e.student_id] = "present";
                setDraft(next);
              }}
            />
            <Button label="Show QR" variant="secondary" onPress={() => router.push(`/app/attendance/qr?session=${session.id}` as Href)} />
          </View>
        ) : null}
      </Card>
      {closed && session.can_edit ? (
        <Notice tone="warning" title="Closed register">
          Changes are corrections: give a reason before saving.
        </Notice>
      ) : null}
      {session.roster.length === 0 ? <Notice>No students are enrolled in this section for this date.</Notice> : null}
      {session.roster.map((e) => (
        <View key={e.student_id} style={[styles.student, { borderColor: colors.border, backgroundColor: colors.surface }]}>
          <View style={styles.rowBetween}>
            <Text variant="label" style={styles.flex}>
              {e.roll_number ? `${e.roll_number}. ` : ""}
              {e.full_name}
            </Text>
            <StatusPill status={e.record?.status} />
          </View>
          {e.on_leave ? (
            <Text variant="caption" muted>
              On approved {e.on_leave} leave
            </Text>
          ) : null}
          {session.can_edit ? (
            <View style={styles.rowBetween}>
              <StatusPicker
                name={e.full_name}
                value={draft[e.student_id] ?? e.record?.status}
                onChange={(s) => setDraft({ ...draft, [e.student_id]: s })}
              />
              {draft[e.student_id] && draft[e.student_id] !== e.record?.status ? (
                <Text variant="caption" style={{ color: colors.warning }}>
                  Unsaved
                </Text>
              ) : null}
            </View>
          ) : null}
        </View>
      ))}
      {message ? <Notice tone={message.tone}>{message.text}</Notice> : null}
      {session.can_edit ? (
        <>
          {closed && changes.length ? (
            <TextField label="Reason for correction" value={reason} onChangeText={setReason} maxLength={500} />
          ) : null}
          <Button
            label={changes.length ? `Save ${changes.length} change(s)` : "No changes to save"}
            loading={saving}
            disabled={!changes.length || (closed && reason.trim().length < 3)}
            onPress={save}
          />
          {!closed ? <Button label="Close register" variant="ghost" disabled={changes.length > 0 || saving} onPress={close} /> : null}
        </>
      ) : null}
    </View>
  );
}

const styles = StyleSheet.create({
  gap: { gap: space[3] },
  row: { flexDirection: "row", flexWrap: "wrap", gap: space[2] },
  rowBetween: { flexDirection: "row", alignItems: "center", justifyContent: "space-between", gap: space[2] },
  flex: { flex: 1 },
  student: { borderWidth: 1, borderRadius: 12, padding: space[3], gap: space[2] },
});
