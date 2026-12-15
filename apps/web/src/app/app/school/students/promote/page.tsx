"use client";

import type { PromoteResult } from "@schoolos/types";
import { Button, Callout, Card, CardContent, CardHeader, CardTitle, Field } from "@schoolos/ui";
import { ArrowLeft } from "lucide-react";
import Link from "next/link";
import { useEffect, useState } from "react";
import { ConfirmAction, Select } from "@/components/ops/common";
import { PageHeader } from "@/components/workspace/page-header";
import { LoadError, LoadingRows, RequirePermission } from "@/components/workspace/states";
import { api } from "@/lib/api";
import { useAsync } from "@/lib/use-async";

/**
 * Year-end promotion: move selected students from a section to a section of a later year
 * (promoted), or into the same class next year (detained). Their old placement ends with that
 * outcome and stays in their history.
 */
export default function PromotePage() {
  const years = useAsync(() => api.config.years(), []);
  const active = years.data?.find((y) => y.status === "active");
  const [fromYear, setFromYear] = useState("");
  const [toYear, setToYear] = useState("");
  useEffect(() => {
    if (active && !fromYear) setFromYear(active.id);
  }, [active, fromYear]);
  const fromSections = useAsync(() => (fromYear ? api.academics.sections(fromYear) : Promise.resolve([])), [fromYear]);
  const toSections = useAsync(() => (toYear ? api.academics.sections(toYear) : Promise.resolve([])), [toYear]);
  const [from, setFrom] = useState("");
  const [to, setTo] = useState("");
  const [outcome, setOutcome] = useState<"promoted" | "detained">("promoted");
  const students = useAsync(() => (from ? api.students.ofSection(from) : Promise.resolve([])), [from]);
  const [selected, setSelected] = useState<Set<string>>(new Set());
  const [result, setResult] = useState<PromoteResult | null>(null);
  useEffect(() => setSelected(new Set((students.data ?? []).map((s) => s.id))), [students.data]);
  const source = years.data?.find((y) => y.id === fromYear);
  // The server only moves students forward, so offer only years that start later.
  const later = years.data?.filter((y) => source && y.starts_on > source.starts_on && y.status !== "closed") ?? [];
  const target = toSections.data?.find((s) => s.id === to);
  const toLabel = target?.label;
  const free = target?.capacity ? Math.max(0, target.capacity - target.student_count) : null;
  const tooMany = free !== null && selected.size > free;
  const [names, setNames] = useState<Record<string, string>>({});

  return (
    <RequirePermission permission="school.students.manage">
      <Button asChild variant="link" className="mb-2">
        <Link href="/app/school/students">
          <ArrowLeft aria-hidden /> All students
        </Link>
      </Button>
      <PageHeader
        title="Promote students"
        description="Move a section's students into next year's sections. Create next year and its sections first in Year & settings and Classes."
      />
      {years.error ? <LoadError error={years.error} onRetry={years.reload} /> : null}
      {years.loading && !years.data ? <LoadingRows /> : null}
      {result ? (
        <div role="status">
          <Callout
            tone={result.skipped.length ? "warning" : "success"}
            title={`${result.moved} ${result.moved === 1 ? "student" : "students"} moved`}
            className="mb-6"
          >
            {result.skipped.length ? (
              <>
                <p>{result.skipped.length} not moved:</p>
                <ul className="mt-1 list-disc pl-5">
                  {result.skipped.map((s) => (
                    <li key={s.student_id}>
                      {(s.student_id && names[s.student_id]) || "Unknown student"}: {s.reason}
                    </li>
                  ))}
                </ul>
              </>
            ) : (
              "Every selected student was moved."
            )}
          </Callout>
        </div>
      ) : null}
      {years.data ? (
        <div className="grid gap-6 lg:grid-cols-2">
          <Card>
            <CardHeader>
              <CardTitle>From</CardTitle>
            </CardHeader>
            <CardContent className="grid gap-3">
              <Field label="Academic year">
                <Select value={fromYear} onChange={(v) => (setFromYear(v), setFrom(""))}>
                  {years.data.map((y) => (
                    <option key={y.id} value={y.id}>
                      {y.name} ({y.status})
                    </option>
                  ))}
                </Select>
              </Field>
              <Field label="Section">
                <Select value={from} onChange={setFrom}>
                  <option value="">Choose…</option>
                  {fromSections.data?.map((s) => (
                    <option key={s.id} value={s.id}>
                      {s.label} ({s.student_count})
                    </option>
                  ))}
                </Select>
              </Field>
              {students.error ? <LoadError error={students.error} onRetry={students.reload} /> : null}
              {students.data && students.data.length ? (
                <div className="flex gap-2">
                  <Button size="sm" variant="secondary" onClick={() => setSelected(new Set(students.data?.map((s) => s.id)))}>
                    Select all
                  </Button>
                  <Button size="sm" variant="ghost" onClick={() => setSelected(new Set())}>
                    Clear
                  </Button>
                </div>
              ) : null}
              {students.data && students.data.length ? (
                <fieldset className="grid max-h-80 gap-1 overflow-y-auto rounded-lg border border-border p-3 text-sm">
                  <legend className="px-1 text-xs text-muted-foreground">
                    {selected.size} of {students.data.length} selected
                  </legend>
                  {students.data.map((s) => (
                    <label key={s.id} className="flex min-h-8 items-center gap-2">
                      <input
                        type="checkbox"
                        className="size-4"
                        checked={selected.has(s.id)}
                        onChange={(e) => {
                          const next = new Set(selected);
                          if (e.target.checked) next.add(s.id);
                          else next.delete(s.id);
                          setSelected(next);
                        }}
                      />
                      {s.roll_number ? <span className="tabular-nums text-muted-foreground">{s.roll_number}.</span> : null} {s.full_name}
                    </label>
                  ))}
                </fieldset>
              ) : from && students.data ? (
                <p className="text-sm text-muted-foreground">No active students in this section.</p>
              ) : null}
            </CardContent>
          </Card>
          <Card>
            <CardHeader>
              <CardTitle>To</CardTitle>
            </CardHeader>
            <CardContent className="grid gap-3">
              {later.length === 0 ? (
                <Callout tone="warning">
                  Create next academic year first in{" "}
                  <Link className="font-semibold underline" href="/app/school/settings">
                    Year &amp; settings
                  </Link>
                  .
                </Callout>
              ) : null}
              <Field label="Academic year">
                <Select value={toYear} onChange={(v) => (setToYear(v), setTo(""))}>
                  <option value="">Choose…</option>
                  {later.map((y) => (
                    <option key={y.id} value={y.id}>
                      {y.name} ({y.status})
                    </option>
                  ))}
                </Select>
              </Field>
              <Field label="Section">
                <Select value={to} onChange={setTo}>
                  <option value="">Choose…</option>
                  {toSections.data?.map((s) => (
                    <option key={s.id} value={s.id}>
                      {s.label}
                    </option>
                  ))}
                </Select>
              </Field>
              {tooMany ? (
                <Callout tone="warning">
                  {toLabel} has {free} free {free === 1 ? "place" : "places"}. Select fewer students, or raise the section&apos;s capacity.
                </Callout>
              ) : null}
              <Field label="Outcome">
                <Select value={outcome} onChange={(v) => setOutcome(v as "promoted" | "detained")}>
                  <option value="promoted">Promoted to the next class</option>
                  <option value="detained">Kept in the same class</option>
                </Select>
              </Field>
              <ConfirmAction
                label={`Move ${selected.size} ${selected.size === 1 ? "student" : "students"}`}
                variant="primary"
                size="md"
                disabled={!from || !to || selected.size === 0 || tooMany}
                title="Move these students?"
                description={`${selected.size} students move to ${toLabel ?? "the chosen section"}. Their current placement ends as “${outcome}”.`}
                confirmLabel="Move students"
                onConfirm={() => {
                  setNames(Object.fromEntries((students.data ?? []).map((s) => [s.id, s.full_name])));
                  return api.students
                    .promote({ from_section_id: from, to_section_id: to, student_ids: [...selected], outcome })
                    .then((r) => {
                      setResult(r);
                      students.reload();
                      toSections.reload();
                    });
                }}
              />
            </CardContent>
          </Card>
        </div>
      ) : null}
    </RequirePermission>
  );
}
