"use client";

import { errorMessage } from "@schoolos/api-client";
import type {
  Child,
  ExamStatus,
  FileGroup,
  FileOut,
  FileUpload,
  MarksStatus,
  PassResult,
  RunStatus,
  UploadLimits,
  WorkStatus,
} from "@schoolos/types";
import { Badge, type BadgeProps, Button, Callout, Field } from "@schoolos/ui";
import { Download, Paperclip, Trash2 } from "lucide-react";
import { useRouter, useSearchParams } from "next/navigation";
import { useCallback, useEffect, useId, useRef, useState } from "react";
import { Select } from "@/components/ops/common";
import { LoadError, LoadingRows } from "@/components/workspace/states";
import { api } from "@/lib/api";
import { useAsync } from "@/lib/use-async";

type Tone = BadgeProps["tone"];

const WORK: Record<WorkStatus, [string, Tone]> = {
  not_started: ["Not handed in", "outline"],
  draft: ["Draft, not handed in", "warning"],
  submitted: ["Handed in", "info"],
  returned: ["Returned for changes", "warning"],
  reviewed: ["Reviewed", "success"],
};
const MARKS: Record<MarksStatus, [string, Tone]> = {
  draft: ["Being entered", "outline"],
  submitted: ["Submitted", "info"],
  under_review: ["Under review", "info"],
  approved: ["Approved", "success"],
  published: ["Published", "primary"],
  reopened: ["Reopened for correction", "warning"],
};
const RUN: Record<RunStatus, [string, Tone]> = {
  draft: ["Adding remarks", "outline"],
  in_review: ["In review", "info"],
  published: ["Published", "success"],
  superseded: ["Replaced by a newer version", "neutral"],
  discarded: ["Discarded", "neutral"],
};
const EXAM: Record<ExamStatus, [string, Tone]> = {
  draft: ["Draft", "outline"],
  published: ["Timetable published", "success"],
  cancelled: ["Cancelled", "danger"],
};

export const WorkBadge = ({ status, late }: { status: WorkStatus; late?: boolean }) => (
  <span className="inline-flex flex-wrap gap-1">
    <Badge tone={WORK[status][1]}>{WORK[status][0]}</Badge>
    {late ? <Badge tone="warning">Late</Badge> : null}
  </span>
);
export const MarksBadge = ({ status }: { status: MarksStatus }) => <Badge tone={MARKS[status][1]}>{MARKS[status][0]}</Badge>;
export const RunBadge = ({ status }: { status: RunStatus }) => <Badge tone={RUN[status][1]}>{RUN[status][0]}</Badge>;
export const ExamBadge = ({ status }: { status: ExamStatus }) => <Badge tone={EXAM[status][1]}>{EXAM[status][0]}</Badge>;
export const marksStatusLabel = (s: MarksStatus) => MARKS[s][0];
export const MARKS_STATUSES = Object.keys(MARKS) as MarksStatus[];

export function ResultBadge({ result }: { result: PassResult | null }) {
  if (!result) return <span className="text-muted-foreground">—</span>;
  return <Badge tone={result === "pass" ? "success" : "danger"}>{result === "pass" ? "Pass" : "Not passed"}</Badge>;
}

export const num = (n: number | null | undefined) => (n === null || n === undefined ? "—" : String(Number(n.toFixed(2))));
export const pct = (n: number | null | undefined) => (n === null || n === undefined ? "—" : `${num(n)}%`);

/** `datetime-local` inputs work in the viewer's own time zone; the API always gets an instant. */
export const toInstant = (local: string) => (local ? new Date(local).toISOString() : "");
export function toLocalInput(iso: string | null | undefined): string {
  if (!iso) return "";
  const d = new Date(iso);
  const p = (n: number) => String(n).padStart(2, "0");
  return `${d.getFullYear()}-${p(d.getMonth() + 1)}-${p(d.getDate())}T${p(d.getHours())}:${p(d.getMinutes())}`;
}

/** Runs one action at a time, keeping its error on screen until the next attempt. */
export function useAction() {
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const run = useCallback(<T,>(name: string, action: () => Promise<T>): Promise<T | undefined> => {
    setBusy(name);
    setError(null);
    return action()
      .catch((e: unknown) => {
        setError(errorMessage(e));
        return undefined;
      })
      .finally(() => setBusy(null));
  }, []);
  return { busy, error, setError, run };
}

/** Asks before the page is left while something typed here isn't saved. */
export function useUnsaved(dirty: boolean) {
  useEffect(() => {
    if (!dirty) return;
    const warn = (e: BeforeUnloadEvent) => e.preventDefault();
    window.addEventListener("beforeunload", warn);
    return () => window.removeEventListener("beforeunload", warn);
  }, [dirty]);
}

export const ActionError = ({ error }: { error: string | null }) => (error ? <Callout tone="danger">{error}</Callout> : null);

// ---- files ----------------------------------------------------------------------------------------

const ACCEPT: Record<FileGroup, string> = {
  pdf: ".pdf",
  image: ".jpg,.jpeg,.png,.webp",
  document: ".docx,.pptx,.xlsx",
  text: ".txt",
};
const GROUP: Record<FileGroup, string> = { pdf: "PDF", image: "photos", document: "Word, PowerPoint and Excel", text: "plain text" };
export const limitsText = (l: UploadLimits) => `${l.allowed_file_types.map((t) => GROUP[t]).join(", ")}; up to ${l.max_file_mb} MB each`;
export const fileSize = (n: number) => (n < 1024 * 1024 ? `${Math.max(1, Math.round(n / 1024))} KB` : `${(n / 1024 / 1024).toFixed(1)} MB`);

export function readFile(file: File): Promise<FileUpload> {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onerror = () => reject(new Error("unreadable"));
    reader.onload = () => resolve({ file_name: file.name, content_base64: String(reader.result).split(",")[1] ?? "" });
    reader.readAsDataURL(file);
  });
}

export function FileList({ files, onRemove, empty }: { files: FileOut[]; onRemove?: (f: FileOut) => void; empty?: string }) {
  if (files.length === 0) return empty ? <p className="text-sm text-muted-foreground">{empty}</p> : null;
  return (
    <ul className="grid gap-2">
      {files.map((f) => (
        <li key={f.id} className="flex items-center justify-between gap-2 rounded-lg border border-border bg-surface px-3 py-2 text-sm">
          <a className="flex min-w-0 items-center gap-2 font-medium hover:underline" href={api.homework.fileUrl(f.id)} download>
            <Download className="size-4 shrink-0 text-muted-foreground" aria-hidden />
            <span className="truncate">{f.file_name}</span>
            <span className="shrink-0 font-normal text-muted-foreground">{fileSize(f.byte_size)}</span>
          </a>
          {onRemove ? (
            <Button size="icon" variant="ghost" aria-label={`Remove ${f.file_name}`} onClick={() => onRemove(f)}>
              <Trash2 aria-hidden />
            </Button>
          ) : null}
        </li>
      ))}
    </ul>
  );
}

/** Checks size before sending (the server checks size, type and content again). */
export function UploadFile({
  limits,
  onUpload,
  disabled,
  label = "Attach a file",
}: {
  limits: UploadLimits | undefined;
  onUpload: (f: FileUpload) => Promise<unknown>;
  disabled?: boolean;
  label?: string;
}) {
  const input = useRef<HTMLInputElement>(null);
  const id = useId();
  const { busy, error, setError, run } = useAction();
  return (
    <div className="grid gap-2">
      <input
        ref={input}
        id={id}
        type="file"
        className="sr-only"
        tabIndex={-1}
        aria-label={label}
        accept={limits?.allowed_file_types.map((t) => ACCEPT[t]).join(",")}
        onChange={(e) => {
          const file = e.target.files?.[0];
          e.target.value = "";
          if (!file) return;
          if (limits && file.size > limits.max_file_mb * 1024 * 1024) {
            setError(`That file is ${fileSize(file.size)}. The limit is ${limits.max_file_mb} MB.`);
            return;
          }
          void run("upload", () => readFile(file).then(onUpload));
        }}
      />
      <div className="flex flex-wrap items-center gap-3">
        <Button
          type="button"
          size="sm"
          variant="secondary"
          disabled={disabled || !limits}
          loading={!!busy}
          onClick={() => input.current?.click()}
        >
          <Paperclip aria-hidden /> {label}
        </Button>
        {limits ? <span className="text-xs text-muted-foreground">{limitsText(limits)}</span> : null}
      </div>
      <ActionError error={error} />
    </div>
  );
}

// ---- guardians --------------------------------------------------------------------------------------

/** The child being viewed, kept in the URL (`?student=`) so links and the back button work. */
export function ForChild({ children }: { children: (child: Child) => React.ReactNode }) {
  const kids = useAsync(() => api.me.children(), []);
  const params = useSearchParams();
  const router = useRouter();
  if (kids.error) return <LoadError error={kids.error} onRetry={kids.reload} />;
  if (!kids.data) return <LoadingRows />;
  const child = kids.data.find((c) => c.student_id === params.get("student")) ?? kids.data[0];
  if (!child) {
    return (
      <Callout tone="info" title="No children linked yet">
        Your school links parents to students and verifies each relationship. If you expected to see your child here, contact the school
        office.
      </Callout>
    );
  }
  return (
    <>
      {kids.data.length > 1 ? (
        <Field label="Child" className="mb-4 max-w-xs">
          <Select
            value={child.student_id}
            onChange={(v) => {
              const q = new URLSearchParams(params.toString());
              q.set("student", v);
              router.replace(`?${q.toString()}`);
            }}
          >
            {kids.data.map((c) => (
              <option key={c.student_id} value={c.student_id}>
                {c.full_name}
              </option>
            ))}
          </Select>
        </Field>
      ) : (
        <p className="mb-4 text-sm font-medium text-muted-foreground">{child.full_name}</p>
      )}
      <div key={child.student_id}>{children(child)}</div>
    </>
  );
}

// ---- tables and bars ---------------------------------------------------------------------------------

export function Table({ head, children, caption }: { head: React.ReactNode[]; children: React.ReactNode; caption: string }) {
  return (
    // eslint-disable-next-line jsx-a11y/no-noninteractive-tabindex -- a scrolling region must be reachable by keyboard
    <div className="overflow-x-auto rounded-lg border border-border" tabIndex={0} role="region" aria-label={caption}>
      <table className="w-full border-collapse text-sm">
        <caption className="sr-only">{caption}</caption>
        <thead className="bg-surface-sunken text-left">
          <tr>
            {head.map((h, i) => (
              <th key={i} scope="col" className="whitespace-nowrap px-3 py-2 font-semibold">
                {h}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>{children}</tbody>
      </table>
    </div>
  );
}
export const Row = ({ children }: { children: React.ReactNode }) => <tr className="border-t border-border">{children}</tr>;
export const Cell = ({ children, className = "" }: { children?: React.ReactNode; className?: string }) => (
  <td className={`px-3 py-2 ${className}`}>{children}</td>
);

/**
 * One measure across categories: a single hue, an axis from zero to `max`, and the value written
 * beside every bar, so nothing depends on colour or hovering.
 */
export function Bars({
  items,
  max,
  format,
  label,
}: {
  items: { key: string; label: string; value: number | null; detail?: string }[];
  max: number;
  format: (n: number | null) => string;
  label: string;
}) {
  return (
    <ul aria-label={label} className="grid gap-2.5">
      {items.map((i) => (
        <li
          key={i.key}
          title={`${i.label}: ${format(i.value)}${i.detail ? `, ${i.detail}` : ""}`}
          className="grid grid-cols-[minmax(0,9rem)_1fr_auto] items-center gap-3 text-sm"
        >
          <span className="truncate">{i.label}</span>
          <span className="h-3 border-l border-border-strong" aria-hidden>
            <span
              className="block h-full rounded-r bg-primary"
              style={{ width: `${max > 0 && i.value ? Math.min(100, (i.value / max) * 100) : 0}%` }}
            />
          </span>
          <span className="text-right tabular-nums">
            <span className="font-semibold">{format(i.value)}</span>
            {i.detail ? <span className="ml-2 text-xs text-muted-foreground">{i.detail}</span> : null}
          </span>
        </li>
      ))}
    </ul>
  );
}
