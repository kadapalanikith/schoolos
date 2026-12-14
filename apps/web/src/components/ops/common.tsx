"use client";

import { errorMessage } from "@schoolos/api-client";
import type { AttendanceCounts, AttendanceStatus, AttendanceSummary, SchoolContext } from "@schoolos/types";
import {
  Badge,
  Button,
  type ButtonProps,
  Callout,
  Dialog,
  DialogContent,
  Field,
  StatusBadge,
  Textarea,
  cn,
  inputClasses,
} from "@schoolos/ui";
import { useState } from "react";
import { api } from "@/lib/api";
import { useAsync } from "@/lib/use-async";

export const WEEKDAYS = ["", "Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"] as const;
export const WEEKDAYS_SHORT = ["", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"] as const;

const dayFormat = new Intl.DateTimeFormat("en-IN", { day: "numeric", month: "short", year: "numeric" });
const dayFormatLong = new Intl.DateTimeFormat("en-IN", { weekday: "long", day: "numeric", month: "long", year: "numeric" });

/** Plain calendar dates (YYYY-MM-DD) are school-local days: never shift them through UTC. */
function parseDay(ymd: string): Date {
  const [y, m, d] = ymd.split("-").map(Number);
  return new Date(y ?? 1970, (m ?? 1) - 1, d ?? 1);
}
export const formatDay = (ymd: string | null | undefined) => (ymd ? dayFormat.format(parseDay(ymd)) : "—");
export const formatDayLong = (ymd: string | null | undefined) => (ymd ? dayFormatLong.format(parseDay(ymd)) : "—");
export const formatRange = (a: string, b: string) => (a === b ? formatDay(a) : `${formatDay(a)} – ${formatDay(b)}`);
export const hhmm = (t: string) => t.slice(0, 5);

export function addDays(ymd: string, days: number): string {
  const d = parseDay(ymd);
  d.setDate(d.getDate() + days);
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
}

/** The school's own "today" and calendar: the server computes it in the school's timezone. */
export function useSchoolContext() {
  return useAsync<SchoolContext>(() => api.config.context(), []);
}

export function AttendanceBadge({ status }: { status: AttendanceStatus | null | undefined }) {
  if (!status) return <Badge tone="outline">Not marked</Badge>;
  return <StatusBadge status={status === "excused" ? "leave" : status} />;
}

export function percentText(summary: AttendanceSummary | null | undefined): string {
  return summary?.percent === null || summary?.percent === undefined ? "No classes yet" : `${summary.percent.toFixed(1)}%`;
}

export function CountsLine({ counts }: { counts: AttendanceCounts }) {
  return (
    <span className="text-sm text-muted-foreground">
      {counts.marked}/{counts.total} marked · {counts.present} present · {counts.late} late · {counts.absent} absent
      {counts.excused ? ` · ${counts.excused} on leave` : ""}
    </span>
  );
}

export function Select({
  value,
  onChange,
  children,
  className,
  ...rest
}: Omit<React.SelectHTMLAttributes<HTMLSelectElement>, "onChange"> & { onChange: (value: string) => void }) {
  return (
    <select className={cn(inputClasses, className)} value={value} onChange={(e) => onChange(e.target.value)} {...rest}>
      {children}
    </select>
  );
}

export function Stat({
  label,
  value,
  detail,
  tone,
}: {
  label: string;
  value: React.ReactNode;
  detail?: React.ReactNode;
  tone?: "warning" | "danger";
}) {
  return (
    <div className="rounded-xl border border-border bg-surface p-4">
      <p className="text-sm text-muted-foreground">{label}</p>
      <p
        className={cn(
          "mt-1 font-display text-2xl font-semibold tabular-nums",
          tone === "danger" && "text-danger",
          tone === "warning" && "text-warning",
        )}
      >
        {value}
      </p>
      {detail ? <p className="mt-1 text-xs text-muted-foreground">{detail}</p> : null}
    </div>
  );
}

/**
 * A button that asks for confirmation (and optionally a reason) before running an action
 * that changes records. The dialog stays open with the server's error if it fails.
 */
export function ConfirmAction({
  label,
  title,
  description,
  confirmLabel,
  reason,
  reasonLabel = "Reason",
  reasonHint,
  onConfirm,
  variant = "secondary",
  size = "sm",
  danger,
  disabled,
}: {
  label: React.ReactNode;
  title: string;
  description?: string;
  confirmLabel: string;
  /** "required" asks for a reason (min 3 chars), "optional" offers one. */
  reason?: "required" | "optional";
  reasonLabel?: string;
  reasonHint?: string;
  onConfirm: (reason: string) => Promise<unknown>;
  variant?: ButtonProps["variant"];
  size?: ButtonProps["size"];
  danger?: boolean;
  disabled?: boolean;
}) {
  const [open, setOpen] = useState(false);
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const tooShort = reason === "required" && text.trim().length < 3;
  return (
    <Dialog
      open={open}
      onOpenChange={(o) => {
        setOpen(o);
        if (!o) {
          setText("");
          setError(null);
        }
      }}
    >
      <Button variant={variant} size={size} disabled={disabled} onClick={() => setOpen(true)}>
        {label}
      </Button>
      <DialogContent title={title} description={description}>
        <form
          className="grid gap-4"
          onSubmit={(e) => {
            e.preventDefault();
            setBusy(true);
            setError(null);
            onConfirm(text.trim())
              .then(() => setOpen(false))
              .catch((err: unknown) => setError(errorMessage(err)))
              .finally(() => setBusy(false));
          }}
        >
          {reason ? (
            <Field label={reasonLabel} required={reason === "required"} hint={reasonHint}>
              <Textarea value={text} onChange={(e) => setText(e.target.value)} maxLength={500} rows={3} />
            </Field>
          ) : null}
          {error ? <Callout tone="danger">{error}</Callout> : null}
          <div className="flex justify-end gap-2">
            <Button type="button" variant="ghost" onClick={() => setOpen(false)}>
              Cancel
            </Button>
            <Button type="submit" variant={danger ? "danger" : "primary"} loading={busy} disabled={tooShort}>
              {confirmLabel}
            </Button>
          </div>
        </form>
      </DialogContent>
    </Dialog>
  );
}

/** Shown wherever work depends on an active academic year. */
export function NoActiveYear({ canManage }: { canManage: boolean }) {
  return (
    <Callout tone="warning" title="No active academic year">
      {canManage ? (
        <>
          Create and activate an academic year in{" "}
          <a className="font-semibold text-primary underline" href="/app/school/settings">
            Year &amp; settings
          </a>{" "}
          first. Classes, attendance and timetables all belong to a year.
        </>
      ) : (
        "Your school hasn't started an academic year yet. Ask your school administrator."
      )}
    </Callout>
  );
}

export function ClosedDay({ closure }: { closure: string | null }) {
  return (
    <Callout tone="info" title="School is closed today">
      {closure ? `${closure}.` : "Today isn't a working day."} Attendance isn't taken on closed days.
    </Callout>
  );
}
