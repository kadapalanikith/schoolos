import type { SlotOut, TimetableView } from "@schoolos/types";
import { useLocalSearchParams } from "expo-router";
import { useEffect, useState } from "react";
import { StyleSheet, View } from "react-native";
import { AsyncView } from "@/components/async-view";
import { Button } from "@/components/button";
import { Notice } from "@/components/notice";
import { Card, hhmm } from "@/components/ops";
import { Screen } from "@/components/screen";
import { Text } from "@/components/text";
import { api } from "@/lib/api";
import { useAuth, useSession } from "@/lib/auth/auth-context";
import { useAsync } from "@/lib/use-async";
import { space } from "@/theme";

const DAYS = ["", "Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"];

/** Day-at-a-time timetable (a full week grid doesn't fit a phone). */
function DayView({ view, today, teacher }: { view: TimetableView; today: number; teacher: boolean }) {
  const days = [...view.working_days].sort();
  const [day, setDay] = useState(days.includes(today) ? today : (days[0] ?? 1));
  if (!view.version) return <Notice title="No timetable published yet">Your school hasn't published a timetable for this year.</Notice>;
  const slots = view.slots.filter((s) => s.weekday === day).sort((a, b) => a.period_sequence - b.period_sequence);
  return (
    <>
      <View style={styles.wrap}>
        {days.map((d) => (
          <Button
            key={d}
            label={DAYS[d]!.slice(0, 3)}
            variant={d === day ? "primary" : "secondary"}
            onPress={() => setDay(d)}
            accessibilityLabel={DAYS[d]}
          />
        ))}
      </View>
      <Card>
        <Text variant="heading">
          {DAYS[day]}
          {day === today ? " (today)" : ""}
        </Text>
        {slots.length === 0 ? <Text muted>No lessons.</Text> : null}
        {slots.map((s: SlotOut) => (
          <View key={s.id} style={styles.slot}>
            <Text variant="label" style={styles.time}>
              {hhmm(s.starts_at)}
            </Text>
            <View style={styles.flex}>
              <Text variant="label">{s.subject_name}</Text>
              <Text variant="caption" muted>
                {s.period_name} · {teacher ? s.section_label : s.teacher_name}
                {s.room_name ? ` · ${s.room_name}` : ""}
              </Text>
            </View>
          </View>
        ))}
      </Card>
    </>
  );
}

export default function TimetableScreen() {
  const { can } = useAuth();
  const session = useSession();
  const params = useLocalSearchParams<{ student?: string }>();
  const parent = can("timetable.read.linked_children");
  const ctx = useAsync(() => api.config.context(), []);
  const children = useAsync(() => (parent ? api.me.children() : Promise.resolve([])), [parent]);
  const [studentId, setStudentId] = useState(params.student ?? "");
  useEffect(() => {
    const first = children.data?.[0];
    if (parent && !studentId && first) setStudentId(first.student_id);
  }, [children.data, parent, studentId]);
  const view = useAsync(
    () => (parent ? (studentId ? api.me.timetable(studentId) : Promise.resolve(null)) : api.me.timetable()),
    [parent, studentId],
  );

  if (!can("timetable.read.own") && !parent)
    return (
      <Screen>
        <Notice>Timetable editing is in the web workspace.</Notice>
      </Screen>
    );
  return (
    <Screen>
      <Text variant="title" accessibilityRole="header">
        Timetable
      </Text>
      {parent && (children.data?.length ?? 0) > 1 ? (
        <View style={styles.wrap}>
          {children.data!.map((c) => (
            <Button
              key={c.student_id}
              label={c.full_name}
              variant={c.student_id === studentId ? "primary" : "secondary"}
              onPress={() => setStudentId(c.student_id)}
            />
          ))}
        </View>
      ) : null}
      {parent && children.data?.length === 0 ? (
        <Notice title="No verified children yet">The timetable appears once the school verifies you as a guardian.</Notice>
      ) : null}
      <AsyncView state={view}>
        {(v) => (v ? <DayView view={v} today={ctx.data?.weekday ?? 1} teacher={session.context?.role === "teacher"} /> : null)}
      </AsyncView>
    </Screen>
  );
}

const styles = StyleSheet.create({
  wrap: { flexDirection: "row", flexWrap: "wrap", gap: space[2] },
  slot: { flexDirection: "row", gap: space[3], alignItems: "flex-start" },
  time: { width: 52 },
  flex: { flex: 1 },
});
