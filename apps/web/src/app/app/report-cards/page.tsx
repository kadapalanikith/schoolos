"use client";

import { errorMessage } from "@schoolos/api-client";
import { Button, Callout, Card, CardContent, CardHeader, CardTitle, EmptyState, Field, Input } from "@schoolos/ui";
import { GraduationCap, Plus } from "lucide-react";
import Link from "next/link";
import { useState } from "react";
import { Cell, Row, RunBadge, Table } from "@/components/academics/common";
import { Select, useSchoolContext } from "@/components/ops/common";
import { PageHeader } from "@/components/workspace/page-header";
import { LoadError, LoadingRows, RequirePermission } from "@/components/workspace/states";
import { api } from "@/lib/api";
import { useSession } from "@/lib/session";
import { useAsync } from "@/lib/use-async";

export default function ReportCardsPage() {
  const { can } = useSession();
  const manage = can("exams.manage");
  const [creating, setCreating] = useState(false);
  const { data, error, loading, reload } = useAsync(() => api.reportCards.runs(), []);
  return (
    <RequirePermission permission={["exams.manage", "marks.enter"]}>
      <PageHeader
        title="Report cards"
        description={
          manage
            ? "Generate a class's cards from published results, let the class teacher add remarks, then review and publish."
            : "Cards for the class you are class teacher of. Add remarks, then send them for review."
        }
        actions={
          manage && !creating ? (
            <Button onClick={() => setCreating(true)}>
              <Plus aria-hidden /> Generate report cards
            </Button>
          ) : null
        }
      />
      {creating ? (
        <Generate
          onDone={() => {
            setCreating(false);
            reload();
          }}
        />
      ) : null}
      {error ? <LoadError error={error} onRetry={reload} /> : null}
      {loading && !data ? <LoadingRows /> : null}
      {data?.length === 0 ? (
        <EmptyState
          icon={<GraduationCap />}
          title="No report cards yet"
          description={
            manage
              ? "Publish a class's exam results first, then generate its cards here."
              : "When the office generates cards for your class, they appear here for your remarks."
          }
        />
      ) : null}
      {data?.length ? (
        <Table caption="Report cards" head={["Title", "Class", "Based on", "Students", "Remarks", "Status"]}>
          {data.map((r) => (
            <Row key={r.id}>
              <Cell>
                <Link className="font-medium text-primary hover:underline" href={`/app/report-cards/runs/${r.id}`}>
                  {r.title}
                </Link>
                {r.version > 1 ? <span className="ml-1 text-xs text-muted-foreground">version {r.version}</span> : null}
              </Cell>
              <Cell className="whitespace-nowrap">{r.section_label}</Cell>
              <Cell>{r.exams.join(", ")}</Cell>
              <Cell className="tabular-nums">{r.students}</Cell>
              <Cell className="tabular-nums">
                {r.remarks_done}/{r.students}
              </Cell>
              <Cell>
                <RunBadge status={r.status} />
              </Cell>
            </Row>
          ))}
        </Table>
      ) : null}
    </RequirePermission>
  );
}

/** One set of choices for several sections: each section gets its own run, or its own error. */
function Generate({ onDone }: { onDone: () => void }) {
  const ctx = useSchoolContext();
  const exams = useAsync(() => api.exams.list(), []);
  const sections = useAsync(() => api.academics.sections(), []);
  const years = useAsync(() => api.config.years(), []);
  const [title, setTitle] = useState("");
  const [term, setTerm] = useState("");
  const [weights, setWeights] = useState<Record<string, string>>({});
  const [chosen, setChosen] = useState<string[]>([]);
  const [from, setFrom] = useState("");
  const [to, setTo] = useState("");
  const [busy, setBusy] = useState(false);
  const [outcome, setOutcome] = useState<{ id: string; label: string; error: string | null }[]>([]);
  const year = years.data?.find((y) => y.status === "active");
  if (exams.error) return <LoadError error={exams.error} onRetry={exams.reload} />;
  if (!exams.data || !sections.data) return <LoadingRows rows={3} />;
  const usable = exams.data.filter((e) => e.published_sections > 0);
  const picked = Object.keys(weights);
  const active = sections.data.filter((s) => s.status === "active");
  const failed = outcome.filter((o) => o.error);

  const go = async () => {
    setBusy(true);
    const results: typeof outcome = [];
    for (const id of chosen) {
      const label = active.find((s) => s.id === id)?.label ?? "";
      try {
        await api.reportCards.createRun({
          section_id: id,
          title: title.trim(),
          term_id: term || null,
          exams: picked.map((exam_id) => ({ exam_id, weight: Number(weights[exam_id]) || 1 })),
          attendance_from: from && to ? from : null,
          attendance_to: from && to ? to : null,
        });
        results.push({ id, label, error: null });
      } catch (e) {
        results.push({ id, label, error: errorMessage(e) });
      }
      setOutcome([...results]);
    }
    setBusy(false);
    if (results.every((r) => !r.error)) onDone();
    else setChosen(results.filter((r) => r.error).map((r) => r.id));
  };

  return (
    <Card className="mb-6">
      <CardHeader>
        <CardTitle>Generate report cards</CardTitle>
      </CardHeader>
      <CardContent>
        {usable.length === 0 ? (
          <Callout tone="info" title="No published results yet">
            Report cards are calculated from published results only. Publish results from the exam&apos;s page first.
          </Callout>
        ) : (
          <form
            className="grid gap-4"
            onSubmit={(e) => {
              e.preventDefault();
              void go();
            }}
          >
            <div className="grid gap-3 sm:grid-cols-2">
              <Field label="Title on the card" required hint="For example: Term 1 report card">
                <Input value={title} maxLength={120} onChange={(e) => setTitle(e.target.value)} />
              </Field>
              <Field label="Term">
                <Select value={term} onChange={setTerm}>
                  <option value="">Whole year</option>
                  {year?.terms.map((t) => (
                    <option key={t.id} value={t.id}>
                      {t.name}
                    </option>
                  ))}
                </Select>
              </Field>
            </div>
            <fieldset>
              <legend className="mb-1 text-sm font-semibold">Exams</legend>
              <p className="mb-2 text-sm text-muted-foreground">
                With one exam the card shows its published result. With several, percentages are averaged using the weights you give.
              </p>
              <ul className="grid gap-2">
                {usable.map((e) => (
                  <li key={e.id} className="flex flex-wrap items-center gap-3 text-sm">
                    <label className="flex min-h-11 items-center gap-2">
                      <input
                        type="checkbox"
                        className="size-4"
                        checked={e.id in weights}
                        disabled={!(e.id in weights) && picked.length >= 6}
                        onChange={(x) => {
                          const next = { ...weights };
                          if (x.target.checked) next[e.id] = "100";
                          else delete next[e.id];
                          setWeights(next);
                        }}
                      />
                      {e.name} <span className="text-muted-foreground">({e.exam_type_name})</span>
                    </label>
                    {e.id in weights && picked.length > 1 ? (
                      <Input
                        type="number"
                        min={0.01}
                        step="any"
                        className="w-24"
                        aria-label={`Weight of ${e.name}`}
                        value={weights[e.id]}
                        onChange={(x) => setWeights({ ...weights, [e.id]: x.target.value })}
                      />
                    ) : null}
                  </li>
                ))}
              </ul>
            </fieldset>
            <fieldset>
              <legend className="mb-1 text-sm font-semibold">Classes</legend>
              <div className="flex flex-wrap gap-x-5">
                {active.map((s) => (
                  <label key={s.id} className="flex min-h-11 items-center gap-2 text-sm">
                    <input
                      type="checkbox"
                      className="size-4"
                      checked={chosen.includes(s.id)}
                      onChange={() => setChosen(chosen.includes(s.id) ? chosen.filter((x) => x !== s.id) : [...chosen, s.id])}
                    />
                    {s.label}
                  </label>
                ))}
              </div>
            </fieldset>
            <fieldset className="grid gap-3 sm:grid-cols-2">
              <legend className="mb-1 text-sm font-semibold">Attendance on the card (optional)</legend>
              <Field label="From">
                <Input
                  type="date"
                  min={ctx.data?.active_year?.starts_on}
                  max={ctx.data?.active_year?.ends_on}
                  value={from}
                  onChange={(e) => setFrom(e.target.value)}
                />
              </Field>
              <Field label="To">
                <Input type="date" min={from} max={ctx.data?.active_year?.ends_on} value={to} onChange={(e) => setTo(e.target.value)} />
              </Field>
            </fieldset>
            {outcome.length ? (
              <Callout
                tone={failed.length ? "warning" : "success"}
                title={`${outcome.length - failed.length} generated, ${failed.length} not`}
              >
                <ul>
                  {failed.map((o) => (
                    <li key={o.id}>
                      {o.label}: {o.error}
                    </li>
                  ))}
                </ul>
              </Callout>
            ) : null}
            <div className="flex gap-2">
              <Button type="submit" loading={busy} disabled={title.trim().length < 2 || !picked.length || !chosen.length || !from !== !to}>
                Generate for {chosen.length} {chosen.length === 1 ? "class" : "classes"}
              </Button>
              <Button type="button" variant="ghost" onClick={onDone}>
                Close
              </Button>
            </div>
          </form>
        )}
      </CardContent>
    </Card>
  );
}
