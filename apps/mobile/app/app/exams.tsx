import type { ExamSlot } from "@schoolos/types";
import { ForChild, Pill, num } from "@/components/academics";
import { AsyncView } from "@/components/async-view";
import { Notice } from "@/components/notice";
import { Card, formatDay, hhmm } from "@/components/ops";
import { Screen } from "@/components/screen";
import { Text } from "@/components/text";
import { api } from "@/lib/api";
import { useAuth } from "@/lib/auth/auth-context";
import { useAsync } from "@/lib/use-async";

export default function Exams() {
  const { can } = useAuth();
  return (
    <Screen>
      <Text variant="title" accessibilityRole="header">
        Exams
      </Text>
      {can("marks.read.linked_children") ? (
        <ForChild>{(c) => <Slots load={() => api.exams.child(c.student_id)} />}</ForChild>
      ) : can("marks.read.self") || can("marks.enter") ? (
        <Slots load={() => api.exams.mine()} />
      ) : (
        <Notice>Exams are set up and published from the web workspace.</Notice>
      )}
    </Screen>
  );
}

function Slots({ load }: { load: () => Promise<ExamSlot[]> }) {
  const state = useAsync(load, []);
  return (
    <AsyncView state={state}>
      {(list) => {
        if (list.length === 0) return <Notice title="No exams scheduled">The timetable appears here when the school publishes it.</Notice>;
        const exams = new Map<string, ExamSlot[]>();
        for (const s of list) exams.set(s.exam_id, [...(exams.get(s.exam_id) ?? []), s]);
        return [...exams.values()].map((slots) => (
          <Card key={slots[0]!.exam_id}>
            <Text variant="heading">{slots[0]!.exam_name}</Text>
            {slots[0]!.instructions ? <Text muted>{slots[0]!.instructions}</Text> : null}
            {slots.map((s) => (
              <Slot key={`${s.sitting_id}${s.role}`} s={s} />
            ))}
          </Card>
        ));
      }}
    </AsyncView>
  );
}

function Slot({ s }: { s: ExamSlot }) {
  const time = s.starts_at && s.ends_at ? `${hhmm(s.starts_at)} to ${hhmm(s.ends_at)}` : null;
  return (
    <>
      <Text variant="label">
        {s.subject_name}
        {s.role === "student" ? "" : ` · ${s.section_label}`}
      </Text>
      <Text>
        {s.held_on ? formatDay(s.held_on) : "Date to be announced"}
        {time ? ` · ${time}` : ""}
        {s.room_name ? ` · ${s.room_name}` : ""} · {num(s.max_marks)} marks
      </Text>
      {s.role === "invigilator" ? <Pill label="You supervise" tone="info" /> : null}
      {s.syllabus ? (
        <Text variant="caption" muted>
          {s.syllabus}
        </Text>
      ) : null}
    </>
  );
}
