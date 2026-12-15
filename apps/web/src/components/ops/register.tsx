"use client";

import { ApiError, errorMessage } from "@schoolos/api-client";
import type { AttendanceStatus, SessionDetail } from "@schoolos/types";
import { Badge, Button, Callout, Card, CardContent, CardHeader, CardTitle, Input, Segmented, Spinner } from "@schoolos/ui";
import { QrCode, RotateCcw } from "lucide-react";
import QRCode from "qrcode";
import { useEffect, useMemo, useRef, useState } from "react";
import { LoadError, LoadingRows } from "@/components/workspace/states";
import { api } from "@/lib/api";
import { formatDateTime } from "@/lib/format";
import { AttendanceBadge, ConfirmAction, CountsLine, formatDayLong } from "./common";

const OPTIONS: { value: AttendanceStatus; label: string; activeClassName: string }[] = [
  { value: "present", label: "Present", activeClassName: "!bg-success-soft !text-success" },
  { value: "late", label: "Late", activeClassName: "!bg-warning-soft !text-warning" },
  { value: "absent", label: "Absent", activeClassName: "!bg-danger-soft !text-danger" },
  { value: "excused", label: "Excused", activeClassName: "!bg-info-soft !text-info" },
];

const SOURCE: Record<string, string> = {
  manual: "Marked by teacher",
  qr: "QR check-in",
  teacher_assisted: "Teacher-assisted",
  leave: "Approved leave",
  auto_absent: "Not marked at close",
  correction: "Corrected",
};

interface Draft {
  status: AttendanceStatus;
  note: string;
}

/**
 * A register: marks are kept as a local draft until "Save" so a teacher can work through the
 * roll, and nothing is shown as saved until the server confirms. Closed registers can still be
 * corrected, but every change then needs a reason and is kept as an audit trail.
 */
export function Register({
  sessionId,
  onChanged,
  onDirtyChange,
}: {
  sessionId: string;
  onChanged?: () => void;
  onDirtyChange?: (dirty: boolean) => void;
}) {
  const [session, setSession] = useState<SessionDetail | null>(null);
  const [loadError, setLoadError] = useState<unknown>(null);
  const [draft, setDraft] = useState<Record<string, Draft>>({});
  const [saving, setSaving] = useState(false);
  const [saveError, setSaveError] = useState<string | null>(null);
  const [savedAt, setSavedAt] = useState<Date | null>(null);
  const [showQr, setShowQr] = useState(false);
  const dirtyRef = useRef(false);

  const load = useMemo(
    () => () =>
      api.attendance
        .session(sessionId)
        .then((s) => {
          setSession(s);
          setLoadError(null);
        })
        .catch(setLoadError),
    [sessionId],
  );
  useEffect(() => {
    setDraft({});
    void load();
  }, [load]);

  const changes = useMemo(() => {
    if (!session) return [];
    return session.roster
      .filter((e) => {
        const d = draft[e.student_id];
        return d && (d.status !== e.record?.status || (d.note || null) !== (e.record?.note ?? null));
      })
      .map((e) => ({ student_id: e.student_id, status: draft[e.student_id]!.status, note: draft[e.student_id]!.note || null }));
  }, [draft, session]);
  const dirty = changes.length > 0;
  dirtyRef.current = dirty;
  useEffect(() => {
    onDirtyChange?.(dirty);
    return () => onDirtyChange?.(false);
  }, [dirty, onDirtyChange]);

  // Live roster while the QR code is on screen (students checking in).
  useEffect(() => {
    if (!showQr) return;
    const t = setInterval(() => {
      if (!dirtyRef.current) void load();
    }, 4000);
    return () => clearInterval(t);
  }, [showQr, load]);

  // Warn before leaving with unsaved marks.
  useEffect(() => {
    const h = (e: BeforeUnloadEvent) => {
      if (dirtyRef.current) e.preventDefault();
    };
    window.addEventListener("beforeunload", h);
    return () => window.removeEventListener("beforeunload", h);
  }, []);

  if (loadError && !session) return <LoadError error={loadError} onRetry={() => void load()} />;
  if (!session) return <LoadingRows rows={6} />;
  const closed = session.status === "closed";

  const save = (reason?: string) => {
    setSaving(true);
    setSaveError(null);
    return api.attendance
      .mark(session.id, { records: changes, reason: reason || null })
      .then((s) => {
        setSession(s);
        setDraft({});
        setSavedAt(new Date());
        onChanged?.();
      })
      .catch((err: unknown) => {
        setSaveError(errorMessage(err));
        throw err;
      })
      .finally(() => setSaving(false));
  };

  const setAll = (status: AttendanceStatus) => {
    const next: Record<string, Draft> = { ...draft };
    for (const e of session.roster) {
      if (e.on_leave || e.record) continue; // never overwrite existing marks or leave in bulk
      next[e.student_id] = { status, note: "" };
    }
    setDraft(next);
  };

  return (
    <Card>
      <CardHeader className="gap-2">
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div>
            <CardTitle>
              {session.section_label}
              {session.period_name ? ` · ${session.period_name}` : ""}
              {session.subject_name ? ` · ${session.subject_name}` : ""}
            </CardTitle>
            <p className="text-sm text-muted-foreground">{formatDayLong(session.session_date)}</p>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            {closed ? <Badge tone="neutral">Closed {formatDateTime(session.closed_at)}</Badge> : <Badge tone="success">Open</Badge>}
            {session.mode === "qr" ? <Badge tone="info">QR</Badge> : null}
          </div>
        </div>
        <CountsLine counts={session.counts} />
      </CardHeader>
      <CardContent className="grid gap-4">
        {!session.can_edit ? (
          <Callout tone="info">
            You can view this register but not change it. Teachers can change registers from the last 7 days; an administrator can change
            older ones.
          </Callout>
        ) : null}
        {closed && session.can_edit ? (
          <Callout tone="warning" title="This register is closed">
            You can still correct a mark. Each correction asks for a reason and is kept in the register&apos;s history.
          </Callout>
        ) : null}
        {session.can_edit && !closed ? (
          <div className="flex flex-wrap gap-2">
            <Button size="sm" variant="secondary" onClick={() => setAll("present")}>
              Mark unmarked present
            </Button>
            <QrToggle session={session} showing={showQr} onToggle={setShowQr} onRestarted={setSession} />
          </div>
        ) : null}
        {showQr && !closed ? <QrPanel sessionId={session.id} /> : null}
        {session.roster.length === 0 ? (
          <p className="rounded-lg border border-dashed border-border p-6 text-center text-sm text-muted-foreground">
            No students are enrolled in this section for this date.
          </p>
        ) : (
          <ul className="grid divide-y divide-border rounded-lg border border-border">
            {session.roster.map((e) => {
              const d = draft[e.student_id];
              const value = d?.status ?? e.record?.status;
              return (
                <li key={e.student_id} className="grid gap-2 p-3 sm:grid-cols-[1fr_auto] sm:items-center">
                  <div className="min-w-0">
                    <p className="truncate font-medium">
                      {e.roll_number ? <span className="mr-2 tabular-nums text-muted-foreground">{e.roll_number}.</span> : null}
                      {e.full_name}
                    </p>
                    <p className="flex flex-wrap items-center gap-2 text-xs text-muted-foreground">
                      {e.on_leave ? <Badge tone="info">On approved {e.on_leave} leave</Badge> : null}
                      {e.record ? (
                        <>
                          <AttendanceBadge status={e.record.status} /> {SOURCE[e.record.source] ?? e.record.source}
                          {e.record.note ? ` · “${e.record.note}”` : ""}
                        </>
                      ) : null}
                      {d ? <Badge tone="warning">Unsaved</Badge> : null}
                    </p>
                  </div>
                  {session.can_edit ? (
                    <div className="grid gap-1.5 sm:justify-items-end">
                      <Segmented
                        aria-label={`Attendance for ${e.full_name}`}
                        value={(value ?? "") as AttendanceStatus}
                        onValueChange={(v) => setDraft({ ...draft, [e.student_id]: { status: v, note: d?.note ?? e.record?.note ?? "" } })}
                        options={OPTIONS}
                      />
                      {d && d.status !== "present" ? (
                        <Input
                          aria-label={`Note for ${e.full_name}`}
                          placeholder="Note (optional)"
                          value={d.note}
                          maxLength={300}
                          onChange={(ev) => setDraft({ ...draft, [e.student_id]: { ...d, note: ev.target.value } })}
                          className="h-9 sm:w-64"
                        />
                      ) : null}
                    </div>
                  ) : null}
                </li>
              );
            })}
          </ul>
        )}
        {saveError ? <Callout tone="danger">{saveError}</Callout> : null}
        {session.can_edit ? (
          <div className="sticky bottom-0 -mx-1 flex flex-wrap items-center justify-between gap-2 border-t border-border bg-surface px-1 py-2">
            <span className="text-sm text-muted-foreground" aria-live="polite">
              {saving
                ? "Saving…"
                : changes.length
                  ? `${changes.length} unsaved change${changes.length > 1 ? "s" : ""}`
                  : savedAt
                    ? `Saved at ${savedAt.toLocaleTimeString()}`
                    : ""}
            </span>
            <div className="flex flex-wrap gap-2">
              {changes.length ? (
                <Button variant="ghost" onClick={() => setDraft({})}>
                  Discard changes
                </Button>
              ) : null}
              {closed ? (
                <ConfirmAction
                  label="Save corrections"
                  variant="primary"
                  size="md"
                  disabled={!changes.length}
                  title="Correct a closed register"
                  description={`${changes.length} mark(s) will change. The original marks stay in the history.`}
                  confirmLabel="Save corrections"
                  reason="required"
                  reasonHint="For example: “Arrived during first period, verified with the office.”"
                  onConfirm={(reason) => save(reason)}
                />
              ) : (
                <>
                  <Button loading={saving} disabled={!changes.length} onClick={() => void save().catch(() => undefined)}>
                    Save marks
                  </Button>
                  <ConfirmAction
                    label="Close register"
                    size="md"
                    disabled={changes.length > 0}
                    title="Close this register?"
                    description={`${session.counts.total - session.counts.marked} student(s) are unmarked. Students on approved leave are marked excused and the rest absent. You can still correct marks afterwards with a reason.`}
                    confirmLabel="Close register"
                    onConfirm={() =>
                      api.attendance.close(session.id).then((s) => {
                        setSession(s);
                        setShowQr(false);
                        onChanged?.();
                      })
                    }
                  />
                </>
              )}
            </div>
          </div>
        ) : null}
        {session.corrections.length ? (
          <section aria-label="Corrections">
            <h3 className="mb-2 text-sm font-semibold">Corrections</h3>
            <ul className="grid gap-1 text-sm">
              {session.corrections.map((c) => (
                <li key={c.id} className="text-muted-foreground">
                  <span className="font-medium text-foreground">{c.student_name}</span>: {c.from_status} → {c.to_status} — “{c.reason}” (
                  {c.corrected_by_name ?? "system"}, {formatDateTime(c.created_at)})
                </li>
              ))}
            </ul>
          </section>
        ) : null}
      </CardContent>
    </Card>
  );
}

function QrToggle({
  session,
  showing,
  onToggle,
  onRestarted,
}: {
  session: SessionDetail;
  showing: boolean;
  onToggle: (v: boolean) => void;
  onRestarted: (s: SessionDetail) => void;
}) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const active = session.mode === "qr" && session.qr_expires_at && new Date(session.qr_expires_at) > new Date();
  return (
    <>
      <Button
        size="sm"
        variant={showing ? "soft" : "secondary"}
        loading={busy}
        onClick={() => {
          if (showing) return onToggle(false);
          setError(null);
          if (active) return onToggle(true);
          setBusy(true);
          const start =
            session.mode === "qr"
              ? api.attendance.restartQr(session.id)
              : api.attendance.open({
                  section_id: session.section_id,
                  session_date: session.session_date,
                  period_id: session.period_id,
                  mode: "qr",
                });
          start
            .then((s) => {
              onRestarted(s);
              onToggle(true);
            })
            .catch((err: unknown) => setError(errorMessage(err)))
            .finally(() => setBusy(false));
        }}
      >
        <QrCode aria-hidden /> {showing ? "Hide QR code" : active ? "Show QR code" : "Start QR check-in"}
      </Button>
      {error ? <Callout tone="danger">{error}</Callout> : null}
    </>
  );
}

/**
 * Projects the rotating QR code. The code only proves "seen in class recently": each student
 * scans it from their own signed-in app, and the server checks they're on this register.
 */
function QrPanel({ sessionId }: { sessionId: string }) {
  const [svg, setSvg] = useState<string | null>(null);
  const [error, setError] = useState<unknown>(null);
  const [expired, setExpired] = useState(false);
  const [restarting, setRestarting] = useState(false);
  const [nonce, setNonce] = useState(0);

  useEffect(() => {
    let cancelled = false;
    let timer: ReturnType<typeof setTimeout> | undefined;
    const tick = () => {
      api.attendance
        .qrToken(sessionId)
        .then(async (t) => {
          if (cancelled) return;
          setSvg(await QRCode.toString(t.token, { type: "svg", margin: 1, errorCorrectionLevel: "M" }));
          setError(null);
          setExpired(false);
          timer = setTimeout(tick, Math.max(1, t.rotates_in) * 1000);
        })
        .catch((err: unknown) => {
          if (cancelled) return;
          if (err instanceof ApiError && err.code === "qr_expired") setExpired(true);
          else setError(err);
          timer = setTimeout(tick, 5000);
        });
    };
    tick();
    return () => {
      cancelled = true;
      if (timer) clearTimeout(timer);
    };
  }, [sessionId, nonce]);

  return (
    <div className="grid justify-items-center gap-3 rounded-xl border border-border bg-white p-6 text-center text-black">
      {expired ? (
        <>
          <p className="font-medium">The QR check-in window has ended.</p>
          <Button
            loading={restarting}
            onClick={() => {
              setRestarting(true);
              api.attendance
                .restartQr(sessionId)
                .then(() => setNonce((n) => n + 1))
                .catch(setError)
                .finally(() => setRestarting(false));
            }}
          >
            <RotateCcw aria-hidden /> Restart QR check-in
          </Button>
        </>
      ) : svg ? (
        // SVG generated locally by the qrcode library from a server token (no external markup).
        <div
          className="w-full max-w-[min(420px,70vh)] [&_svg]:h-auto [&_svg]:w-full"
          role="img"
          aria-label="Attendance QR code"
          dangerouslySetInnerHTML={{ __html: svg }}
        />
      ) : (
        <Spinner label="Preparing QR code" />
      )}
      <p className="max-w-sm text-sm">
        Students: open the SchoolOS app, tap <strong>Scan class QR</strong> and point your camera here. The code changes every few seconds;
        photos of it stop working.
      </p>
      {error ? <p className="text-sm text-red-700">{errorMessage(error)}</p> : null}
    </div>
  );
}
