"use client";

import { errorMessage, fieldErrors } from "@schoolos/api-client";
import type { Gender, StudentCreateFull, StudentStatus } from "@schoolos/types";
import { Badge, Button, Callout, Dialog, DialogContent, EmptyState, Field, Input } from "@schoolos/ui";
import { ArrowDownUp, FileUp, GraduationCap, Plus, Users } from "lucide-react";
import Link from "next/link";
import { useEffect, useState } from "react";
import { Select } from "@/components/ops/common";
import { Pager } from "@/components/workspace/audit-table";
import { PageHeader } from "@/components/workspace/page-header";
import { LoadError, LoadingRows, RequirePermission } from "@/components/workspace/states";
import { api } from "@/lib/api";
import { useAsync } from "@/lib/use-async";

const STATUS_TONE: Record<StudentStatus, "success" | "neutral" | "warning" | "info"> = {
  active: "success",
  inactive: "neutral",
  transferred: "warning",
  withdrawn: "warning",
  graduated: "info",
};

type Sort = "name" | "admission_number" | "roll_number" | "created_at" | "class";

export default function StudentsPage() {
  const [q, setQ] = useState("");
  const [debounced, setDebounced] = useState("");
  const [status, setStatus] = useState<StudentStatus | "">("active");
  const [section, setSection] = useState("");
  const [sort, setSort] = useState<Sort>("class");
  const [order, setOrder] = useState<"asc" | "desc">("asc");
  const [page, setPage] = useState(1);
  const [adding, setAdding] = useState(false);
  useEffect(() => {
    const t = setTimeout(() => setDebounced(q.trim()), 250);
    return () => clearTimeout(t);
  }, [q]);
  useEffect(() => setPage(1), [debounced, status, section, sort, order]);

  const sections = useAsync(() => api.academics.sections(), []);
  const { data, error, loading, reload } = useAsync(
    () =>
      api.students.list({
        q: debounced || undefined,
        status: status || undefined,
        section_id: section && section !== "none" ? section : undefined,
        unenrolled: section === "none" || undefined,
        sort,
        order,
        page,
        page_size: 50,
      }),
    [debounced, status, section, sort, order, page],
  );

  return (
    <RequirePermission permission="school.students.manage">
      <PageHeader
        title="Students"
        description="Admissions, class placement, status and history."
        actions={
          <>
            <Button variant="secondary" asChild>
              <Link href="/app/school/students/import">
                <FileUp aria-hidden /> Import CSV
              </Link>
            </Button>
            <Button variant="secondary" asChild>
              <Link href="/app/school/students/promote">
                <GraduationCap aria-hidden /> Promote
              </Link>
            </Button>
            <Button onClick={() => setAdding(true)}>
              <Plus aria-hidden /> Admit student
            </Button>
          </>
        }
      />
      <div className="mb-4 grid gap-3 sm:grid-cols-2 lg:grid-cols-[1fr_180px_200px_200px]">
        <Input
          aria-label="Search students"
          placeholder="Search name or admission number"
          value={q}
          onChange={(e) => setQ(e.target.value)}
        />
        <Select aria-label="Status" value={status} onChange={(v) => setStatus(v as StudentStatus | "")}>
          <option value="">All statuses</option>
          <option value="active">Active</option>
          <option value="inactive">Inactive</option>
          <option value="transferred">Transferred</option>
          <option value="withdrawn">Withdrawn</option>
          <option value="graduated">Graduated</option>
        </Select>
        <Select aria-label="Section" value={section} onChange={setSection}>
          <option value="">All sections</option>
          <option value="none">Not in a section</option>
          {sections.data?.map((s) => (
            <option key={s.id} value={s.id}>
              {s.label}
            </option>
          ))}
        </Select>
        <div className="flex gap-2">
          <Select aria-label="Sort by" value={sort} onChange={(v) => setSort(v as Sort)}>
            <option value="class">Class & roll</option>
            <option value="name">Name</option>
            <option value="admission_number">Admission no.</option>
            <option value="created_at">Recently added</option>
          </Select>
          <Button
            variant="secondary"
            size="icon"
            aria-label={`Sort ${order === "asc" ? "descending" : "ascending"}`}
            onClick={() => setOrder(order === "asc" ? "desc" : "asc")}
          >
            <ArrowDownUp aria-hidden />
          </Button>
        </div>
      </div>
      {error ? <LoadError error={error} onRetry={reload} /> : null}
      {loading && !data ? <LoadingRows rows={8} /> : null}
      {data && data.items.length === 0 ? (
        <EmptyState
          icon={<Users />}
          title={debounced || section || status !== "active" ? "No students match" : "No students yet"}
          description={
            debounced || section
              ? "Try a different search or filter."
              : "Admit students one by one, or import your existing register from a spreadsheet."
          }
          action={
            <Button asChild size="sm">
              <Link href="/app/school/students/import">Import from CSV</Link>
            </Button>
          }
        />
      ) : null}
      {data && data.items.length ? (
        <div className="overflow-x-auto rounded-lg border border-border">
          <table className="w-full min-w-[640px] text-sm">
            <thead className="bg-surface-sunken text-left text-muted-foreground">
              <tr>
                <th className="px-3 py-2 font-medium">Name</th>
                <th className="px-3 py-2 font-medium">Admission no.</th>
                <th className="px-3 py-2 font-medium">Class</th>
                <th className="px-3 py-2 font-medium">Roll</th>
                <th className="px-3 py-2 font-medium">Status</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-border">
              {data.items.map((s) => (
                <tr key={s.id} className="hover:bg-muted/50">
                  <td className="px-3 py-2">
                    <Link className="font-medium text-foreground hover:underline" href={`/app/school/students/${s.id}`}>
                      {s.full_name}
                    </Link>
                    {s.has_login ? <span className="ml-2 text-xs text-muted-foreground">· has sign-in</span> : null}
                  </td>
                  <td className="px-3 py-2 font-mono">{s.admission_number}</td>
                  <td className="px-3 py-2">{s.section_label ?? <span className="text-warning">Not placed</span>}</td>
                  <td className="px-3 py-2 tabular-nums">{s.roll_number ?? "—"}</td>
                  <td className="px-3 py-2">
                    <Badge tone={STATUS_TONE[s.status]}>{s.status}</Badge>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : null}
      {data ? <Pager page={data.page} pageSize={data.page_size} total={data.total} onPage={setPage} /> : null}
      <AdmitDialog open={adding} onOpenChange={setAdding} onCreated={reload} />
    </RequirePermission>
  );
}

function AdmitDialog({ open, onOpenChange, onCreated }: { open: boolean; onOpenChange: (o: boolean) => void; onCreated: () => void }) {
  const settings = useAsync(() => (open ? api.config.settings() : Promise.resolve(null)), [open]);
  const sections = useAsync(() => (open ? api.academics.sections() : Promise.resolve([])), [open]);
  const empty: StudentCreateFull = { full_name: "" };
  const [form, setForm] = useState<StudentCreateFull>(empty);
  const [errors, setErrors] = useState<Record<string, string>>({});
  const [formError, setFormError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [created, setCreated] = useState<{ id: string; name: string; number: string } | null>(null);
  const set = (patch: Partial<StudentCreateFull>) => setForm({ ...form, ...patch });
  const auto = settings.data?.admission_auto;

  return (
    <Dialog
      open={open}
      onOpenChange={(o) => {
        onOpenChange(o);
        if (!o) {
          setForm(empty);
          setErrors({});
          setFormError(null);
          setCreated(null);
        }
      }}
    >
      <DialogContent
        title="Admit a student"
        description="Only the name is required. You can complete the profile later."
        className="max-w-2xl"
      >
        {created ? (
          <div className="grid gap-4">
            <Callout tone="success" title={`${created.name} admitted`}>
              Admission number <span className="font-mono font-semibold">{created.number}</span>.
            </Callout>
            <div className="flex flex-wrap justify-end gap-2">
              <Button variant="secondary" asChild>
                <Link href={`/app/school/students/${created.id}`}>Open profile</Link>
              </Button>
              <Button
                onClick={() => {
                  setCreated(null);
                  setForm({ ...empty, section_id: form.section_id });
                }}
              >
                Admit another
              </Button>
            </div>
          </div>
        ) : (
          <form
            className="grid gap-4 sm:grid-cols-2"
            noValidate
            onSubmit={(e) => {
              e.preventDefault();
              setBusy(true);
              setErrors({});
              setFormError(null);
              const body: StudentCreateFull = Object.fromEntries(
                Object.entries(form).filter(([, v]) => v !== "" && v !== undefined),
              ) as StudentCreateFull;
              api.students
                .create(body)
                .then((s) => {
                  setCreated({ id: s.id, name: s.full_name, number: s.admission_number });
                  onCreated();
                })
                .catch((err: unknown) => {
                  setErrors(fieldErrors(err));
                  setFormError(errorMessage(err));
                })
                .finally(() => setBusy(false));
            }}
          >
            <Field label="Full name" required error={errors.full_name} className="sm:col-span-2">
              <Input value={form.full_name} onChange={(e) => set({ full_name: e.target.value })} maxLength={120} autoComplete="off" />
            </Field>
            <Field
              label="Admission number"
              required={auto === false}
              error={errors.admission_number}
              hint={
                auto
                  ? `Leave blank to use the next number (${settings.data?.admission_prefix ?? ""}${String(settings.data?.admission_next_number ?? "").padStart(settings.data?.admission_padding ?? 0, "0")}).`
                  : undefined
              }
            >
              <Input
                value={form.admission_number ?? ""}
                onChange={(e) => set({ admission_number: e.target.value })}
                maxLength={40}
                autoComplete="off"
              />
            </Field>
            <Field label="Admission date" error={errors.admission_date} hint="Defaults to today.">
              <Input type="date" value={form.admission_date ?? ""} onChange={(e) => set({ admission_date: e.target.value })} />
            </Field>
            <Field label="Date of birth" error={errors.date_of_birth}>
              <Input type="date" value={form.date_of_birth ?? ""} onChange={(e) => set({ date_of_birth: e.target.value })} />
            </Field>
            <Field label="Gender" error={errors.gender}>
              <Select value={form.gender ?? ""} onChange={(v) => set({ gender: (v || null) as Gender | null })}>
                <option value="">Not recorded</option>
                <option value="female">Female</option>
                <option value="male">Male</option>
                <option value="other">Other</option>
                <option value="undisclosed">Prefer not to say</option>
              </Select>
            </Field>
            <Field
              label="Section"
              error={errors.section_id}
              hint={sections.data?.length === 0 ? "No sections in the active year yet." : undefined}
            >
              <Select value={form.section_id ?? ""} onChange={(v) => set({ section_id: v || null })}>
                <option value="">Place later</option>
                {sections.data?.map((s) => (
                  <option key={s.id} value={s.id}>
                    {s.label}
                  </option>
                ))}
              </Select>
            </Field>
            <Field label="Roll number" error={errors.roll_number}>
              <Input
                type="number"
                min={1}
                inputMode="numeric"
                disabled={!form.section_id}
                value={form.roll_number ?? ""}
                onChange={(e) => set({ roll_number: e.target.value ? Number(e.target.value) : null })}
              />
            </Field>
            {formError && Object.keys(errors).length === 0 ? (
              <Callout tone="danger" className="sm:col-span-2">
                {formError}
              </Callout>
            ) : null}
            <div className="flex justify-end gap-2 sm:col-span-2">
              <Button type="button" variant="ghost" onClick={() => onOpenChange(false)}>
                Cancel
              </Button>
              <Button type="submit" loading={busy} disabled={!form.full_name.trim()}>
                Admit student
              </Button>
            </div>
          </form>
        )}
      </DialogContent>
    </Dialog>
  );
}
