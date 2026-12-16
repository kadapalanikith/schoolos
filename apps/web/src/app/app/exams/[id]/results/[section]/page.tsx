"use client";

import { Button, Callout, Field } from "@schoolos/ui";
import { Printer } from "lucide-react";
import { useParams } from "next/navigation";
import { useState } from "react";
import { Cell, ResultBadge, Row, Table, num, pct } from "@/components/academics/common";
import { Select } from "@/components/ops/common";
import { PageHeader } from "@/components/workspace/page-header";
import { LoadError, LoadingRows, RequirePermission } from "@/components/workspace/states";
import { api } from "@/lib/api";
import { formatDateTime } from "@/lib/format";
import { useAsync } from "@/lib/use-async";

/** A class's published results, with every earlier version. For administrators and the class teacher. */
export default function SectionResultsPage() {
  const { id, section } = useParams<{ id: string; section: string }>();
  const [version, setVersion] = useState<number | undefined>();
  const { data, error, reload } = useAsync(() => api.marks.results(id, section, version), [id, section, version]);
  const first = data?.results[0];
  const shown = first?.version;
  const pub = data?.publications.find((p) => p.version === shown);
  return (
    <RequirePermission permission={["exams.manage", "marks.enter"]}>
      {error ? (
        <LoadError error={error} onRetry={reload} />
      ) : !data ? (
        <LoadingRows />
      ) : (
        <>
          <PageHeader
            title={`${data.exam_name}: ${data.section_label}`}
            description={
              pub
                ? `Version ${pub.version}, published ${formatDateTime(pub.published_at)}${pub.published_by_name ? ` by ${pub.published_by_name}` : ""}`
                : undefined
            }
            actions={
              <span className="flex items-end gap-2 print:hidden">
                {data.publications.length > 1 ? (
                  <Field label="Version">
                    <Select value={String(shown ?? "")} onChange={(v) => setVersion(Number(v))}>
                      {data.publications.map((p) => (
                        <option key={p.id} value={p.version}>
                          {p.version}
                          {p.superseded_at ? " (replaced)" : " (current)"}
                        </option>
                      ))}
                    </Select>
                  </Field>
                ) : null}
                <Button variant="secondary" onClick={() => window.print()}>
                  <Printer aria-hidden /> Print
                </Button>
              </span>
            }
          />
          {first?.superseded ? (
            <Callout tone="warning" className="mb-4" title="This version was replaced or withdrawn">
              Students and parents don&apos;t see it.
            </Callout>
          ) : null}
          {pub?.reason ? <p className="mb-4 text-sm text-muted-foreground">Reason for this version: {pub.reason}</p> : null}
          {!first ? (
            <Callout tone="info">No results are published for this class at the moment.</Callout>
          ) : (
            <Table
              caption="Results"
              head={[
                "Student",
                ...first.subjects.map((s) => `${s.subject_name} (${num(s.max_marks)})`),
                "Total",
                "%",
                "Grade",
                "Result",
                ...(data.results.some((r) => r.rank) ? ["Rank"] : []),
              ]}
            >
              {data.results.map((r) => (
                <Row key={r.id}>
                  <Cell className="whitespace-nowrap font-medium">{r.student_name}</Cell>
                  {first.subjects.map((head) => {
                    const s = r.subjects.find((x) => x.subject_id === head.subject_id);
                    return (
                      <Cell key={head.subject_id} className="whitespace-nowrap tabular-nums">
                        {!s || s.status === "missing"
                          ? "—"
                          : s.status === "scored"
                            ? num(s.marks)
                            : s.status === "absent"
                              ? "Absent"
                              : "Exempt"}
                        {s?.grade ? <span className="ml-1 text-muted-foreground">{s.grade}</span> : null}
                      </Cell>
                    );
                  })}
                  <Cell className="whitespace-nowrap tabular-nums">
                    {num(r.obtained)}/{num(r.maximum)}
                  </Cell>
                  <Cell className="tabular-nums">{pct(r.percent)}</Cell>
                  <Cell>{r.grade ?? "—"}</Cell>
                  <Cell>
                    <ResultBadge result={r.result} />
                  </Cell>
                  {data.results.some((x) => x.rank) ? <Cell className="tabular-nums">{r.rank ?? "—"}</Cell> : null}
                </Row>
              ))}
            </Table>
          )}
        </>
      )}
    </RequirePermission>
  );
}
