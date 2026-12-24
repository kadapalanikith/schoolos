import { workspaceNavigation, workspaceTabs } from "@schoolos/types";
import type { Href } from "expo-router";
import { useRouter } from "expo-router";
import { StyleSheet, View } from "react-native";
import { AsyncView } from "@/components/async-view";
import { Button } from "@/components/button";
import { OfficeSummary } from "@/components/fees";
import { Notice } from "@/components/notice";
import { Card, StatusPill, Stat, formatDay, hhmm, percentText } from "@/components/ops";
import { Screen } from "@/components/screen";
import { Text } from "@/components/text";
import { api } from "@/lib/api";
import { useAuth, useSession } from "@/lib/auth/auth-context";
import { roleLabel } from "@/lib/format";
import { useAsync } from "@/lib/use-async";
import { space } from "@/theme";

/** Role home built only from the school's real data; empty states say what's missing. */
export default function WorkspaceHome() {
  const session = useSession();
  const { can } = useAuth();
  const router = useRouter();
  const ctx = session.context!;
  const multiple = session.contexts.filter((c) => c.available).length > 1;
  const setupPending = ctx.school_status === "approved";
  return (
    <Screen>
      <View style={styles.top}>
        <Text variant="caption" muted>
          {ctx.kind === "platform" ? "SchoolOS platform" : ctx.school_name} · {roleLabel(ctx.role)}
        </Text>
        <Text variant="title" accessibilityRole="header">
          Hello, {session.user.full_name.split(" ")[0]}
        </Text>
      </View>
      {setupPending && can("school.settings.manage") ? (
        <Notice tone="warning" title="Finish setting up your school">
          Confirm your school's details in the SchoolOS web workspace to activate it for staff and families.
        </Notice>
      ) : null}
      {can("platform.schools.review") ? (
        <Notice title="Platform administration">
          Review applications and manage schools here. Approve, reject and suspend from the web workspace, where every decision has full
          detail.
        </Notice>
      ) : null}
      {setupPending ? null : ctx.role === "teacher" ? (
        <TeacherHome go={(h) => router.push(h)} />
      ) : ctx.role === "student" ? (
        <StudentHome go={(h) => router.push(h)} />
      ) : ctx.role === "parent" ? (
        <ParentHome go={(h) => router.push(h)} />
      ) : ctx.role === "accountant" ? (
        <OfficeSummary />
      ) : ctx.role === "school_admin" ? (
        <AdminHome go={(h) => router.push(h)} />
      ) : null}
      {setupPending || ctx.kind === "platform" ? null : <More go={(h) => router.push(h)} />}
      {multiple ? <Button label="Switch workspace" variant="secondary" onPress={() => router.push("/select-workspace")} /> : null}
    </Screen>
  );
}

type Go = { go: (href: Href) => void };

/** Pages of the app that have no tab of their own for this person. */
const MORE = ["notices", "announcements", "messages", "fees", "exams", "marks", "results", "timetable", "leave"];

function More({ go }: Go) {
  const { permissions } = useSession();
  const { can } = useAuth();
  const notices = useAsync(() => (can("notices.read") ? api.notices.list({ limit: 1 }) : Promise.resolve(null)), []);
  const tabs = workspaceTabs(permissions).map((t) => t.id);
  // Administrators run exams, marks and results from the web workspace.
  const skip = can("exams.manage") ? ["exams", "marks", "results"] : [];
  const items = workspaceNavigation(permissions)
    .flatMap((g) => g.items)
    .filter((i) => MORE.includes(i.id) && !tabs.includes(i.id) && !skip.includes(i.id))
    .sort((a, b) => MORE.indexOf(a.id) - MORE.indexOf(b.id));
  if (!items.length) return null;
  return (
    <View style={styles.actions}>
      {items.map((i) => (
        <Button
          key={i.id}
          label={i.id === "notices" && notices.data?.unread ? `${i.label} (${notices.data.unread} new)` : i.label}
          variant="secondary"
          onPress={() => go(`/app/${i.href}` as Href)}
        />
      ))}
    </View>
  );
}

/** What is due next for this student, from the same records the web agenda uses. */
function ComingUp({ studentId, title = "Coming up" }: { studentId?: string; title?: string }) {
  const state = useAsync(() => api.notices.agenda({ student_id: studentId }), [studentId]);
  return (
    <Card>
      <Text variant="heading">{title}</Text>
      <AsyncView state={state}>
        {(list) =>
          list.length === 0 ? (
            <Text muted>Nothing in the next 30 days.</Text>
          ) : (
            list.slice(0, 6).map((i, n) => (
              <Text key={n}>
                {formatDay(i.starts_on)}
                {i.starts_at ? `, ${hhmm(i.starts_at)}` : ""} · {i.title}
              </Text>
            ))
          )
        }
      </AsyncView>
    </Card>
  );
}

function ClosedNotice({ isWorkingDay, closure }: { isWorkingDay: boolean; closure: string | null }) {
  return isWorkingDay ? null : <Notice title="School is closed today">{closure ?? "Not a working day."}</Notice>;
}

function TeacherHome({ go }: Go) {
  const state = useAsync(() => api.dashboard.teacher(), []);
  return (
    <AsyncView state={state}>
      {(d) => (
        <>
          <Text variant="caption" muted>
            {formatDay(d.today)}
          </Text>
          <ClosedNotice isWorkingDay={d.is_working_day} closure={d.closure} />
          {d.sections.length === 0 ? (
            <Notice title="No classes assigned yet">When your administrator assigns you a section, it appears here.</Notice>
          ) : (
            <Card>
              <Text variant="heading">Your classes today</Text>
              {d.sections.map((s) => (
                <View key={s.section_id} style={styles.row}>
                  <View style={styles.flex}>
                    <Text variant="label">
                      {s.label}
                      {s.is_class_teacher ? " · class teacher" : ""}
                    </Text>
                    <Text variant="caption" muted>
                      {s.counts
                        ? `${s.counts.marked}/${s.counts.total} marked · ${s.counts.absent} absent`
                        : `${s.student_count} students · not taken`}
                    </Text>
                  </View>
                  {d.is_working_day ? (
                    <Button
                      label={s.session_status === "closed" ? "View" : s.session_status === "open" ? "Continue" : "Take"}
                      variant={s.session_status === "closed" ? "ghost" : "primary"}
                      onPress={() => go(`/app/attendance?section=${s.section_id}` as Href)}
                    />
                  ) : null}
                </View>
              ))}
            </Card>
          )}
          {d.periods_today.length ? (
            <Card>
              <Text variant="heading">Your periods today</Text>
              {d.periods_today.map((p) => (
                <Text key={p.slot.id}>
                  {hhmm(p.slot.starts_at)} {p.slot.period_name} · {p.slot.section_label} · {p.slot.subject_name}
                </Text>
              ))}
            </Card>
          ) : null}
          {d.pending_leave_approvals ? (
            <Button
              label={`${d.pending_leave_approvals} leave request(s) to decide`}
              variant="secondary"
              onPress={() => go("/app/leave" as Href)}
            />
          ) : null}
        </>
      )}
    </AsyncView>
  );
}

function StudentHome({ go }: Go) {
  const state = useAsync(() => api.dashboard.student(), []);
  return (
    <AsyncView state={state}>
      {(d) => (
        <>
          <ClosedNotice isWorkingDay={d.is_working_day} closure={d.closure} />
          <Card>
            <Text variant="caption" muted>
              {formatDay(d.today)} · {d.section_label ?? "Not placed in a section yet"}
            </Text>
            <View style={styles.row}>
              <Text variant="heading">Today</Text>
              <StatusPill status={d.today_status} />
            </View>
            {d.is_working_day ? <Button label="Scan class QR" onPress={() => go("/app/attendance/scan" as Href)} /> : null}
          </Card>
          <View style={styles.stats}>
            <Stat label="Attendance this year" value={percentText(d.attendance)} />
            <Stat label="Absences" value={d.attendance.absent} />
          </View>
          <Card>
            <Text variant="heading">Today's timetable</Text>
            {d.timetable_today.length === 0 ? (
              <Text muted>No published timetable for today.</Text>
            ) : (
              d.timetable_today.map((s) => (
                <Text key={s.id}>
                  {hhmm(s.starts_at)} · {s.subject_name} · {s.teacher_name}
                </Text>
              ))
            )}
          </Card>
          <ComingUp />
        </>
      )}
    </AsyncView>
  );
}

function ParentHome({ go }: Go) {
  const state = useAsync(() => api.dashboard.parent(), []);
  return (
    <AsyncView state={state}>
      {(d) => (
        <>
          <ClosedNotice isWorkingDay={d.is_working_day} closure={d.closure} />
          {d.children.length === 0 ? (
            <Notice title="No verified children yet">
              Once the school verifies you as a guardian, your child's attendance appears here.
            </Notice>
          ) : (
            d.children.map((c) => (
              <Card key={c.student_id}>
                <Text variant="heading">{c.full_name}</Text>
                <Text variant="caption" muted>
                  {c.section_label ?? "Not placed in a section yet"}
                </Text>
                <View style={styles.row}>
                  <Text>Today</Text>
                  <StatusPill status={c.today_status} />
                </View>
                <View style={styles.row}>
                  <Text>Attendance this year</Text>
                  <Text variant="label">{percentText(c.attendance)}</Text>
                </View>
                {c.pending_leave ? <Text muted>{c.pending_leave} leave request(s) pending</Text> : null}
                <View style={styles.actions}>
                  <Button label="Attendance" variant="secondary" onPress={() => go(`/app/attendance?student=${c.student_id}` as Href)} />
                  <Button label="Request leave" variant="secondary" onPress={() => go(`/app/leave?student=${c.student_id}` as Href)} />
                  <Button label="Assignments" variant="secondary" onPress={() => go(`/app/assignments?student=${c.student_id}` as Href)} />
                  <Button label="Fees" variant="secondary" onPress={() => go(`/app/fees?student=${c.student_id}` as Href)} />
                  <Button label="Results" variant="secondary" onPress={() => go(`/app/results?student=${c.student_id}` as Href)} />
                </View>
                <ComingUp studentId={c.student_id} title={`Coming up for ${c.full_name}`} />
              </Card>
            ))
          )}
        </>
      )}
    </AsyncView>
  );
}

function AdminHome({ go }: Go) {
  const state = useAsync(() => api.dashboard.admin(), []);
  return (
    <AsyncView state={state}>
      {(d) => (
        <>
          <ClosedNotice isWorkingDay={d.is_working_day} closure={d.closure} />
          {d.setup_checklist.some((c) => !c.done) ? (
            <Notice title="Your school isn't fully set up">
              {`Still to do: ${d.setup_checklist
                .filter((c) => !c.done)
                .map((c) => c.label.toLowerCase())
                .join(", ")}. Use the web workspace for setup.`}
            </Notice>
          ) : null}
          <View style={styles.stats}>
            <Stat label="Active students" value={d.students_active} />
            <Stat label="Registers taken" value={`${d.sections_marked}/${d.sections}`} />
            <Stat label="Present today" value={d.attendance.marked ? d.attendance.present + d.attendance.late : "—"} />
            <Stat label="Absent today" value={d.attendance.marked ? d.attendance.absent : "—"} />
          </View>
          {d.absentees.length ? (
            <Card>
              <Text variant="heading">Absent today</Text>
              {d.absentees.map((a) => (
                <Text key={a.id}>
                  {a.label} <Text muted>· {a.detail}</Text>
                </Text>
              ))}
            </Card>
          ) : null}
          <Button label="Attendance by section" variant="secondary" onPress={() => go("/app/attendance" as Href)} />
        </>
      )}
    </AsyncView>
  );
}

const styles = StyleSheet.create({
  top: { marginTop: space[4], gap: space[1] },
  row: { flexDirection: "row", alignItems: "center", justifyContent: "space-between", gap: space[3] },
  flex: { flex: 1 },
  stats: { flexDirection: "row", flexWrap: "wrap", gap: space[3] },
  actions: { flexDirection: "row", flexWrap: "wrap", gap: space[2] },
});
