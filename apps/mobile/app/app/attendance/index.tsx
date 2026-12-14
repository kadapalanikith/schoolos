import { errorMessage } from "@schoolos/api-client";
import type { StudentAttendance } from "@schoolos/types";
import { type Href, useLocalSearchParams, useRouter } from "expo-router";
import { useEffect, useState } from "react";
import { Pressable, StyleSheet, View } from "react-native";
import { AsyncView } from "@/components/async-view";
import { Button } from "@/components/button";
import { Notice } from "@/components/notice";
import { Card, StatusPill, Stat, formatDay, percentText } from "@/components/ops";
import { MobileRegister } from "@/components/register";
import { Screen } from "@/components/screen";
import { Text } from "@/components/text";
import { api } from "@/lib/api";
import { useAuth } from "@/lib/auth/auth-context";
import { useAsync } from "@/lib/use-async";
import { space, useTheme } from "@/theme";

export default function AttendanceScreen() {
  const { can } = useAuth();
  if (can("attendance.mark") || can("attendance.read.school")) return <StaffAttendance />;
  if (can("attendance.read.linked_children")) return <ParentAttendance />;
  if (can("attendance.read.self")) return <MyAttendance />;
  return (
    <Screen>
      <Notice tone="danger">You don't have access to attendance.</Notice>
    </Screen>
  );
}

function StaffAttendance() {
  const { can } = useAuth();
  const { colors } = useTheme();
  const router = useRouter();
  const params = useLocalSearchParams<{ section?: string; period?: string }>();
  const isAdmin = can("attendance.read.school");
  const ctx = useAsync(() => api.config.context(), []);
  const list = useAsync(
    () =>
      isAdmin
        ? api.attendance.overview().then((o) =>
            o.rows.map((r) => ({
              id: r.section_id,
              label: r.section_label,
              detail: r.counts ? `${r.counts.marked}/${r.counts.total} marked` : "not taken",
            })),
          )
        : api.me
            .teaching()
            .then((t) => t.sections.map((s) => ({ id: s.section_id, label: s.label, detail: `${s.student_count} students` }))),
    [isAdmin],
  );
  const periods = useAsync(
    () => (ctx.data?.attendance_mode === "period" ? api.timetable.periods() : Promise.resolve([])),
    [ctx.data?.attendance_mode],
  );
  const [sessionId, setSessionId] = useState<string | null>(null);
  const [openError, setOpenError] = useState<string | null>(null);
  const needsPeriod = ctx.data?.attendance_mode === "period";

  useEffect(() => {
    setSessionId(null);
    setOpenError(null);
    if (!params.section || (needsPeriod && !params.period) || !ctx.data) return;
    api.attendance
      .open({ section_id: params.section, period_id: params.period ?? null })
      .then((s) => setSessionId(s.id))
      .catch((err: unknown) => setOpenError(errorMessage(err)));
  }, [params.section, params.period, needsPeriod, ctx.data]);

  return (
    <Screen>
      <Text variant="title" accessibilityRole="header">
        Attendance
      </Text>
      <AsyncView state={ctx}>
        {(c) =>
          !c.active_year ? (
            <Notice tone="warning" title="No active academic year">
              Your school hasn't started an academic year yet.
            </Notice>
          ) : !c.is_working_day ? (
            <Notice title="School is closed today">{c.closure ?? "Not a working day."}</Notice>
          ) : params.section ? (
            <>
              <Button label="All sections" variant="ghost" onPress={() => router.setParams({ section: undefined, period: undefined })} />
              {needsPeriod ? (
                <View style={styles.wrap}>
                  {(periods.data ?? [])
                    .filter((p) => p.kind === "lesson")
                    .map((p) => (
                      <Button
                        key={p.id}
                        label={p.name}
                        variant={params.period === p.id ? "primary" : "secondary"}
                        onPress={() => router.setParams({ period: p.id })}
                      />
                    ))}
                </View>
              ) : null}
              {openError ? <Notice tone="danger">{openError}</Notice> : null}
              {sessionId ? <MobileRegister key={sessionId} sessionId={sessionId} /> : null}
            </>
          ) : (
            <AsyncView state={list}>
              {(sections) =>
                sections.length === 0 ? (
                  <Notice title={isAdmin ? "No sections this year" : "No classes assigned"}>
                    {isAdmin ? "Add classes and sections in the web workspace." : "Your administrator assigns teachers to sections."}
                  </Notice>
                ) : (
                  <View style={styles.gap}>
                    {sections.map((s) => (
                      <Pressable
                        key={s.id}
                        accessibilityRole="button"
                        onPress={() => router.setParams({ section: s.id })}
                        style={[styles.item, { borderColor: colors.border, backgroundColor: colors.surface }]}
                      >
                        <Text variant="heading">{s.label}</Text>
                        <Text variant="caption" muted>
                          {s.detail}
                        </Text>
                      </Pressable>
                    ))}
                  </View>
                )
              }
            </AsyncView>
          )
        }
      </AsyncView>
    </Screen>
  );
}

function Record({ data }: { data: StudentAttendance }) {
  return (
    <>
      <View style={styles.wrap}>
        <Stat label="Attendance" value={percentText(data.summary)} />
        <Stat label="Absent" value={data.summary.absent} />
        <Stat label="Late" value={data.summary.late} />
      </View>
      <Card>
        <Text variant="heading">Day by day</Text>
        {data.days.length === 0 ? <Text muted>No attendance recorded yet this year.</Text> : null}
        {data.days.slice(0, 60).map((d) => (
          <View key={d.session_id} style={styles.between}>
            <Text>
              {formatDay(d.session_date)}
              {d.period_name ? ` · ${d.period_name}` : ""}
            </Text>
            <StatusPill status={d.status} />
          </View>
        ))}
      </Card>
    </>
  );
}

function MyAttendance() {
  const router = useRouter();
  const { can } = useAuth();
  const state = useAsync(() => api.me.attendance(), []);
  return (
    <Screen>
      <Text variant="title" accessibilityRole="header">
        My attendance
      </Text>
      {can("attendance.qr.check_in") ? <Button label="Scan class QR" onPress={() => router.push("/app/attendance/scan" as Href)} /> : null}
      <AsyncView state={state}>{(d) => <Record data={d} />}</AsyncView>
    </Screen>
  );
}

function ParentAttendance() {
  const params = useLocalSearchParams<{ student?: string }>();
  const children = useAsync(() => api.me.children(), []);
  const [studentId, setStudentId] = useState(params.student ?? "");
  useEffect(() => {
    const first = children.data?.[0];
    if (!studentId && first) setStudentId(first.student_id);
  }, [children.data, studentId]);
  const record = useAsync(() => (studentId ? api.attendance.student(studentId) : Promise.resolve(null)), [studentId]);
  return (
    <Screen>
      <Text variant="title" accessibilityRole="header">
        Attendance
      </Text>
      <AsyncView state={children}>
        {(list) =>
          list.length === 0 ? (
            <Notice title="No verified children yet">Once the school verifies you as a guardian, attendance appears here.</Notice>
          ) : list.length > 1 ? (
            <View style={styles.wrap}>
              {list.map((c) => (
                <Button
                  key={c.student_id}
                  label={c.full_name}
                  variant={c.student_id === studentId ? "primary" : "secondary"}
                  onPress={() => setStudentId(c.student_id)}
                />
              ))}
            </View>
          ) : null
        }
      </AsyncView>
      {studentId ? <AsyncView state={record}>{(d) => (d ? <Record data={d} /> : null)}</AsyncView> : null}
    </Screen>
  );
}

const styles = StyleSheet.create({
  gap: { gap: space[2] },
  wrap: { flexDirection: "row", flexWrap: "wrap", gap: space[2] },
  between: { flexDirection: "row", justifyContent: "space-between", alignItems: "center" },
  item: { borderWidth: 1, borderRadius: 12, padding: space[4], gap: 2 },
});
