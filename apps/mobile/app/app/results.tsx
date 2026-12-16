import type { ExamHistoryItem, ReportCardListItem, ResultOut, StudentProgress, SubjectResult } from "@schoolos/types";
import { useState } from "react";
import { StyleSheet, View } from "react-native";
import { Choice, DocumentButton, ForChild, Meter, Pill, num, pct } from "@/components/academics";
import { AsyncView } from "@/components/async-view";
import { Notice } from "@/components/notice";
import { Card, Stat } from "@/components/ops";
import { Screen } from "@/components/screen";
import { Text } from "@/components/text";
import { api } from "@/lib/api";
import { useAuth } from "@/lib/auth/auth-context";
import { formatDate } from "@/lib/format";
import { useAsync } from "@/lib/use-async";
import { space } from "@/theme";

type Tab = "marks" | "cards" | "progress";
interface Source {
  results: () => Promise<ResultOut[]>;
  cards: () => Promise<ReportCardListItem[]>;
  progress: () => Promise<StudentProgress>;
}

/** Published results only: the API never sends anything the school hasn't published. */
export default function Results() {
  const { can } = useAuth();
  return (
    <Screen>
      <Text variant="title" accessibilityRole="header">
        Results
      </Text>
      {can("marks.read.linked_children") ? (
        <ForChild>
          {(c) => (
            <Tabs
              source={{
                results: () => api.marks.child(c.student_id),
                cards: () => api.reportCards.child(c.student_id),
                progress: () => api.analytics.child(c.student_id),
              }}
            />
          )}
        </ForChild>
      ) : can("marks.read.self") ? (
        <Tabs source={{ results: api.marks.mine, cards: api.reportCards.mine, progress: api.analytics.mine }} />
      ) : (
        <Notice tone="danger">You don&apos;t have access to this page.</Notice>
      )}
    </Screen>
  );
}

function Tabs({ source }: { source: Source }) {
  const [tab, setTab] = useState<Tab>("marks");
  return (
    <>
      <Choice
        label="Show"
        value={tab}
        options={[
          ["marks", "Marks"],
          ["cards", "Report cards"],
          ["progress", "Progress"],
        ]}
        onChange={setTab}
      />
      {tab === "marks" ? (
        <Marks load={source.results} />
      ) : tab === "cards" ? (
        <Cards load={source.cards} />
      ) : (
        <Progress load={source.progress} />
      )}
    </>
  );
}

function Outcome({ result }: { result: "pass" | "fail" | null }) {
  return result ? <Pill label={result === "pass" ? "Passed" : "Not passed"} tone={result === "pass" ? "success" : "danger"} /> : null;
}

const STATE = { absent: "Absent", exempt: "Exempt", missing: "Not recorded" } as const;
const marksText = (s: SubjectResult) => (s.status === "scored" ? `${num(s.marks)}/${num(s.max_marks)}` : STATE[s.status]);

function Marks({ load }: { load: () => Promise<ResultOut[]> }) {
  const state = useAsync(load, []);
  return (
    <AsyncView state={state}>
      {(list) =>
        list.length === 0 ? (
          <Notice title="No published results yet">Marks appear here when the school publishes them.</Notice>
        ) : (
          list.map((r) => (
            <Card key={r.id}>
              <Text variant="heading">{r.exam_name}</Text>
              <Text variant="caption" muted>
                {r.section_label} · {r.term_name ? `${r.term_name}, ` : ""}
                {r.academic_year_name} · published {formatDate(r.published_at)}
                {r.version > 1 ? " (corrected)" : ""}
              </Text>
              {r.subjects.map((s) => (
                <View key={s.subject_id}>
                  <View style={styles.between}>
                    <Text style={styles.flex}>{s.subject_name}</Text>
                    <Text variant="label">
                      {marksText(s)}
                      {s.grade ? ` · ${s.grade}` : ""}
                    </Text>
                  </View>
                  {s.remark ? (
                    <Text variant="caption" muted>
                      {s.remark}
                    </Text>
                  ) : null}
                </View>
              ))}
              <View style={styles.between}>
                <Text variant="label" style={styles.flex}>
                  Total
                </Text>
                <Text variant="label">
                  {num(r.obtained)}/{num(r.maximum)} · {pct(r.percent)}
                  {r.grade ? ` · ${r.grade}` : ""}
                </Text>
              </View>
              {r.rank !== null ? <Text>Rank in class: {r.rank}</Text> : null}
              <Outcome result={r.result} />
            </Card>
          ))
        )
      }
    </AsyncView>
  );
}

function Cards({ load }: { load: () => Promise<ReportCardListItem[]> }) {
  const state = useAsync(load, []);
  return (
    <AsyncView state={state}>
      {(list) =>
        list.length === 0 ? (
          <Notice title="No report cards yet">Report cards appear here when the school publishes them.</Notice>
        ) : (
          list.map((c) => (
            <Card key={c.id}>
              <Text variant="heading">{c.title}</Text>
              <Text variant="caption" muted>
                {c.section_label} · {c.term ? `${c.term}, ` : ""}
                {c.academic_year} · published {formatDate(c.published_at)}
              </Text>
              <Text>
                {pct(c.percent)}
                {c.grade ? ` · ${c.grade}` : ""}
              </Text>
              <Outcome result={c.result} />
              <DocumentButton
                label="Open PDF"
                url={api.reportCards.pdfUrl(c.id)}
                fileName={`${c.title} ${c.academic_year}.pdf`}
                mime="application/pdf"
              />
            </Card>
          ))
        )
      }
    </AsyncView>
  );
}

function Progress({ load }: { load: () => Promise<StudentProgress> }) {
  const state = useAsync(load, []);
  const [subject, setSubject] = useState("");
  return (
    <AsyncView state={state}>
      {(p) => {
        const points: ExamHistoryItem[] = p.subjects.find((s) => s.subject_id === subject)?.points ?? p.exams;
        return (
          <>
            <View style={styles.stats}>
              <Stat label="Assignments handed in" value={`${p.assignments_submitted}/${p.assignments_set}`} />
              <Stat label="Overdue" value={p.assignments_overdue} />
            </View>
            <Card>
              <Text variant="heading">Across exams</Text>
              {p.exams.length === 0 ? (
                <Text muted>No published results yet.</Text>
              ) : (
                <>
                  <Choice
                    label="Subject"
                    value={subject}
                    options={[["", "Overall"] as const, ...p.subjects.map((s) => [s.subject_id, s.subject_name] as const)]}
                    onChange={setSubject}
                  />
                  {points.map((x) => (
                    <Meter
                      key={x.exam_id}
                      label={x.exam_name}
                      value={x.percent}
                      detail={[x.term_name, x.grade ? `grade ${x.grade}` : null].filter(Boolean).join(" · ") || undefined}
                    />
                  ))}
                </>
              )}
            </Card>
            <Card>
              <Text variant="heading">Feedback on assignments</Text>
              {p.feedback.length === 0 ? <Text muted>No feedback yet.</Text> : null}
              {p.feedback.map((f) => (
                <View key={f.assignment_id}>
                  <Text variant="label">
                    {f.title} · {f.subject_name}
                    {f.marks !== null ? ` · ${num(f.marks)}/${num(f.max_marks)}` : ""}
                  </Text>
                  {f.feedback ? <Text>{f.feedback}</Text> : null}
                </View>
              ))}
            </Card>
          </>
        );
      }}
    </AsyncView>
  );
}

const styles = StyleSheet.create({
  stats: { flexDirection: "row", flexWrap: "wrap", gap: space[3] },
  between: { flexDirection: "row", justifyContent: "space-between", gap: space[3] },
  flex: { flex: 1 },
});
