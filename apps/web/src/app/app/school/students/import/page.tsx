"use client";

import { errorMessage } from "@schoolos/api-client";
import type { ImportPreview } from "@schoolos/types";
import { Badge, Button, Callout, Card, CardContent, CardHeader, CardTitle } from "@schoolos/ui";
import { ArrowLeft, Download, FileUp } from "lucide-react";
import Link from "next/link";
import { useRef, useState } from "react";
import { ConfirmAction } from "@/components/ops/common";
import { PageHeader } from "@/components/workspace/page-header";
import { RequirePermission } from "@/components/workspace/states";
import { api } from "@/lib/api";

const MAX_BYTES = 1024 * 1024;

/**
 * Import is two steps: upload → preview (nothing is saved, every row is validated and
 * duplicates are flagged) → commit (one transaction: all valid rows are added, or none).
 */
export default function ImportStudentsPage() {
  const input = useRef<HTMLInputElement>(null);
  const [preview, setPreview] = useState<ImportPreview | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [filter, setFilter] = useState<"all" | "error" | "warning">("all");

  const done = preview?.status === "committed";
  const rows = preview?.rows.filter((r) => filter === "all" || r.status === filter) ?? [];
  const issuesByRow = new Map<number, ImportPreview["issues"]>();
  for (const i of preview?.issues ?? []) issuesByRow.set(i.row, [...(issuesByRow.get(i.row) ?? []), i]);
  const fileIssues = preview?.issues.filter((i) => i.row === 0) ?? [];

  return (
    <RequirePermission permission="school.students.manage">
      <Button asChild variant="link" className="mb-2">
        <Link href="/app/school/students">
          <ArrowLeft aria-hidden /> All students
        </Link>
      </Button>
      <PageHeader
        title="Import students"
        description="Bring your existing register in from a spreadsheet. Nothing is saved until you review the preview and confirm."
        actions={
          <Button variant="secondary" asChild>
            <a href={api.students.importTemplateUrl()} download>
              <Download aria-hidden /> Download template
            </a>
          </Button>
        }
      />
      {!preview ? (
        <Card>
          <CardContent className="grid gap-4 pt-6">
            <ol className="ml-5 list-decimal space-y-1 text-sm text-muted-foreground">
              <li>Download the template and fill one student per row (save as CSV, UTF-8).</li>
              <li>
                Required: <strong>full_name</strong>. Optional: admission_number (blank = next automatic number), date_of_birth (YYYY-MM-DD
                or DD/MM/YYYY), gender, class + section (must already exist in the active year), roll_number, admission_date, blood_group,
                address, previous_school.
              </li>
              <li>Up to 2,000 rows per file. You&apos;ll see every problem before anything is saved.</li>
            </ol>
            <input
              ref={input}
              type="file"
              accept=".csv,text/csv"
              className="sr-only"
              aria-label="Choose a CSV file"
              onChange={(e) => {
                const file = e.target.files?.[0];
                e.target.value = "";
                if (!file) return;
                if (file.size > MAX_BYTES) return setError("That file is larger than 1 MB. Split it into smaller files.");
                setBusy(true);
                setError(null);
                file
                  .text()
                  .then((text) => api.students.importPreview(text, file.name))
                  .then(setPreview)
                  .catch((err: unknown) => setError(errorMessage(err)))
                  .finally(() => setBusy(false));
              }}
            />
            <Button className="justify-self-start" loading={busy} onClick={() => input.current?.click()}>
              <FileUp aria-hidden /> Choose CSV file
            </Button>
            {error ? <Callout tone="danger">{error}</Callout> : null}
          </CardContent>
        </Card>
      ) : (
        <div className="grid gap-6">
          {done ? (
            <Callout tone="success" title="Import complete">
              {String(preview.summary.created ?? 0)} students added, {String(preview.summary.enrolled ?? 0)} placed in sections
              {preview.summary.skipped ? `, ${String(preview.summary.skipped)} rows skipped` : ""}.{" "}
              <Link className="font-semibold underline" href="/app/school/students">
                View students
              </Link>
            </Callout>
          ) : preview.status === "discarded" ? (
            <Callout tone="info" title="Import discarded">
              Nothing was saved.
            </Callout>
          ) : (
            <Card>
              <CardHeader>
                <CardTitle>{preview.file_name ?? "Preview"}</CardTitle>
              </CardHeader>
              <CardContent className="grid gap-4">
                <div className="flex flex-wrap gap-2 text-sm">
                  <Badge tone="neutral">{preview.total_rows} rows</Badge>
                  <Badge tone="success">{preview.valid_rows} ready</Badge>
                  {preview.warning_rows ? <Badge tone="warning">{preview.warning_rows} with warnings (will be imported)</Badge> : null}
                  {preview.error_rows ? <Badge tone="danger">{preview.error_rows} with errors (will be skipped)</Badge> : null}
                </div>
                {fileIssues.map((i, n) => (
                  <Callout key={n} tone={i.severity === "error" ? "danger" : "warning"}>
                    {i.message}
                  </Callout>
                ))}
                {error ? <Callout tone="danger">{error}</Callout> : null}
                <div className="flex flex-wrap gap-2">
                  <ConfirmAction
                    label={`Import ${preview.valid_rows} students`}
                    variant="primary"
                    size="md"
                    disabled={preview.valid_rows === 0}
                    title="Import these students?"
                    description={`${preview.valid_rows} students will be added in one step${preview.error_rows ? `; ${preview.error_rows} rows with errors are skipped` : ""}. Rows are checked again before saving.`}
                    confirmLabel="Import"
                    onConfirm={() => api.students.importCommit(preview.id).then(setPreview)}
                  />
                  <Button
                    variant="ghost"
                    onClick={() => {
                      setError(null);
                      api.students
                        .importDiscard(preview.id)
                        .then(() => setPreview(null))
                        .catch((err: unknown) => setError(errorMessage(err)));
                    }}
                  >
                    Discard and choose another file
                  </Button>
                </div>
              </CardContent>
            </Card>
          )}
          {!done && preview.rows.length ? (
            <section aria-label="Rows">
              <div className="mb-3 flex gap-2" role="group" aria-label="Show rows">
                {(["all", "error", "warning"] as const).map((f) => (
                  <Button key={f} size="sm" variant={filter === f ? "soft" : "ghost"} onClick={() => setFilter(f)}>
                    {f === "all" ? "All rows" : f === "error" ? "Errors" : "Warnings"}
                  </Button>
                ))}
              </div>
              <div className="overflow-x-auto rounded-lg border border-border">
                <table className="w-full min-w-[640px] text-sm">
                  <thead className="bg-surface-sunken text-left text-muted-foreground">
                    <tr>
                      <th className="px-3 py-2 font-medium">Row</th>
                      <th className="px-3 py-2 font-medium">Name</th>
                      <th className="px-3 py-2 font-medium">Admission no.</th>
                      <th className="px-3 py-2 font-medium">Class</th>
                      <th className="px-3 py-2 font-medium">Result</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-border">
                    {rows.map((r) => (
                      <tr key={r.row} className="align-top">
                        <td className="px-3 py-2 tabular-nums text-muted-foreground">{r.row}</td>
                        <td className="px-3 py-2">{r.full_name ?? "—"}</td>
                        <td className="px-3 py-2 font-mono">{r.admission_number ?? "auto"}</td>
                        <td className="px-3 py-2">{r.class_section ?? "—"}</td>
                        <td className="px-3 py-2">
                          {r.status === "ok" ? <Badge tone="success">Ready</Badge> : null}
                          <ul className="grid gap-0.5">
                            {(issuesByRow.get(r.row) ?? []).map((i, n) => (
                              <li key={n} className={i.severity === "error" ? "text-danger" : "text-warning"}>
                                {i.field ? <span className="font-mono">{i.field}: </span> : null}
                                {i.message}
                              </li>
                            ))}
                          </ul>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </section>
          ) : null}
        </div>
      )}
    </RequirePermission>
  );
}
