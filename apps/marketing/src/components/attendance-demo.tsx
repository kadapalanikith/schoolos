"use client";

import { Avatar, Badge, Button, Segmented, cn } from "@schoolos/ui";
import { CalendarOff, Check, Clock3, RotateCcw, X } from "lucide-react";
import { useMemo, useState } from "react";

type Status = "present" | "absent" | "late" | "leave";

// Fictional sample names for this demonstration only.
const SAMPLE = [
  "Aarav Reddy",
  "Bhavya Naidu",
  "Charan Kumar",
  "Divya Sri",
  "Farhan Shaik",
  "Gayathri Rao",
  "Harsha Vardhan",
  "Ishita Varma",
];

const options = [
  { value: "present", label: "Present", icon: <Check aria-hidden />, activeClassName: "!bg-success-soft !text-success" },
  { value: "absent", label: "Absent", icon: <X aria-hidden />, activeClassName: "!bg-danger-soft !text-danger" },
  { value: "late", label: "Late", icon: <Clock3 aria-hidden />, activeClassName: "!bg-warning-soft !text-warning" },
  { value: "leave", label: "Leave", icon: <CalendarOff aria-hidden />, activeClassName: "!bg-info-soft !text-info" },
] as const;

/**
 * A working demonstration of the SchoolOS attendance interaction pattern:
 * everyone starts Present; the teacher only touches exceptions. Local state only —
 * nothing is sent anywhere.
 */
export function AttendanceDemo() {
  const initial = useMemo(() => Object.fromEntries(SAMPLE.map((n) => [n, "present" as Status])), []);
  const [marks, setMarks] = useState<Record<string, Status>>(initial);
  const [submitted, setSubmitted] = useState(false);
  const counts = Object.values(marks).reduce<Record<Status, number>>((acc, s) => ({ ...acc, [s]: acc[s] + 1 }), {
    present: 0,
    absent: 0,
    late: 0,
    leave: 0,
  });
  const taps = Object.values(marks).filter((s) => s !== "present").length;

  return (
    <div className="overflow-hidden rounded-xl border border-border bg-surface shadow-lg">
      <div className="flex flex-wrap items-center justify-between gap-3 border-b border-border px-4 py-3">
        <div>
          <p className="text-sm font-semibold">Class 7 · Section B — Period 1</p>
          <p className="text-xs text-muted-foreground">Sample data · try it</p>
        </div>
        <div className="flex gap-1.5" aria-live="polite">
          <Badge tone="success">{counts.present} present</Badge>
          {counts.absent ? <Badge tone="danger">{counts.absent} absent</Badge> : null}
          {counts.late ? <Badge tone="warning">{counts.late} late</Badge> : null}
          {counts.leave ? <Badge tone="info">{counts.leave} leave</Badge> : null}
        </div>
      </div>
      <ul className="divide-y divide-border">
        {SAMPLE.map((name, i) => (
          <li
            key={name}
            className={cn(
              "flex items-center justify-between gap-3 px-4 py-2.5 transition-colors",
              marks[name] !== "present" && "bg-surface-sunken",
            )}
          >
            <div className="flex min-w-0 items-center gap-3">
              <span className="hidden w-5 text-right text-xs tabular text-muted-foreground sm:inline">{i + 1}</span>
              <Avatar name={name} size={32} />
              <span className="truncate text-sm font-medium">{name}</span>
            </div>
            <Segmented
              aria-label={`Attendance for ${name}`}
              value={marks[name] ?? "present"}
              onValueChange={(v) => {
                setSubmitted(false);
                setMarks((m) => ({ ...m, [name]: v }));
              }}
              options={options}
            />
          </li>
        ))}
      </ul>
      <div className="flex flex-wrap items-center justify-between gap-3 border-t border-border bg-surface-sunken px-4 py-3">
        <p className="text-sm text-muted-foreground" aria-live="polite">
          {submitted
            ? "Submitted. In SchoolOS, parents of absent students would be notified."
            : `${taps} ${taps === 1 ? "tap" : "taps"} so far for ${SAMPLE.length} students.`}
        </p>
        <div className="flex gap-2">
          <Button
            variant="ghost"
            size="sm"
            onClick={() => {
              setMarks(initial);
              setSubmitted(false);
            }}
          >
            <RotateCcw aria-hidden /> Reset
          </Button>
          <Button size="sm" onClick={() => setSubmitted(true)} disabled={submitted}>
            {submitted ? <Check aria-hidden /> : null}
            {submitted ? "Submitted" : "Submit attendance"}
          </Button>
        </div>
      </div>
    </div>
  );
}
