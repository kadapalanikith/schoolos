import type { AssignmentStatus, StudentAssignment } from "@schoolos/types";
import { type Href, useRouter } from "expo-router";
import { useState } from "react";
import { StyleSheet, View } from "react-native";
import { Choice, ForChild, Pill, WorkPill, num, when } from "@/components/academics";
import { AsyncView } from "@/components/async-view";
import { Button } from "@/components/button";
import { Notice } from "@/components/notice";
import { Card } from "@/components/ops";
import { Screen } from "@/components/screen";
import { Text } from "@/components/text";
import { TextField } from "@/components/text-field";
import { api } from "@/lib/api";
import { useAuth } from "@/lib/auth/auth-context";
import { useAsync } from "@/lib/use-async";
import { space } from "@/theme";

export default function Assignments() {
  const { can } = useAuth();
  return (
    <Screen>
      <Text variant="title" accessibilityRole="header">
        Assignments
      </Text>
      {can("assignments.submit") ? (
        <Work load={(due) => api.homework.mine({ due })} open />
      ) : can("assignments.read.linked_children") ? (
        <ForChild>{(c) => <Work load={(due) => api.homework.child(c.student_id, { due })} />}</ForChild>
      ) : can("assignments.manage.assigned") || can("assignments.read.school") ? (
        <Given manage={can("assignments.manage.assigned")} />
      ) : (
        <Notice tone="danger">You don&apos;t have access to this page.</Notice>
      )}
    </Screen>
  );
}

// ---- students and guardians ------------------------------------------------------------------------

type Due = "upcoming" | "past";

function Work({ load, open }: { load: (due: Due) => Promise<StudentAssignment[]>; open?: boolean }) {
  const router = useRouter();
  const [due, setDue] = useState<Due>("upcoming");
  const [subject, setSubject] = useState("");
  const state = useAsync(() => load(due), [due]);
  return (
    <>
      <Choice
        label="Show"
        value={due}
        options={[
          ["upcoming", "Due now"],
          ["past", "Past due date"],
        ]}
        onChange={(d) => {
          setDue(d);
          setSubject("");
        }}
      />
      <AsyncView state={state}>
        {(list) => {
          const subjects = [...new Map(list.map((a) => [a.subject_id, a.subject_name])).entries()];
          const shown = subject ? list.filter((a) => a.subject_id === subject) : list;
          return (
            <>
              {subjects.length > 1 ? (
                <Choice label="Subject" value={subject} options={[["", "All subjects"] as const, ...subjects]} onChange={setSubject} />
              ) : null}
              {shown.length === 0 ? (
                <Notice>{due === "upcoming" ? "Nothing due. New work appears here." : "Nothing here yet."}</Notice>
              ) : null}
              {shown.map((a) => (
                <Card key={a.id}>
                  <Text variant="heading">{a.title}</Text>
                  <Text muted>
                    {a.subject_name} · due {when(a.due_at)}
                  </Text>
                  <WorkPill status={a.work.status} late={a.work.is_late} overdue={a.overdue} />
                  {a.work.marks !== null ? (
                    <Text variant="label">
                      {num(a.work.marks)} out of {num(a.max_marks)}
                    </Text>
                  ) : null}
                  {a.work.feedback ? <Text>{a.work.feedback}</Text> : null}
                  {open ? (
                    <Button
                      label={a.work.can_edit ? "Open and work on it" : "Open"}
                      accessibilityLabel={`Open ${a.title}`}
                      variant="secondary"
                      onPress={() => router.push(`/app/assignments/${a.id}` as Href)}
                    />
                  ) : a.instructions ? (
                    <Text variant="caption" muted>
                      {a.instructions}
                    </Text>
                  ) : null}
                </Card>
              ))}
            </>
          );
        }}
      </AsyncView>
    </>
  );
}

// ---- teachers --------------------------------------------------------------------------------------

const STATUS: readonly (readonly [AssignmentStatus, string])[] = [
  ["published", "Open"],
  ["draft", "Drafts"],
  ["closed", "Closed"],
];

function Given({ manage }: { manage: boolean }) {
  const router = useRouter();
  const [status, setStatus] = useState<AssignmentStatus>("published");
  const [q, setQ] = useState("");
  const [search, setSearch] = useState("");
  const [page, setPage] = useState(1);
  const state = useAsync(() => api.homework.list({ status, q: search || undefined, page, page_size: 20 }), [status, search, page]);
  return (
    <>
      {manage ? <Button label="New assignment" onPress={() => router.push("/app/assignments/new" as Href)} /> : null}
      <Choice
        label="Status"
        value={status}
        options={STATUS}
        onChange={(s) => {
          setStatus(s);
          setPage(1);
        }}
      />
      <TextField
        label="Search titles"
        value={q}
        onChangeText={setQ}
        returnKeyType="search"
        onSubmitEditing={() => {
          setSearch(q.trim());
          setPage(1);
        }}
      />
      <AsyncView state={state}>
        {(list) => (
          <>
            {list.items.length === 0 ? <Notice>Nothing here yet.</Notice> : null}
            {list.items.map((a) => (
              <Card key={a.id}>
                <Text variant="heading">{a.title}</Text>
                <Text muted>
                  {a.section_label} · {a.subject_name} · due {when(a.due_at)}
                </Text>
                {a.status === "draft" ? (
                  <Pill label="Students can't see this yet" tone="warning" />
                ) : (
                  <View style={styles.row}>
                    <Text>
                      {a.stats.submitted}/{a.stats.students} handed in
                    </Text>
                    {a.stats.to_review ? <Pill label={`${a.stats.to_review} to review`} tone="warning" /> : null}
                  </View>
                )}
                <Button
                  label="Open"
                  accessibilityLabel={`Open ${a.title}`}
                  variant="secondary"
                  onPress={() => router.push(`/app/assignments/${a.id}` as Href)}
                />
              </Card>
            ))}
            {list.total > list.page_size ? (
              <View style={styles.row}>
                <Button label="Previous" variant="ghost" disabled={page === 1} onPress={() => setPage(page - 1)} />
                <Text muted>Page {page}</Text>
                <Button label="Next" variant="ghost" disabled={page * list.page_size >= list.total} onPress={() => setPage(page + 1)} />
              </View>
            ) : null}
          </>
        )}
      </AsyncView>
    </>
  );
}

const styles = StyleSheet.create({
  row: { flexDirection: "row", alignItems: "center", justifyContent: "space-between", gap: space[3] },
});
