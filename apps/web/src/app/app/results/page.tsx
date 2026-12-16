"use client";

import type { ReportCardListItem, ResultOut, StudentProgress, SubjectResult } from "@schoolos/types";
import { Button, Card, CardContent, CardHeader, CardTitle, EmptyState, Segmented } from "@schoolos/ui";
import { Award, Download } from "lucide-react";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { Suspense } from "react";
import { Cell, ForChild, ResultBadge, Row, Table, num, pct } from "@/components/academics/common";
import { ProgressView } from "@/components/academics/progress";
import { PageHeader } from "@/components/workspace/page-header";
import { LoadError, LoadingRows, RequirePermission } from "@/components/workspace/states";
import { api } from "@/lib/api";
import { formatDate } from "@/lib/format";
import { useSession } from "@/lib/session";
import { useAsync } from "@/lib/use-async";

interface Source {
  results: () => Promise<ResultOut[]>;
  cards: () => Promise<ReportCardListItem[]>;
  progress: () => Promise<StudentProgress>;
}

export default function ResultsPage() {
  const { can } = useSession();
  const own = can("marks.read.self");
  return (
    <RequirePermission permission={["marks.read.self", "marks.read.linked_children"]}>
      <Suspense fallback={<LoadingRows />}>
        <PageHeader title="Results" description={`${own ? "Your" : "Your child's"} published exam results, report cards and progress.`} />
        {own ? (
          <Tabs source={{ results: api.marks.mine, cards: api.reportCards.mine, progress: api.analytics.mine }} />
        ) : (
          <ForChild>
            {({ student_id: id }) => (
              <Tabs
                source={{
                  results: () => api.marks.child(id),
                  cards: () => api.reportCards.child(id),
                  progress: () => api.analytics.child(id),
                }}
              />
            )}
          </ForChild>
        )}
      </Suspense>
    </RequirePermission>
  );
}

type Tab = "results" | "cards" | "progress";

function Tabs({ source }: { source: Source }) {
  const params = useSearchParams();
  const router = useRouter();
  const asked = params.get("tab");
  const tab: Tab = asked === "cards" || asked === "progress" ? asked : "results";
  return (
    <>
      <Segmented
        aria-label="View"
        className="mb-6"
        value={tab}
        onValueChange={(v) => {
          const q = new URLSearchParams(params.toString());
          q.set("tab", v);
          router.replace(`?${q.toString()}`);
        }}
        options={[
          { value: "results", label: "Exam results" },
          { value: "cards", label: "Report cards" },
          { value: "progress", label: "Progress" },
        ]}
      />
      {tab === "results" ? (
        <Results load={source.results} />
      ) : tab === "cards" ? (
        <Cards load={source.cards} />
      ) : (
        <Progress load={source.progress} />
      )}
    </>
  );
}

function marksText(s: SubjectResult): string {
  if (s.status === "scored") return `${num(s.marks)}/${num(s.max_marks)}`;
  return s.status === "absent" ? "Absent" : s.status === "exempt" ? "Exempt" : "Not recorded";
}

function Results({ load }: { load: Source["results"] }) {
  const { data, error, reload } = useAsync(load, []);
  if (error) return <LoadError error={error} onRetry={reload} />;
  if (!data) return <LoadingRows />;
  if (!data.length) {
    return (
      <EmptyState icon={<Award />} title="No results published yet" description="Results appear here when the school publishes them." />
    );
  }
  return (
    <div className="grid gap-6">
      {data.map((r) => (
        <Card key={r.id}>
          <CardHeader className="flex-row flex-wrap items-start justify-between gap-3">
            <div>
              <CardTitle>{r.exam_name}</CardTitle>
              <p className="text-sm text-muted-foreground">
                {r.exam_type_name}
                {r.term_name ? ` · ${r.term_name}` : ""} · {r.academic_year_name} · published {formatDate(r.published_at)}
                {r.version > 1 ? " · corrected" : ""}
              </p>
            </div>
            <div className="flex items-center gap-3 text-lg font-semibold tabular-nums">
              {pct(r.percent)} {r.grade} <ResultBadge result={r.result} />
            </div>
          </CardHeader>
          <CardContent className="grid gap-3">
            <Table caption={`${r.exam_name} marks`} head={["Subject", "Marks", "%", "Grade", "Result", "Remark"]}>
              {r.subjects.map((s) => (
                <Row key={s.subject_id}>
                  <Cell className="font-medium">{s.subject_name}</Cell>
                  <Cell className="whitespace-nowrap tabular-nums">{marksText(s)}</Cell>
                  <Cell className="tabular-nums">{num(s.percent)}</Cell>
                  <Cell>{s.grade ? `${s.grade}${s.grade_description ? ` (${s.grade_description})` : ""}` : "—"}</Cell>
                  <Cell>
                    <ResultBadge result={s.passed === null ? null : s.passed ? "pass" : "fail"} />
                  </Cell>
                  <Cell>{s.remark}</Cell>
                </Row>
              ))}
            </Table>
            <p className="text-sm text-muted-foreground">
              Total {num(r.obtained)} of {num(r.maximum)}
              {r.rank ? ` · rank ${r.rank} in class` : ""}
            </p>
          </CardContent>
        </Card>
      ))}
    </div>
  );
}

function Cards({ load }: { load: Source["cards"] }) {
  const { data, error, reload } = useAsync(load, []);
  if (error) return <LoadError error={error} onRetry={reload} />;
  if (!data) return <LoadingRows />;
  if (!data.length) {
    return (
      <EmptyState icon={<Award />} title="No report cards yet" description="Report cards appear here when the school publishes them." />
    );
  }
  return (
    <ul className="grid gap-3">
      {data.map((c) => (
        <li key={c.id} className="flex flex-wrap items-center justify-between gap-3 rounded-lg border border-border bg-surface p-4">
          <div>
            <p className="font-semibold">{c.title}</p>
            <p className="text-sm text-muted-foreground">
              {c.section_label} · {c.academic_year}
              {c.term ? ` · ${c.term}` : ""} · published {formatDate(c.published_at)}
            </p>
          </div>
          <div className="flex flex-wrap items-center gap-3">
            <span className="font-semibold tabular-nums">
              {pct(c.percent)} {c.grade}
            </span>
            <Button asChild size="sm" variant="secondary">
              <Link href={`/app/report-cards/${c.id}`} aria-label={`View ${c.title}`}>
                View
              </Link>
            </Button>
            <Button asChild size="sm">
              <a href={api.reportCards.pdfUrl(c.id)} download aria-label={`Download ${c.title} as PDF`}>
                <Download aria-hidden /> PDF
              </a>
            </Button>
          </div>
        </li>
      ))}
    </ul>
  );
}

function Progress({ load }: { load: Source["progress"] }) {
  const { data, error, reload } = useAsync(load, []);
  if (error) return <LoadError error={error} onRetry={reload} />;
  return data ? <ProgressView p={data} /> : <LoadingRows />;
}
