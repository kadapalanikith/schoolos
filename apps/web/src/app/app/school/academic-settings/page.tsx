"use client";

import { errorMessage } from "@schoolos/api-client";
import type {
  AcademicSettingsOut,
  AcademicSettingsUpdate,
  ExamTypeOut,
  FileGroup,
  GradeBand,
  GradingSchemeOut,
  ResultRule,
} from "@schoolos/types";
import { Badge, Button, Callout, Card, CardContent, CardHeader, CardTitle, Field, Input, Textarea } from "@schoolos/ui";
import { useRef, useState } from "react";
import { ActionError, num, readFile, useAction } from "@/components/academics/common";
import { ConfirmAction, NoActiveYear, Select, useSchoolContext } from "@/components/ops/common";
import { PageHeader } from "@/components/workspace/page-header";
import { LoadError, LoadingRows, RequirePermission } from "@/components/workspace/states";
import { api } from "@/lib/api";
import { useAsync } from "@/lib/use-async";

export default function AcademicSettingsPage() {
  const settings = useAsync(() => api.grading.settings(), []);
  const ctx = useSchoolContext();
  // Saving reloads the settings and starts the form afresh, so the confirmation is kept here.
  const [saved, setSaved] = useState(false);
  return (
    <RequirePermission permission="exams.manage">
      <PageHeader
        title="Grading & exams setup"
        description="Your school's own rules. They apply to results published from now on; results already published keep the rules they were published with."
      />
      <div className="grid gap-6">
        {ctx.data && !ctx.data.active_year ? <NoActiveYear canManage /> : <Schemes />}
        <ExamTypes />
        {settings.error ? <LoadError error={settings.error} onRetry={settings.reload} /> : null}
        {settings.data ? (
          <Policy
            key={settings.data.updated_at}
            s={settings.data}
            saved={saved}
            onEdit={() => setSaved(false)}
            onSaved={() => {
              setSaved(true);
              settings.reload();
            }}
          />
        ) : (
          <LoadingRows />
        )}
      </div>
    </RequirePermission>
  );
}

// ---- grading schemes -----------------------------------------------------------------------------------

function Schemes() {
  const schemes = useAsync(() => api.grading.schemes(), []);
  const subjects = useAsync(() => api.academics.subjects(), []);
  const [editing, setEditing] = useState<GradingSchemeOut | "new" | null>(null);
  if (schemes.error) return <LoadError error={schemes.error} onRetry={schemes.reload} />;
  if (!schemes.data) return <LoadingRows />;
  return (
    <Card>
      <CardHeader className="flex-row flex-wrap items-center justify-between gap-2">
        <div>
          <CardTitle>Grades</CardTitle>
          <p className="text-sm text-muted-foreground">
            One scheme for the year, and different ones for particular subjects if you need them.
          </p>
        </div>
        {!editing ? (
          <Button size="sm" variant="secondary" onClick={() => setEditing("new")}>
            Add a scheme
          </Button>
        ) : null}
      </CardHeader>
      <CardContent className="grid gap-4">
        {schemes.data.length === 0 && !editing ? (
          <Callout tone="info" title="No grades yet">
            Results and report cards show marks and percentages. Add a scheme to show grades as well.
          </Callout>
        ) : null}
        {editing ? (
          <SchemeForm
            from={editing === "new" ? null : editing}
            subjects={(subjects.data ?? []).filter((s) => s.status === "active")}
            onDone={(saved) => {
              setEditing(null);
              if (saved) schemes.reload();
            }}
          />
        ) : null}
        {schemes.data.map((g) => (
          <div key={g.id} className="grid gap-2 rounded-lg border border-border p-4">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <p className="font-semibold">
                {g.name} <Badge tone={g.subject_id ? "outline" : "primary"}>{g.subject_name ?? "All other subjects and totals"}</Badge>
              </p>
              <span className="flex gap-2">
                <Button size="sm" variant="ghost" aria-label={`Change ${g.name}`} onClick={() => setEditing(g)}>
                  Change
                </Button>
                <ConfirmAction
                  label="Stop using"
                  variant="ghost"
                  danger
                  title={`Stop using “${g.name}”?`}
                  description="Published results keep the grades they were given."
                  confirmLabel="Stop using"
                  onConfirm={() => api.grading.archiveScheme(g.id).then(schemes.reload)}
                />
              </span>
            </div>
            <ul className="flex flex-wrap gap-2 text-sm">
              {g.bands.map((b, i) => (
                <li key={b.label} className="rounded-md bg-surface-sunken px-3 py-1.5">
                  <span className="font-semibold">{b.label}</span>{" "}
                  <span className="tabular-nums text-muted-foreground">
                    {num(b.min_percent)}% {i === 0 ? "and above" : `to below ${num(g.bands[i - 1]!.min_percent)}%`}
                  </span>
                  {b.description ? ` · ${b.description}` : ""}
                  {b.is_pass === false ? " · not a pass" : ""}
                </li>
              ))}
            </ul>
          </div>
        ))}
      </CardContent>
    </Card>
  );
}

interface BandDraft {
  label: string;
  min: string;
  description: string;
  pass: "" | "yes" | "no";
}
const bandDraft = (b: GradeBand): BandDraft => ({
  label: b.label,
  min: String(b.min_percent),
  description: b.description ?? "",
  pass: b.is_pass === true ? "yes" : b.is_pass === false ? "no" : "",
});
const EMPTY: BandDraft = { label: "", min: "", description: "", pass: "" };

function SchemeForm({
  from,
  subjects,
  onDone,
}: {
  from: GradingSchemeOut | null;
  subjects: { id: string; name: string }[];
  onDone: (saved: boolean) => void;
}) {
  const [name, setName] = useState(from?.name ?? "");
  const [subject, setSubject] = useState(from?.subject_id ?? "");
  const [bands, setBands] = useState<BandDraft[]>(from ? from.bands.map(bandDraft) : [EMPTY, { ...EMPTY, min: "0" }]);
  const { busy, error, run } = useAction();
  const set = (i: number, patch: Partial<BandDraft>) => setBands(bands.map((b, j) => (j === i ? { ...b, ...patch } : b)));
  return (
    <form
      className="grid gap-3 rounded-lg border border-border bg-surface-sunken p-4"
      onSubmit={(e) => {
        e.preventDefault();
        void run("save", () =>
          api.grading
            .setScheme({
              name: name.trim(),
              subject_id: subject || null,
              bands: bands.map((b) => ({
                label: b.label.trim(),
                min_percent: Number(b.min),
                description: b.description.trim() || null,
                is_pass: b.pass === "" ? null : b.pass === "yes",
              })),
            })
            .then(() => onDone(true)),
        );
      }}
    >
      <div className="grid gap-3 sm:grid-cols-2">
        <Field label="Name" required>
          <Input value={name} maxLength={80} onChange={(e) => setName(e.target.value)} />
        </Field>
        <Field label="Used for" hint="Saving replaces the scheme in use for the same choice.">
          <Select value={subject} disabled={!!from} onChange={setSubject}>
            <option value="">The year: every subject without its own scheme, and totals</option>
            {subjects.map((s) => (
              <option key={s.id} value={s.id}>
                {s.name} only
              </option>
            ))}
          </Select>
        </Field>
      </div>
      <p className="text-sm text-muted-foreground">
        List the grades. Each one covers its starting percentage up to the next grade, and the lowest must start at 0.
      </p>
      {bands.map((b, i) => (
        <div key={i} className="grid grid-cols-2 items-end gap-2 sm:grid-cols-[6rem_7rem_1fr_9rem_auto]">
          <Field label="Grade">
            <Input value={b.label} maxLength={20} onChange={(e) => set(i, { label: e.target.value })} />
          </Field>
          <Field label="From %">
            <Input type="number" min={0} max={100} step="0.01" value={b.min} onChange={(e) => set(i, { min: e.target.value })} />
          </Field>
          <Field label="Meaning (optional)">
            <Input value={b.description} maxLength={80} onChange={(e) => set(i, { description: e.target.value })} />
          </Field>
          <Field label="Counts as">
            <Select value={b.pass} onChange={(v) => set(i, { pass: v as BandDraft["pass"] })}>
              <option value="">Not stated</option>
              <option value="yes">Pass</option>
              <option value="no">Not a pass</option>
            </Select>
          </Field>
          <Button
            variant="ghost"
            size="sm"
            type="button"
            aria-label={`Remove grade ${b.label || i + 1}`}
            disabled={bands.length === 1}
            onClick={() => setBands(bands.filter((_, j) => j !== i))}
          >
            Remove
          </Button>
        </div>
      ))}
      <ActionError error={error} />
      <div className="flex flex-wrap gap-2">
        <Button type="button" size="sm" variant="secondary" onClick={() => setBands([...bands, EMPTY])}>
          Add a grade
        </Button>
        <Button type="submit" size="sm" loading={!!busy} disabled={!name.trim() || bands.some((b) => !b.label.trim() || b.min === "")}>
          Save scheme
        </Button>
        <Button type="button" size="sm" variant="ghost" onClick={() => onDone(false)}>
          Cancel
        </Button>
      </div>
    </form>
  );
}

// ---- exam types ------------------------------------------------------------------------------------------

function ExamTypes() {
  const { data, error, reload } = useAsync(() => api.exams.types(), []);
  const [name, setName] = useState("");
  const action = useAction();
  const toggle = (t: ExamTypeOut) =>
    action.run(t.id, () => api.exams.updateType(t.id, { status: t.status === "active" ? "inactive" : "active" }).then(reload));
  return (
    <Card>
      <CardHeader>
        <CardTitle>Exam types</CardTitle>
        <p className="text-sm text-muted-foreground">What your school calls its exams: unit test, half-yearly, annual and so on.</p>
      </CardHeader>
      <CardContent className="grid gap-4">
        {error ? <LoadError error={error} onRetry={reload} /> : null}
        {data?.length ? (
          <ul className="flex flex-wrap gap-2">
            {data.map((t) => (
              <li key={t.id} className="flex items-center gap-2 rounded-lg border border-border py-1 pl-3 pr-1 text-sm">
                <span className={t.status === "inactive" ? "text-muted-foreground line-through" : "font-medium"}>{t.name}</span>
                <Button
                  size="sm"
                  variant="ghost"
                  loading={action.busy === t.id}
                  aria-label={`${t.status === "active" ? "Stop using" : "Use again"}: ${t.name}`}
                  onClick={() => void toggle(t)}
                >
                  {t.status === "active" ? "Stop using" : "Use again"}
                </Button>
              </li>
            ))}
          </ul>
        ) : null}
        <form
          className="flex flex-wrap items-end gap-2"
          onSubmit={(e) => {
            e.preventDefault();
            void action.run("add", () =>
              api.exams.createType({ name: name.trim(), sort_order: data?.length ?? 0 }).then(() => {
                setName("");
                reload();
              }),
            );
          }}
        >
          <Field label="New exam type">
            <Input value={name} maxLength={60} onChange={(e) => setName(e.target.value)} />
          </Field>
          <Button type="submit" variant="secondary" loading={action.busy === "add"} disabled={name.trim().length < 2}>
            Add
          </Button>
        </form>
        <ActionError error={action.error} />
      </CardContent>
    </Card>
  );
}

// ---- policy ------------------------------------------------------------------------------------------------

const GROUPS: [FileGroup, string][] = [
  ["pdf", "PDF"],
  ["image", "Photos (JPEG, PNG, WebP)"],
  ["document", "Word, PowerPoint, Excel"],
  ["text", "Plain text"],
];

function Policy({ s, saved, onEdit, onSaved }: { s: AcademicSettingsOut; saved: boolean; onEdit: () => void; onSaved: () => void }) {
  const [f, setF] = useState(s);
  const { busy, error, run } = useAction();
  const logo = useRef<HTMLInputElement>(null);
  const [logoError, setLogoError] = useState<string | null>(null);
  const set = (patch: Partial<AcademicSettingsOut>) => {
    onEdit();
    setF({ ...f, ...patch });
  };
  const check = (key: keyof AcademicSettingsOut, label: string, hint?: string) => (
    <label className="flex min-h-11 items-start gap-2 py-2 text-sm">
      <input type="checkbox" className="mt-0.5 size-4" checked={f[key] as boolean} onChange={(e) => set({ [key]: e.target.checked })} />
      <span>
        {label}
        {hint ? <span className="block text-muted-foreground">{hint}</span> : null}
      </span>
    </label>
  );
  const percent = (v: string) => (v === "" ? null : Number(v));
  const save = () => {
    const { has_logo: _logo, updated_at: _at, ...all } = f;
    const changes = Object.fromEntries(
      Object.entries(all).filter(([k, v]) => JSON.stringify(v) !== JSON.stringify(s[k as keyof AcademicSettingsOut])),
    ) as AcademicSettingsUpdate;
    for (const k of ["signatory_name", "signatory_title", "report_footer"] as const)
      if (k in changes) changes[k] = changes[k]?.trim() || null;
    return api.grading.updateSettings(changes).then(onSaved);
  };
  const uploadLogo = (file: File) =>
    readFile(file)
      .then((x) => api.grading.uploadLogo(x.content_base64))
      .then(() => {
        setLogoError(null);
        onSaved();
      })
      .catch((e: unknown) => setLogoError(errorMessage(e)));
  return (
    <form
      className="grid gap-6"
      onSubmit={(e) => {
        e.preventDefault();
        void run("save", save);
      }}
    >
      <Card>
        <CardHeader>
          <CardTitle>Marks and results</CardTitle>
        </CardHeader>
        <CardContent className="grid gap-2">
          {check("approval_required", "An administrator approves marks before results can be published")}
          {check(
            "absent_counts_as_zero",
            "Count an absent student's paper as zero in the total",
            "If off, absent papers are left out of the percentage and the student gets no pass or fail. Exempt papers are always left out.",
          )}
          {check(
            "show_rank",
            "Show each student's rank in class",
            "Off unless you choose it. Students with incomplete marks are never ranked.",
          )}
          <div className="grid gap-3 sm:grid-cols-3">
            <Field label="A student passes when">
              <Select value={f.result_rule} onChange={(v) => set({ result_rule: v as ResultRule })}>
                <option value="all_subjects">they pass every subject</option>
                <option value="overall">their total reaches a percentage</option>
                <option value="none">Don&apos;t show pass or fail overall</option>
              </Select>
            </Field>
            {f.result_rule === "overall" ? (
              <Field label="Pass percentage" required>
                <Input
                  type="number"
                  min={0}
                  max={100}
                  step="0.01"
                  value={f.overall_pass_percent ?? ""}
                  onChange={(e) => set({ overall_pass_percent: percent(e.target.value) })}
                />
              </Field>
            ) : null}
            <Field label="Flag for support below %" hint="For staff analytics only. Leave blank to flag failed subjects only.">
              <Input
                type="number"
                min={0}
                max={100}
                step="0.01"
                value={f.support_below_percent ?? ""}
                onChange={(e) => set({ support_below_percent: percent(e.target.value) })}
              />
            </Field>
          </div>
        </CardContent>
      </Card>
      <Card>
        <CardHeader>
          <CardTitle>Assignments</CardTitle>
        </CardHeader>
        <CardContent className="grid gap-3">
          {check("parents_see_feedback", "Parents see teachers' feedback on their child's work")}
          <Field label="Largest file (MB)" className="max-w-40">
            <Input type="number" min={1} max={5} value={f.max_file_mb} onChange={(e) => set({ max_file_mb: Number(e.target.value) })} />
          </Field>
          <fieldset>
            <legend className="text-sm font-semibold">Files people can attach</legend>
            <div className="flex flex-wrap gap-x-5">
              {GROUPS.map(([g, label]) => (
                <label key={g} className="flex min-h-11 items-center gap-2 text-sm">
                  <input
                    type="checkbox"
                    className="size-4"
                    checked={f.allowed_file_types.includes(g)}
                    onChange={(e) =>
                      set({
                        allowed_file_types: e.target.checked ? [...f.allowed_file_types, g] : f.allowed_file_types.filter((x) => x !== g),
                      })
                    }
                  />
                  {label}
                </label>
              ))}
            </div>
          </fieldset>
        </CardContent>
      </Card>
      <Card>
        <CardHeader>
          <CardTitle>Report cards</CardTitle>
        </CardHeader>
        <CardContent className="grid gap-3">
          {check("show_attendance", "Show attendance")}
          {check("show_remarks", "Show remarks, achievements and areas for improvement")}
          <div className="grid gap-3 sm:grid-cols-2">
            <Field label="Signed by" hint="The name printed under the signature line.">
              <Input value={f.signatory_name ?? ""} maxLength={120} onChange={(e) => set({ signatory_name: e.target.value })} />
            </Field>
            <Field label="Their title">
              <Input value={f.signatory_title ?? ""} maxLength={80} onChange={(e) => set({ signatory_title: e.target.value })} />
            </Field>
          </div>
          <Field label="Line at the foot of the card">
            <Textarea rows={2} maxLength={300} value={f.report_footer ?? ""} onChange={(e) => set({ report_footer: e.target.value })} />
          </Field>
          <Field label="Colour" className="max-w-40">
            <Input type="color" className="h-11 p-1" value={f.accent_color} onChange={(e) => set({ accent_color: e.target.value })} />
          </Field>
          <div className="grid gap-2">
            <p className="text-sm font-semibold">Logo</p>
            <div className="flex flex-wrap items-center gap-3">
              {s.has_logo ? (
                // eslint-disable-next-line @next/next/no-img-element -- served by the API behind the session cookie
                <img
                  src={api.grading.logoUrl(s.updated_at)}
                  alt="School logo"
                  className="size-16 rounded border border-border object-contain"
                />
              ) : (
                <span className="text-sm text-muted-foreground">No logo yet.</span>
              )}
              <input
                ref={logo}
                type="file"
                accept=".png,.jpg,.jpeg"
                className="sr-only"
                tabIndex={-1}
                aria-label="Logo file"
                onChange={(e) => {
                  const file = e.target.files?.[0];
                  e.target.value = "";
                  if (file) void uploadLogo(file);
                }}
              />
              <Button type="button" size="sm" variant="secondary" onClick={() => logo.current?.click()}>
                {s.has_logo ? "Replace logo" : "Upload logo"}
              </Button>
              {s.has_logo ? (
                <ConfirmAction
                  label="Remove"
                  variant="ghost"
                  title="Remove the logo?"
                  description="Report cards already made keep it."
                  confirmLabel="Remove logo"
                  onConfirm={() => api.grading.removeLogo().then(onSaved)}
                />
              ) : null}
            </div>
            <p className="text-xs text-muted-foreground">PNG or JPEG, up to 256 KB. Save other changes before changing the logo.</p>
            <ActionError error={logoError} />
          </div>
        </CardContent>
      </Card>
      <ActionError error={error} />
      {saved ? <Callout tone="success">Saved.</Callout> : null}
      <Button type="submit" className="justify-self-start" loading={!!busy} disabled={f.allowed_file_types.length === 0}>
        Save settings
      </Button>
    </form>
  );
}
