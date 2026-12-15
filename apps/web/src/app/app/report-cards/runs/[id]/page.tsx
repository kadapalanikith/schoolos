"use client";

import type { ReportCardRow, RunDetail } from "@schoolos/types";
import { Button, Callout, Field, Textarea } from "@schoolos/ui";
import { Download } from "lucide-react";
import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import { useState } from "react";
import { ActionError, ResultBadge, RunBadge, pct, useAction, useUnsaved } from "@/components/academics/common";
import { ConfirmAction } from "@/components/ops/common";
import { PageHeader } from "@/components/workspace/page-header";
import { LoadError, LoadingRows, RequirePermission } from "@/components/workspace/states";
import { api } from "@/lib/api";
import { useSession } from "@/lib/session";
import { useAsync } from "@/lib/use-async";

export default function RunPage() {
  const { id } = useParams<{ id: string }>();
  const { can } = useSession();
  const router = useRouter();
  const loaded = useAsync(() => api.reportCards.run(id), [id]);
  const [changed, setChanged] = useState<RunDetail | null>(null);
  const d = changed ?? loaded.data;
  if (loaded.error) return <LoadError error={loaded.error} onRetry={loaded.reload} />;
  if (!d) return <LoadingRows />;
  const r = d.run;
  const manage = can("exams.manage");
  const step = (action: "send" | "publish" | "discard") => api.reportCards.step(id, action).then(setChanged);
  const missing = r.students - r.remarks_done;
  return (
    <RequirePermission permission={["exams.manage", "marks.enter"]}>
      <PageHeader
        title={`${r.title}: ${r.section_label}`}
        description={`${r.exams.join(", ")} · ${r.academic_year_name}${r.term_name ? ` · ${r.term_name}` : ""}${r.version > 1 ? ` · version ${r.version}` : ""}`}
        actions={
          <>
            <RunBadge status={r.status} />
            <Button asChild variant="secondary">
              <a href={api.reportCards.runPdfUrl(id)} download>
                <Download aria-hidden /> All cards (PDF)
              </a>
            </Button>
            {r.status === "draft" ? (
              <ConfirmAction
                label="Send for review"
                size="md"
                variant="primary"
                title="Send these cards for review?"
                description={
                  missing
                    ? `${missing} of ${r.students} cards have no remark. You can still send them.`
                    : "An administrator checks and publishes them."
                }
                confirmLabel="Send for review"
                onConfirm={() => step("send")}
              />
            ) : null}
            {r.status === "in_review" && manage ? (
              <ConfirmAction
                label="Return to teacher"
                size="md"
                reason="required"
                title="Return these cards?"
                confirmLabel="Return"
                onConfirm={(reason) => api.reportCards.returnRun(id, reason).then(setChanged)}
              />
            ) : null}
            {r.can_publish ? (
              <ConfirmAction
                label="Publish"
                size="md"
                variant="primary"
                title={`Publish ${r.students} report cards?`}
                description="Students and their parents can see and download them straight away. Published cards can't be edited; a correction makes a new version."
                confirmLabel="Publish report cards"
                onConfirm={() => step("publish")}
              />
            ) : null}
            {manage && (r.status === "draft" || r.status === "in_review") ? (
              <ConfirmAction
                label="Discard"
                size="md"
                danger
                title="Discard these cards?"
                description="Nothing was published. You can generate them again."
                confirmLabel="Discard"
                onConfirm={() => step("discard").then(() => router.replace("/app/report-cards"))}
              />
            ) : null}
            {manage && r.status === "published" ? (
              <ConfirmAction
                label="Make a corrected version"
                size="md"
                reason="required"
                title="Make a corrected version?"
                description="New cards are calculated from the results published now, with the remarks copied over. The current cards stay visible until you publish the new ones."
                confirmLabel="Make new version"
                onConfirm={(reason) =>
                  api.reportCards.revise(id, reason).then((x) => {
                    router.push(`/app/report-cards/runs/${x.run.id}`);
                  })
                }
              />
            ) : null}
          </>
        }
      />
      <div className="grid gap-4">
        {d.outdated && r.status !== "superseded" ? (
          <Callout tone="warning" title="The results have changed since these cards were made">
            {r.status === "published"
              ? "Make a corrected version so the cards match the published results."
              : "They can't be published like this. Discard them and generate them again."}
          </Callout>
        ) : null}
        {r.reason ? (
          <Callout tone="info" title={r.status === "draft" ? "Why these cards need attention" : "Reason for this version"}>
            {r.reason}
          </Callout>
        ) : null}
        <p className="text-sm text-muted-foreground">
          {r.remarks_done} of {r.students} cards have a teacher&apos;s remark.
        </p>
        <ul className="grid gap-3">
          {d.cards.map((c) => (
            <CardLine
              key={c.id}
              card={c}
              editable={r.can_remark}
              onSaved={(row) => {
                const cards = d.cards.map((x) => (x.id === row.id ? row : x));
                setChanged({ ...d, cards, run: { ...r, remarks_done: cards.filter((x) => x.teacher_remark).length } });
              }}
            />
          ))}
        </ul>
      </div>
    </RequirePermission>
  );
}

const wordsOf = (c: ReportCardRow) => ({
  teacher_remark: c.teacher_remark ?? "",
  achievements: c.achievements ?? "",
  improvements: c.improvements ?? "",
});

function CardLine({ card, editable, onSaved }: { card: ReportCardRow; editable: boolean; onSaved: (c: ReportCardRow) => void }) {
  const [form, setForm] = useState(wordsOf(card));
  const [open, setOpen] = useState(false);
  const { busy, error, run } = useAction();
  const dirty = JSON.stringify(form) !== JSON.stringify(wordsOf(card));
  useUnsaved(dirty);
  const field = (key: keyof typeof form, label: string) => (
    <Field label={label}>
      <Textarea rows={2} maxLength={600} value={form[key]} onChange={(e) => setForm({ ...form, [key]: e.target.value })} />
    </Field>
  );
  const save = () =>
    api.reportCards
      .remarks(card.id, {
        teacher_remark: form.teacher_remark.trim() || null,
        achievements: form.achievements.trim() || null,
        improvements: form.improvements.trim() || null,
        revision: card.revision,
      })
      .then((row) => {
        onSaved(row);
        setForm(wordsOf(row));
        setOpen(false);
      });
  return (
    <li className="grid gap-3 rounded-lg border border-border bg-surface p-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <p>
          <span className="mr-2 tabular-nums text-muted-foreground">{card.roll_number ?? "—"}</span>
          <Link className="font-semibold text-primary hover:underline" href={`/app/report-cards/${card.id}`}>
            {card.student_name}
          </Link>
        </p>
        <div className="flex flex-wrap items-center gap-3 text-sm tabular-nums">
          {pct(card.percent)} {card.grade ? <span className="font-semibold">{card.grade}</span> : null} <ResultBadge result={card.result} />
          {editable ? (
            <Button
              size="sm"
              variant="secondary"
              aria-expanded={open}
              aria-label={`${card.teacher_remark ? "Edit remarks" : "Add remarks"} for ${card.student_name}`}
              onClick={() => setOpen(!open)}
            >
              {card.teacher_remark ? "Edit remarks" : "Add remarks"}
            </Button>
          ) : null}
        </div>
      </div>
      {!open && card.teacher_remark ? <p className="text-sm">{card.teacher_remark}</p> : null}
      {!open && dirty ? <p className="text-sm text-warning">You have remarks here that aren&apos;t saved.</p> : null}
      {open && editable ? (
        <div className="grid gap-3">
          {field("teacher_remark", "Teacher's remark")}
          <div className="grid gap-3 sm:grid-cols-2">
            {field("achievements", "Achievements")}
            {field("improvements", "Areas for improvement")}
          </div>
          <ActionError error={error} />
          <Button size="sm" className="justify-self-start" disabled={!dirty} loading={!!busy} onClick={() => void run("save", save)}>
            Save remarks
          </Button>
        </div>
      ) : null}
    </li>
  );
}
