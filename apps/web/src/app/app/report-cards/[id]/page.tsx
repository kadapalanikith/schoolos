"use client";

import type { CardMark, ReportCardOut } from "@schoolos/types";
import { Badge, Button } from "@schoolos/ui";
import { Download, Printer } from "lucide-react";
import { useParams } from "next/navigation";
import { num, pct } from "@/components/academics/common";
import { formatDay } from "@/components/ops/common";
import { LoadError, LoadingRows, RequirePermission } from "@/components/workspace/states";
import { api } from "@/lib/api";
import { formatDate } from "@/lib/format";
import { useAsync } from "@/lib/use-async";

/** One card on screen, laid out to print on A4. The PDF holds the same figures. */
export default function ReportCardPage() {
  const { id } = useParams<{ id: string }>();
  const { data, error, reload } = useAsync(() => api.reportCards.card(id), [id]);
  return (
    <RequirePermission permission={["exams.manage", "marks.enter", "marks.read.self", "marks.read.linked_children"]}>
      {error ? (
        <LoadError error={error} onRetry={reload} />
      ) : !data ? (
        <LoadingRows rows={6} />
      ) : (
        <>
          <div className="mb-4 flex flex-wrap justify-end gap-2 print:hidden">
            <Button variant="secondary" onClick={() => window.print()}>
              <Printer aria-hidden /> Print
            </Button>
            <Button asChild>
              <a href={api.reportCards.pdfUrl(id)} download>
                <Download aria-hidden /> Download PDF
              </a>
            </Button>
          </div>
          <ReportCard c={data} />
        </>
      )}
    </RequirePermission>
  );
}

function mark(m: CardMark): string {
  if (m.status === "scored") return `${num(m.marks)}/${num(m.max_marks)}`;
  return m.status === "absent" ? "Absent" : m.status === "exempt" ? "Exempt" : "—";
}

function ReportCard({ c }: { c: ReportCardOut }) {
  const { layout: l, data: d } = c;
  const many = d.exams.length > 1;
  const weighted = new Set(d.exams.map((e) => e.weight)).size > 1;
  const facts: [string, string | number | null][] = [
    ["Student", d.student_name],
    ["Class", l.section_label],
    ["Admission number", d.admission_number],
    ["Roll number", d.roll_number],
    ["Date of birth", d.date_of_birth ? formatDay(d.date_of_birth) : null],
    ["Class teacher", l.class_teacher],
  ];
  const summary: [string, string][] = [["Percentage", pct(d.percent)]];
  if (d.grade) summary.push(["Grade", d.grade]);
  if (d.result) summary.push(["Result", d.result === "pass" ? "Pass" : "Not passed"]);
  if (l.show_rank && d.rank) summary.push(["Rank in class", String(d.rank)]);
  if (d.attendance) summary.push(["Attendance", pct(d.attendance.percent)]);
  const words: [string, string | null][] = l.show_remarks
    ? [
        ["Teacher's remarks", c.teacher_remark],
        ["Achievements", c.achievements],
        ["Areas for improvement", c.improvements],
      ]
    : [];
  const bands = l.bands.map((b, i) => {
    const above = l.bands[i - 1];
    const top = above ? `below ${num(above.min_percent)}` : "100";
    return `${b.label} ${num(b.min_percent)} to ${top}%${b.description ? ` (${b.description})` : ""}`;
  });
  const signatures: [string | null, string][] = [
    [l.class_teacher, "Class teacher"],
    [null, "Parent or guardian"],
    [l.signatory_name, l.signatory_title ?? "Authorised signature"],
  ];
  return (
    <article className="mx-auto grid max-w-3xl gap-5 rounded-xl border border-border bg-surface p-5 sm:p-8 print:max-w-none print:border-0 print:p-0 print:text-[11px]">
      <header className="flex items-center gap-4 border-b-2 pb-4" style={{ borderColor: l.accent_color }}>
        {/* eslint-disable-next-line @next/next/no-img-element -- a data URL stored with the card */}
        {l.logo ? <img src={l.logo} alt="" className="size-16 object-contain" /> : null}
        <div className="min-w-0 text-sm text-muted-foreground">
          <h1 className="font-display text-xl font-semibold text-foreground sm:text-2xl">{l.school_name}</h1>
          {l.address ? <p>{l.address}</p> : null}
          {l.contact ? <p>{l.contact}</p> : null}
          {l.board ? (
            <p>
              {l.board}
              {l.affiliation_number ? ` · Affiliation ${l.affiliation_number}` : ""}
            </p>
          ) : null}
        </div>
      </header>
      <div className="flex flex-wrap items-baseline justify-between gap-2">
        <h2 className="text-lg font-semibold">{c.title}</h2>
        <p className="text-sm text-muted-foreground">
          {l.term ? `${l.term} · ` : ""}
          {l.academic_year}
        </p>
      </div>
      {c.status !== "published" ? (
        <Badge tone="warning" className="justify-self-start">
          {c.status === "superseded" ? "Replaced by a newer version" : "Draft, not published"}
        </Badge>
      ) : null}
      <dl className="grid grid-cols-2 gap-3 rounded-lg bg-surface-sunken p-4 text-sm sm:grid-cols-3 print:grid-cols-3">
        {facts
          .filter(([, v]) => v !== null)
          .map(([k, v]) => (
            <div key={k}>
              <dt className="text-xs text-muted-foreground">{k}</dt>
              <dd className="font-semibold">{v}</dd>
            </div>
          ))}
      </dl>
      {/* eslint-disable-next-line jsx-a11y/no-noninteractive-tabindex -- a scrolling region must be reachable by keyboard */}
      <div className="overflow-x-auto print:overflow-visible" tabIndex={0} role="region" aria-label="Marks">
        <table className="w-full border-collapse text-sm print:text-[11px]">
          <thead>
            <tr className="border-b-2 border-border-strong text-left">
              <th scope="col" className="py-2 pr-2">
                Subject
              </th>
              {d.exams.map((e, i) => (
                <th key={i} scope="col" className="px-2 py-2">
                  {many ? e.name : "Marks"}
                  {many && weighted ? (
                    <span className="block text-xs font-normal text-muted-foreground">weight {num(e.weight)}</span>
                  ) : null}
                </th>
              ))}
              {["%", "Grade", "Result"].map((h) => (
                <th key={h} scope="col" className="px-2 py-2">
                  {h}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {d.subjects.map((s) => (
              <tr key={s.subject_id} className="border-b border-border">
                <th scope="row" className="py-2 pr-2 text-left font-medium">
                  {s.subject_name}
                </th>
                {s.exams.map((m, i) => (
                  <td key={i} className="whitespace-nowrap px-2 py-2 tabular-nums">
                    {mark(m)}
                  </td>
                ))}
                <td className="px-2 py-2 tabular-nums">{num(s.percent)}</td>
                <td className="px-2 py-2">{s.grade ?? "—"}</td>
                <td className="whitespace-nowrap px-2 py-2">{s.passed === null ? "—" : s.passed ? "Pass" : "Not passed"}</td>
              </tr>
            ))}
          </tbody>
          <tfoot>
            <tr className="font-semibold">
              <th scope="row" className="py-2 pr-2 text-left">
                Total
              </th>
              {d.exams.map((e, i) => (
                <td key={i} className="whitespace-nowrap px-2 py-2 tabular-nums">
                  {num(e.obtained)}/{num(e.maximum)}
                </td>
              ))}
              <td className="px-2 py-2 tabular-nums">{num(d.percent)}</td>
              <td className="px-2 py-2">{d.grade ?? "—"}</td>
              <td />
            </tr>
          </tfoot>
        </table>
      </div>
      <dl className="flex flex-wrap gap-3">
        {summary.map(([k, v]) => (
          <div key={k} className="min-w-28 flex-1 rounded-lg border border-border p-3 text-center">
            <dt className="text-xs text-muted-foreground">{k}</dt>
            <dd className="text-lg font-semibold tabular-nums">{v}</dd>
          </div>
        ))}
      </dl>
      {d.attendance ? (
        <p className="text-sm text-muted-foreground">
          Attendance {formatDay(d.attendance.from_date)} to {formatDay(d.attendance.to_date)}: {d.attendance.present} present,{" "}
          {d.attendance.late} late, {d.attendance.absent} absent, {d.attendance.excused} on approved leave (not counted in the percentage).
        </p>
      ) : null}
      {words
        .filter(([, v]) => v)
        .map(([k, v]) => (
          <section key={k}>
            <h3 className="text-sm font-semibold">{k}</h3>
            <p className="whitespace-pre-wrap text-sm">{v}</p>
          </section>
        ))}
      {bands.length ? <p className="text-xs text-muted-foreground">Grades: {bands.join(" · ")}</p> : null}
      <footer className="grid gap-6 pt-8 text-center text-sm">
        <div className="grid grid-cols-3 gap-6">
          {signatures.map(([name, role]) => (
            <div key={role} className="border-t border-border-strong pt-1">
              <p className="min-h-5 font-semibold">{name}</p>
              <p className="text-xs text-muted-foreground">{role}</p>
            </div>
          ))}
        </div>
        <p className="text-xs text-muted-foreground">
          {c.published_at ? `Published ${formatDate(c.published_at)}. ` : ""}
          {c.published_at && c.approved_by_name ? `Approved by ${c.approved_by_name}. ` : ""}
          Version {c.version}. {l.footer}
        </p>
      </footer>
    </article>
  );
}
