"use client";

import {
  type AccountRow,
  type AnnouncementDetail,
  type AnnouncementInput,
  type AnnouncementPriority,
  type AnnouncementRow,
  type AnnouncementStatus,
  type Audience,
  type AudienceRole,
  type AudienceScope,
  CHANNEL_LABEL,
  type Channel,
  DELIVERY_STATUS,
  PRIORITY,
  type Tone,
} from "@schoolos/types";
import { Badge, Button, Callout, Card, CardContent, CardHeader, CardTitle, EmptyState, Field, Input, Textarea } from "@schoolos/ui";
import { Megaphone } from "lucide-react";
import { useState } from "react";
import { ActionError, Cell, Row, Table, UploadFile, toInstant, toLocalInput, useAction, useUnsaved } from "@/components/academics/common";
import { StudentPicker, useDebounced } from "@/components/fees/common";
import { ConfirmAction, Select } from "@/components/ops/common";
import { LoadError, LoadingRows } from "@/components/workspace/states";
import { api } from "@/lib/api";
import { formatDateTime, roleLabel } from "@/lib/format";
import { useSession } from "@/lib/session";
import { useAsync } from "@/lib/use-async";
import { ATTACHMENT_LIMITS, Attachments, asAttachment } from "./common";

const STATUS: Record<AnnouncementStatus, [string, Tone]> = {
  draft: ["Draft", "outline"],
  scheduled: ["Scheduled", "info"],
  published: ["Published", "success"],
  cancelled: ["Cancelled", "neutral"],
  archived: ["Archived", "neutral"],
};
const EVENT: Record<string, string> = {
  created: "Written",
  edited: "Edited",
  scheduled: "Scheduled",
  unscheduled: "Taken off the schedule",
  published: "Published",
  cancelled: "Cancelled",
  archived: "Archived",
};

export function ManageAnnouncements() {
  const [open, setOpen] = useState<string | "new" | null>(null);
  const [edit, setEdit] = useState<AnnouncementDetail | null>(null);
  const [q, setQ] = useState("");
  const [status, setStatus] = useState<AnnouncementStatus | "">("");
  const [limit, setLimit] = useState(25);
  const term = useDebounced(q.trim());
  const { data, error, reload } = useAsync(
    () => api.announcements.list({ q: term, status: status || undefined, limit }),
    [term, status, limit],
  );
  if (open === "new" || edit) {
    return (
      <Editor
        key={edit?.summary.id ?? "new"}
        current={edit}
        onClose={(id) => {
          setEdit(null);
          setOpen(id ?? edit?.summary.id ?? null);
          reload();
        }}
      />
    );
  }
  if (open) {
    return (
      <Detail
        id={open}
        onEdit={setEdit}
        onBack={() => {
          setOpen(null);
          reload();
        }}
      />
    );
  }
  return (
    <div className="grid gap-4">
      <div className="flex flex-wrap items-end gap-3">
        <Field label="Search" className="min-w-48 flex-1">
          <Input type="search" placeholder="Title" value={q} onChange={(e) => setQ(e.target.value)} />
        </Field>
        <Field label="Status" className="min-w-40">
          <Select value={status} onChange={(v) => setStatus(v as AnnouncementStatus | "")}>
            <option value="">All</option>
            {Object.entries(STATUS).map(([k, [label]]) => (
              <option key={k} value={k}>
                {label}
              </option>
            ))}
          </Select>
        </Field>
        <Button onClick={() => setOpen("new")}>New announcement</Button>
      </div>
      {error ? <LoadError error={error} onRetry={reload} /> : null}
      {!data && !error ? <LoadingRows /> : null}
      {data?.length === 0 ? (
        <EmptyState
          icon={<Megaphone />}
          title="No announcements here"
          description="Write one for a class, a section or the whole school."
        />
      ) : null}
      {data?.length ? (
        <Table caption="Announcements" head={["Title", "For", "Status", "When", "Read", "Confirmed"]}>
          {data.map((a) => (
            <Row key={a.id}>
              <Cell>
                <button type="button" className="text-left font-medium hover:underline" onClick={() => setOpen(a.id)}>
                  {a.title}
                </button>
                {a.priority !== "normal" ? (
                  <span className="ml-2">
                    <Badge tone={PRIORITY[a.priority][1]}>{PRIORITY[a.priority][0]}</Badge>
                  </span>
                ) : null}
                <span className="block text-xs text-muted-foreground">{a.author_name}</span>
              </Cell>
              <Cell>{a.audience_label}</Cell>
              <Cell>
                <StatusOf a={a} />
              </Cell>
              <Cell className="whitespace-nowrap">{formatDateTime(a.published_at ?? a.publish_at ?? a.updated_at)}</Cell>
              <Cell className="tabular-nums">{a.published_at ? `${a.read} of ${a.recipients}` : "—"}</Cell>
              <Cell className="tabular-nums">{a.published_at && a.requires_ack ? `${a.acknowledged} of ${a.recipients}` : "—"}</Cell>
            </Row>
          ))}
        </Table>
      ) : null}
      {data && data.length === limit && limit < 100 ? (
        <Button variant="secondary" className="justify-self-center" onClick={() => setLimit(100)}>
          Show more
        </Button>
      ) : null}
    </div>
  );
}

const StatusOf = ({ a }: { a: AnnouncementRow }) =>
  a.status === "published" && a.expired ? (
    <Badge tone="neutral">Ended</Badge>
  ) : (
    <Badge tone={STATUS[a.status][1]}>{STATUS[a.status][0]}</Badge>
  );

function Detail({ id, onEdit, onBack }: { id: string; onEdit: (d: AnnouncementDetail) => void; onBack: () => void }) {
  const loaded = useAsync(() => api.announcements.get(id), [id]);
  const [changed, setChanged] = useState<AnnouncementDetail | null>(null);
  const [at, setAt] = useState("");
  const d = changed ?? loaded.data;
  const { busy, error, run } = useAction();
  const audience = d?.audience;
  const preview = useAsync(
    () => (audience && d?.can_manage ? api.announcements.preview(audience) : Promise.resolve(null)),
    [JSON.stringify(audience)],
  );
  if (loaded.error) return <LoadError error={loaded.error} onRetry={loaded.reload} />;
  if (!d) return <LoadingRows />;
  const a = d.summary;
  const waiting = a.status === "draft" || a.status === "scheduled";
  const reach = preview.data?.recipients;
  return (
    <div className="grid gap-6">
      <Button variant="ghost" size="sm" className="justify-self-start" onClick={onBack}>
        ← All announcements
      </Button>
      <Card>
        <CardHeader>
          <CardTitle className="flex flex-wrap items-center gap-2">
            {a.title} <StatusOf a={a} />
          </CardTitle>
          <p className="text-sm text-muted-foreground">
            For {a.audience_label}
            {a.publish_at && a.status === "scheduled" ? ` · goes out ${formatDateTime(a.publish_at)}` : ""}
            {a.expires_at ? ` · ends ${formatDateTime(a.expires_at)}` : ""}
            {d.channels.length ? ` · also by ${d.channels.map((c) => CHANNEL_LABEL[c]).join(", ")}` : ""}
          </p>
        </CardHeader>
        <CardContent className="grid gap-4">
          <p className="max-w-prose whitespace-pre-wrap break-words">{d.body}</p>
          <Attachments
            files={d.files}
            onRemove={
              waiting && d.can_manage ? (f) => void run("file", () => api.announcements.removeFile(a.id, f.id).then(setChanged)) : undefined
            }
          />
          {waiting && d.can_manage ? (
            <UploadFile limits={ATTACHMENT_LIMITS} onUpload={(f) => api.announcements.addFile(a.id, asAttachment(f)).then(setChanged)} />
          ) : null}
          <ActionError error={error} />
          {d.can_manage ? (
            <div className="flex flex-wrap items-end gap-2 border-t border-border pt-4">
              {waiting ? (
                <>
                  <ConfirmAction
                    label="Publish now"
                    title={`Publish “${a.title}”?`}
                    description={
                      reach === undefined
                        ? undefined
                        : `${reach} ${reach === 1 ? "person sees" : "people see"} it straight away. It can't be edited afterwards.`
                    }
                    confirmLabel="Publish"
                    variant="primary"
                    size="md"
                    onConfirm={() => api.announcements.publish(a.id).then(setChanged)}
                  />
                  <Button variant="secondary" onClick={() => onEdit(d)}>
                    Edit
                  </Button>
                </>
              ) : null}
              {a.status === "draft" ? (
                <form
                  className="flex flex-wrap items-end gap-2"
                  onSubmit={(e) => {
                    e.preventDefault();
                    void run("schedule", () => api.announcements.publish(a.id, toInstant(at)).then(setChanged));
                  }}
                >
                  <Field label="Or publish later, at">
                    <Input
                      type="datetime-local"
                      min={toLocalInput(new Date().toISOString())}
                      value={at}
                      onChange={(e) => setAt(e.target.value)}
                    />
                  </Field>
                  <Button type="submit" variant="secondary" disabled={!at} loading={busy === "schedule"}>
                    Schedule
                  </Button>
                </form>
              ) : null}
              {a.status === "scheduled" ? (
                <Button
                  variant="secondary"
                  loading={busy === "unschedule"}
                  onClick={() => void run("unschedule", () => api.announcements.unschedule(a.id).then(setChanged))}
                >
                  Back to draft
                </Button>
              ) : null}
              {waiting ? (
                <ConfirmAction
                  label="Cancel it"
                  title="Cancel this announcement?"
                  description="It won't be sent. It stays in the history."
                  confirmLabel="Cancel announcement"
                  reason="required"
                  variant="ghost"
                  size="md"
                  danger
                  onConfirm={(r) => api.announcements.end(a.id, "cancel", r).then(setChanged)}
                />
              ) : null}
              {a.status === "published" ? (
                <ConfirmAction
                  label="Archive"
                  title="Take this announcement down?"
                  description="Nobody sees it any more, nor its files. Who read it is kept."
                  confirmLabel="Archive"
                  reason="required"
                  danger
                  size="md"
                  onConfirm={(r) => api.announcements.end(a.id, "archive", r).then(setChanged)}
                />
              ) : null}
            </div>
          ) : null}
        </CardContent>
      </Card>
      {a.published_at ? <Reach d={d} /> : null}
      <Card>
        <CardHeader>
          <CardTitle>History</CardTitle>
        </CardHeader>
        <CardContent>
          <ol className="grid gap-2 text-sm">
            {d.history.map((h, i) => (
              <li key={i}>
                <span className="font-medium">{EVENT[h.event]}</span> · {formatDateTime(h.created_at)} · {h.actor_name ?? "automatically"}
                {h.reason ? `: ${h.reason}` : ""}
              </li>
            ))}
          </ol>
        </CardContent>
      </Card>
    </div>
  );
}

function Reach({ d }: { d: AnnouncementDetail }) {
  const { data, error, reload } = useAsync(() => api.announcements.recipients(d.summary.id), [d.summary.id]);
  const [only, setOnly] = useState(d.summary.requires_ack);
  const missing = data?.filter((r) => !(d.summary.requires_ack ? r.acknowledged_at : r.read_at));
  const shown = only ? missing : data;
  return (
    <Card>
      <CardHeader>
        <CardTitle>Who has seen it</CardTitle>
      </CardHeader>
      <CardContent className="grid gap-4 text-sm">
        <p>
          {d.summary.read} of {d.summary.recipients} read it{d.summary.requires_ack ? `, ${d.summary.acknowledged} confirmed it` : ""}.
          Everyone gets it in the app; messages outside the app are extra.
        </p>
        {d.deliveries.length ? (
          <p className="flex flex-wrap gap-2">
            {d.deliveries.map((c) => (
              <Badge key={`${c.channel}${c.status}`} tone={DELIVERY_STATUS[c.status][1]}>
                {CHANNEL_LABEL[c.channel]}: {c.count} {DELIVERY_STATUS[c.status][0].toLowerCase()}
              </Badge>
            ))}
          </p>
        ) : null}
        {error ? <LoadError error={error} onRetry={reload} /> : null}
        <label className="flex items-center gap-2">
          <input type="checkbox" className="size-4" checked={only} onChange={(e) => setOnly(e.target.checked)} />
          Only people who haven&apos;t {d.summary.requires_ack ? "confirmed" : "read"} it ({missing?.length ?? 0})
        </label>
        {shown?.length ? (
          <div className="max-h-96 overflow-y-auto">
            <Table caption="Recipients" head={["Name", "Role", "Read", "Confirmed"]}>
              {shown.map((r, i) => (
                <Row key={i}>
                  <Cell>{r.name}</Cell>
                  <Cell>{roleLabel(r.role)}</Cell>
                  <Cell>{r.read_at ? formatDateTime(r.read_at) : "Not yet"}</Cell>
                  <Cell>{r.acknowledged_at ? formatDateTime(r.acknowledged_at) : "—"}</Cell>
                </Row>
              ))}
            </Table>
          </div>
        ) : null}
      </CardContent>
    </Card>
  );
}

const ROLES: [AudienceRole, string][] = [
  ["parent", "Parents"],
  ["student", "Students"],
  ["teacher", "Teachers"],
  ["accountant", "Accountants"],
  ["school_admin", "Administrators"],
];

/** Writing: who it is for comes first, with the number of people it reaches. */
function Editor({ current, onClose }: { current: AnnouncementDetail | null; onClose: (id?: string) => void }) {
  const { can } = useSession();
  const admin = can("notices.manage");
  const a = current?.audience;
  const [f, setF] = useState({
    title: current?.summary.title ?? "",
    body: current?.body ?? "",
    priority: current?.summary.priority ?? ("normal" as AnnouncementPriority),
    ack: current?.summary.requires_ack ?? false,
    expires: toLocalInput(current?.summary.expires_at),
    roles: a?.roles ?? (["parent"] as AudienceRole[]),
    scope: a?.scope ?? ((admin ? "school" : "sections") as AudienceScope),
    ids: a?.ids ?? [],
    channels: current?.channels ?? ([] as Channel[]),
  });
  const [students, setStudents] = useState<AccountRow[]>([]);
  const [dirty, setDirty] = useState(false);
  useUnsaved(dirty);
  const set = (next: Partial<typeof f>) => {
    setDirty(true);
    setF({ ...f, ...next });
  };
  const places = useAsync(
    () =>
      admin
        ? api.fees
            .classes()
            .then((cs) => ({ classes: cs.map((c) => ({ id: c.id, label: c.name })), sections: cs.flatMap((c) => c.sections) }))
        : api.me.teaching().then((t) => ({ classes: [], sections: t.sections.map((s) => ({ id: s.section_id, label: s.label })) })),
    [admin],
  );
  const audience: Audience = { roles: f.roles, scope: f.scope, ids: f.scope === "school" ? [] : f.ids };
  const whole = f.roles.length > 0 && (f.scope === "school" || f.ids.length > 0);
  const preview = useAsync(() => (whole ? api.announcements.preview(audience) : Promise.resolve(null)), [JSON.stringify(audience)]);
  const { busy, error, run } = useAction();
  const toggle = <T extends string>(list: T[], item: T, on: boolean) => (on ? [...list, item] : list.filter((x) => x !== item));
  const options = f.scope === "classes" ? places.data?.classes : f.scope === "sections" ? places.data?.sections : undefined;
  const save = () => {
    const body: AnnouncementInput = {
      title: f.title.trim(),
      body: f.body.trim(),
      priority: f.priority,
      requires_ack: f.ack,
      audience,
      channels: f.channels,
      expires_at: f.expires ? toInstant(f.expires) : null,
    };
    void run("save", () =>
      (current ? api.announcements.update(current.summary.id, body) : api.announcements.create(body)).then((d) => {
        setDirty(false);
        onClose(d.summary.id);
      }),
    );
  };
  return (
    <form
      className="grid max-w-3xl gap-6"
      onSubmit={(e) => {
        e.preventDefault();
        save();
      }}
    >
      <Card>
        <CardHeader>
          <CardTitle>Who it is for</CardTitle>
        </CardHeader>
        <CardContent className="grid gap-4">
          <fieldset className="flex flex-wrap gap-x-5 gap-y-2">
            <legend className="mb-2 text-sm font-medium">People</legend>
            {ROLES.filter(([r]) => admin || r === "parent" || r === "student").map(([r, label]) => (
              <label key={r} className="flex items-center gap-2 text-sm">
                <input
                  type="checkbox"
                  className="size-4"
                  checked={f.roles.includes(r)}
                  onChange={(e) => set({ roles: toggle(f.roles, r, e.target.checked) })}
                />
                {label}
              </label>
            ))}
          </fieldset>
          <Field label="Where" className="max-w-xs">
            <Select value={f.scope} disabled={!admin} onChange={(v) => set({ scope: v as AudienceScope, ids: [] })}>
              <option value="school">The whole school</option>
              <option value="classes">Classes</option>
              <option value="sections">Sections</option>
              <option value="students">Around particular students</option>
            </Select>
          </Field>
          {options ? (
            <fieldset className="flex flex-wrap gap-x-5 gap-y-2">
              <legend className="mb-2 text-sm font-medium">{f.scope === "classes" ? "Classes" : "Sections"}</legend>
              {options.length === 0 ? <p className="text-sm text-muted-foreground">You have no sections this year.</p> : null}
              {options.map((o) => (
                <label key={o.id} className="flex items-center gap-2 text-sm">
                  <input
                    type="checkbox"
                    className="size-4"
                    checked={f.ids.includes(o.id)}
                    onChange={(e) => set({ ids: toggle(f.ids, o.id, e.target.checked) })}
                  />
                  {o.label}
                </label>
              ))}
            </fieldset>
          ) : null}
          {f.scope === "students" ? (
            <div className="grid gap-2">
              {f.ids.map((i) => (
                <span key={i} className="flex items-center gap-2 text-sm">
                  {students.find((s) => s.student_id === i)?.student_name ?? "A student chosen earlier"}
                  <Button type="button" size="sm" variant="ghost" onClick={() => set({ ids: f.ids.filter((x) => x !== i) })}>
                    Remove
                  </Button>
                </span>
              ))}
              <StudentPicker
                key={f.ids.length}
                label="Add a student"
                value={null}
                onChange={(s) => {
                  if (!s || f.ids.includes(s.student_id)) return;
                  setStudents([...students, s]);
                  set({ ids: [...f.ids, s.student_id] });
                }}
              />
            </div>
          ) : null}
          <p className="text-sm" aria-live="polite">
            {preview.data
              ? `${preview.data.recipients} ${preview.data.recipients === 1 ? "person" : "people"} now: ${
                  Object.entries(preview.data.by_role)
                    .map(([r, n]) => `${n} ${roleLabel(r).toLowerCase()}${n === 1 ? "" : "s"}`)
                    .join(", ") || "nobody yet"
                }. Parents are counted only with a verified link to a child.`
              : "Choose who it is for."}
          </p>
        </CardContent>
      </Card>
      <Card>
        <CardHeader>
          <CardTitle>Message</CardTitle>
        </CardHeader>
        <CardContent className="grid gap-4">
          <Field label="Title" required>
            <Input maxLength={160} value={f.title} onChange={(e) => set({ title: e.target.value })} />
          </Field>
          <Field label="Text" required>
            <Textarea rows={8} maxLength={10_000} value={f.body} onChange={(e) => set({ body: e.target.value })} />
          </Field>
          <div className="grid gap-4 sm:grid-cols-2">
            <Field label="Importance">
              <Select value={f.priority} onChange={(v) => set({ priority: v as AnnouncementPriority })}>
                {Object.entries(PRIORITY).map(([k, [label]]) => (
                  <option key={k} value={k}>
                    {label}
                  </option>
                ))}
              </Select>
            </Field>
            <Field label="Ends" hint="Nobody sees it afterwards. Optional.">
              <Input type="datetime-local" value={f.expires} onChange={(e) => set({ expires: e.target.value })} />
            </Field>
          </div>
          <label className="flex items-center gap-2 text-sm">
            <input type="checkbox" className="size-4" checked={f.ack} onChange={(e) => set({ ack: e.target.checked })} />
            Ask everyone to confirm that they read it
          </label>
          <fieldset className="flex flex-wrap gap-x-5 gap-y-2">
            <legend className="mb-1 text-sm font-medium">Also tell them outside the app</legend>
            {(Object.keys(CHANNEL_LABEL) as Channel[]).map((c) => (
              <label key={c} className="flex items-center gap-2 text-sm">
                <input
                  type="checkbox"
                  className="size-4"
                  checked={f.channels.includes(c)}
                  onChange={(e) => set({ channels: toggle(f.channels, c, e.target.checked) })}
                />
                {CHANNEL_LABEL[c]}
              </label>
            ))}
          </fieldset>
          {f.channels.length ? (
            <Callout tone="info">
              These messages only say that there is an announcement and ask people to sign in. They go to verified addresses of people who
              allow them, on channels your school has switched on.
            </Callout>
          ) : null}
        </CardContent>
      </Card>
      <ActionError error={error} />
      <div className="flex justify-end gap-2">
        <Button type="button" variant="ghost" onClick={() => onClose()}>
          Cancel
        </Button>
        <Button type="submit" loading={!!busy} disabled={!whole || f.title.trim().length < 2 || !f.body.trim()}>
          {current ? "Save changes" : "Save draft"}
        </Button>
      </div>
    </form>
  );
}
