"use client";

import { type AttachmentInput, type ConversationDetail, type ConversationTopic, TOPIC_LABEL } from "@schoolos/types";
import { Badge, Button, Callout, EmptyState, Field, Input, Textarea, cn } from "@schoolos/ui";
import { MessageSquare, Paperclip } from "lucide-react";
import { useRouter, useSearchParams } from "next/navigation";
import { Suspense, useEffect, useRef, useState } from "react";
import { ActionError, UploadFile, useAction } from "@/components/academics/common";
import { ATTACHMENT_LIMITS, Attachments, asAttachment } from "@/components/communication/common";
import { useDebounced } from "@/components/fees/common";
import { ConfirmAction, Select } from "@/components/ops/common";
import { PageHeader } from "@/components/workspace/page-header";
import { LoadError, LoadingRows, RequirePermission } from "@/components/workspace/states";
import { api } from "@/lib/api";
import { formatDateTime, roleLabel } from "@/lib/format";
import { useSession } from "@/lib/session";
import { useAsync } from "@/lib/use-async";

export default function MessagesPage() {
  return (
    <RequirePermission permission={["messages.oversee", "messages.assigned_classes", "messages.linked_children"]}>
      <Suspense fallback={<LoadingRows />}>
        <Messages />
      </Suspense>
    </RequirePermission>
  );
}

function Messages() {
  const { can } = useSession();
  const params = useSearchParams();
  const router = useRouter();
  const id = params.get("id");
  const composing = params.has("new");
  const parent = can("messages.linked_children");
  const office = can("messages.oversee");
  const [q, setQ] = useState("");
  const term = useDebounced(q.trim());
  const [show, setShow] = useState("open");
  const [limit, setLimit] = useState(50);
  const list = useAsync(
    () =>
      api.conversations.list({
        q: term,
        limit,
        status: show === "closed" ? "closed" : show === "all" ? undefined : "open",
        escalated: show === "escalated",
      }),
    [term, show, limit],
  );
  return (
    <>
      <PageHeader
        title="Messages"
        description={
          parent
            ? "Write to the school office or to your child's teachers."
            : office
              ? "Questions from parents. Opening a conversation between a parent and a teacher is recorded in the audit log."
              : "Conversations with the verified parents of students you teach."
        }
        actions={<Button onClick={() => router.push("/app/messages?new=1")}>New message</Button>}
      />
      <div className="grid gap-6 lg:grid-cols-[22rem_1fr]">
        <section aria-label="Conversations" className={cn("content-start gap-3 lg:grid", id || composing ? "hidden" : "grid")}>
          <div className="flex gap-2">
            <Field label="Search" className="flex-1">
              <Input type="search" placeholder="Student or subject" value={q} onChange={(e) => setQ(e.target.value)} />
            </Field>
            <Field label="Show">
              <Select value={show} onChange={setShow}>
                <option value="open">Open</option>
                {office ? <option value="escalated">For the office</option> : null}
                <option value="closed">Closed</option>
                <option value="all">All</option>
              </Select>
            </Field>
          </div>
          {list.error ? <LoadError error={list.error} onRetry={list.reload} /> : null}
          {!list.data && !list.error ? <LoadingRows /> : null}
          {list.data?.length === 0 ? (
            <EmptyState
              icon={<MessageSquare />}
              title="No conversations"
              description={show === "open" ? "Nothing is open." : "Nothing matches."}
            />
          ) : null}
          <ul className="grid gap-2">
            {list.data?.map((c) => (
              <li key={c.id}>
                <button
                  type="button"
                  aria-current={c.id === id ? "true" : undefined}
                  onClick={() => router.push(`/app/messages?id=${c.id}`)}
                  className={cn(
                    "w-full rounded-lg border bg-surface p-3 text-left text-sm hover:border-border-strong focus-visible:outline-2 focus-visible:outline-ring",
                    c.id === id ? "border-primary" : "border-border",
                  )}
                >
                  <span className="flex items-center justify-between gap-2">
                    <span className={cn("truncate", c.unread ? "font-bold" : "font-medium")}>{c.subject}</span>
                    {c.unread ? <Badge tone="primary">New</Badge> : null}
                  </span>
                  <span className="block truncate text-muted-foreground">
                    {c.student_name}
                    {c.section_label ? `, ${c.section_label}` : ""} · {parent ? (c.teacher_name ?? "School office") : c.guardian_name}
                  </span>
                  <span className="mt-1 flex flex-wrap items-center gap-2 text-xs text-muted-foreground">
                    {formatDateTime(c.last_message_at)}
                    {c.escalated ? <Badge tone="warning">With the office</Badge> : null}
                    {c.status === "closed" ? <Badge tone="neutral">Closed</Badge> : null}
                  </span>
                </button>
              </li>
            ))}
          </ul>
          {list.data?.length === limit && limit < 100 ? (
            <Button variant="secondary" size="sm" onClick={() => setLimit(100)}>
              Show more
            </Button>
          ) : null}
        </section>
        <section aria-label="Conversation" className={cn(!id && !composing && "hidden lg:block")}>
          {id || composing ? (
            <Button variant="ghost" size="sm" className="mb-3 lg:hidden" onClick={() => router.push("/app/messages")}>
              ← All conversations
            </Button>
          ) : null}
          {composing ? (
            <Compose
              student={params.get("student")}
              topic={params.get("new") ?? ""}
              onSent={(c) => {
                list.reload();
                router.replace(`/app/messages?id=${c.conversation.id}`);
              }}
            />
          ) : id ? (
            <Thread key={id} id={id} onChanged={list.reload} />
          ) : (
            <p className="rounded-xl border border-dashed border-border p-10 text-center text-sm text-muted-foreground">
              Choose a conversation.
            </p>
          )}
        </section>
      </div>
    </>
  );
}

function Thread({ id, onChanged }: { id: string; onChanged: () => void }) {
  const loaded = useAsync(() => api.conversations.get(id), [id]);
  const [changed, setChanged] = useState<ConversationDetail | null>(null);
  const d = changed ?? loaded.data;
  const [text, setText] = useState("");
  const [files, setFiles] = useState<AttachmentInput[]>([]);
  const { busy, error, run } = useAction();
  const end = useRef<HTMLDivElement>(null);
  const count = d?.messages.length;
  const onChangedRef = useRef(onChanged);
  onChangedRef.current = onChanged;
  useEffect(() => {
    if (!count) return;
    end.current?.scrollIntoView({ block: "nearest" });
    onChangedRef.current(); // it is read now
  }, [count]);
  // New replies appear without reloading the page, while it is in view and nothing is being sent.
  useEffect(() => {
    const t = setInterval(() => {
      if (document.visibilityState === "visible")
        void api.conversations
          .get(id)
          .then(setChanged)
          .catch(() => undefined);
    }, 30_000);
    return () => clearInterval(t);
  }, [id]);
  if (loaded.error) return <LoadError error={loaded.error} onRetry={loaded.reload} />;
  if (!d) return <LoadingRows />;
  const c = d.conversation;
  const update = (next: ConversationDetail) => {
    setChanged(next);
    onChanged();
  };
  return (
    <div className="grid gap-4 rounded-xl border border-border bg-surface p-5">
      <header className="flex flex-wrap items-start justify-between gap-3 border-b border-border pb-4">
        <div>
          <h2 className="font-display text-lg font-semibold">{c.subject}</h2>
          <p className="text-sm text-muted-foreground">
            About {c.student_name}
            {c.section_label ? `, ${c.section_label}` : ""} · {TOPIC_LABEL[c.topic]} · {c.guardian_name} and{" "}
            {c.teacher_name ?? "the school office"}
            {c.escalated && c.teacher_name ? " and the school office" : ""}
          </p>
        </div>
        <div className="flex flex-wrap gap-2">
          {d.can_escalate ? (
            <ConfirmAction
              label="Ask the office to join"
              title="Bring in the school office?"
              description="Administrators can then read this conversation and answer in it."
              confirmLabel="Ask the office"
              reason="required"
              onConfirm={(r) => api.conversations.end(id, "escalate", r).then(update)}
            />
          ) : null}
          {d.can_close ? (
            <ConfirmAction
              label="Close"
              title="Close this conversation?"
              description="Nobody can write in it any more. It stays readable."
              confirmLabel="Close conversation"
              reason="required"
              variant="ghost"
              onConfirm={(r) => api.conversations.end(id, "close", r).then(update)}
            />
          ) : null}
        </div>
      </header>
      <div
        className="max-h-[55dvh] overflow-y-auto rounded-lg focus-visible:outline-2 focus-visible:outline-ring"
        role="region"
        aria-label="Messages"
        tabIndex={0}
      >
        <ol className="grid gap-3">
          {d.messages.map((m) =>
            m.kind === "event" ? (
              <li key={m.id} className="text-center text-xs text-muted-foreground">
                {m.sender_name}: {m.body} · {formatDateTime(m.created_at)}
              </li>
            ) : (
              <li
                key={m.id}
                className={cn(
                  "max-w-[85%] rounded-xl p-3 text-sm",
                  m.mine ? "justify-self-end bg-primary-soft text-primary-soft-foreground" : "bg-surface-sunken",
                )}
              >
                <p className="mb-1 text-xs font-semibold">
                  {m.mine ? "You" : m.sender_name} <span className="font-normal">({roleLabel(m.sender_role)})</span>
                </p>
                <p className="whitespace-pre-wrap break-words">{m.body}</p>
                {m.files.length ? (
                  <div className="mt-2">
                    <Attachments files={m.files} />
                  </div>
                ) : null}
                <p className="mt-1 text-xs opacity-80">{formatDateTime(m.created_at)}</p>
              </li>
            ),
          )}
        </ol>
        <div ref={end} />
      </div>
      {d.can_write ? (
        <form
          className="grid gap-3 border-t border-border pt-4"
          onSubmit={(e) => {
            e.preventDefault();
            void run("send", () =>
              api.conversations.send(id, { body: text.trim(), files }).then((next) => {
                setText("");
                setFiles([]);
                update(next);
              }),
            );
          }}
        >
          <Field label="Your message">
            <Textarea rows={3} maxLength={4000} value={text} onChange={(e) => setText(e.target.value)} />
          </Field>
          {files.map((f, i) => (
            <p key={i} className="flex items-center gap-2 text-sm">
              <Paperclip className="size-4" aria-hidden /> {f.file_name}
              <Button type="button" size="sm" variant="ghost" onClick={() => setFiles(files.filter((_, k) => k !== i))}>
                Remove
              </Button>
            </p>
          ))}
          <div className="flex flex-wrap items-start justify-between gap-3">
            <UploadFile
              limits={ATTACHMENT_LIMITS}
              disabled={files.length >= 3}
              onUpload={(f) => {
                setFiles([...files, asAttachment(f)]);
                return Promise.resolve();
              }}
            />
            <Button type="submit" loading={!!busy} disabled={!text.trim()}>
              Send
            </Button>
          </div>
          <ActionError error={error} />
        </form>
      ) : d.blocked_reason ? (
        <Callout tone="info">{d.blocked_reason}</Callout>
      ) : null}
    </div>
  );
}

function Compose({ student, topic, onSent }: { student: string | null; topic: string; onSent: (c: ConversationDetail) => void }) {
  const { can } = useSession();
  const parent = can("messages.linked_children");
  const office = can("messages.oversee");
  const [q, setQ] = useState("");
  const term = useDebounced(q.trim());
  const people = useAsync(() => api.conversations.contacts(term), [term]);
  const [f, setF] = useState({
    student: student ?? "",
    to: "",
    topic: (topic in TOPIC_LABEL ? topic : "academic") as ConversationTopic,
    subject: "",
    body: "",
  });
  const { busy, error, run } = useAction();
  const about = people.data?.find((s) => s.student_id === f.student) ?? (parent ? people.data?.[0] : undefined);
  // The office has no member id, so contacts are chosen by position.
  const contact = about?.contacts[Number(f.to || 0)];
  return (
    <form
      className="grid gap-4 rounded-xl border border-border bg-surface p-5"
      onSubmit={(e) => {
        e.preventDefault();
        if (!about || !contact) return;
        void run("send", () =>
          api.conversations
            .start({
              student_id: about.student_id,
              teacher_membership_id: parent ? contact.membership_id : null,
              guardian_membership_id: parent ? null : contact.membership_id,
              topic: f.topic,
              subject: f.subject.trim(),
              body: f.body.trim(),
            })
            .then(onSent),
        );
      }}
    >
      <h2 className="font-display text-lg font-semibold">New message</h2>
      {people.error ? <LoadError error={people.error} onRetry={people.reload} /> : null}
      {parent ? null : (
        <Field label="Find the student" hint={office ? "Type at least two letters of the name." : undefined}>
          <Input value={q} onChange={(e) => setQ(e.target.value)} />
        </Field>
      )}
      {people.data?.length === 0 ? (
        <p className="text-sm text-muted-foreground">
          {parent ? "No child is linked to you yet." : office && term.length < 2 ? "" : "No student with a verified parent matches."}
        </p>
      ) : null}
      <div className="grid gap-4 sm:grid-cols-2">
        <Field label={parent ? "About" : "Student"} required>
          <Select value={about?.student_id ?? ""} onChange={(v) => setF({ ...f, student: v, to: "" })}>
            {parent ? null : <option value="">Choose…</option>}
            {people.data?.map((s) => (
              <option key={s.student_id} value={s.student_id}>
                {s.student_name}
                {s.section_label ? ` (${s.section_label})` : ""}
              </option>
            ))}
          </Select>
        </Field>
        <Field label="To" required>
          <Select value={f.to || "0"} disabled={!about} onChange={(v) => setF({ ...f, to: v })}>
            {about?.contacts.map((c, i) => (
              <option key={i} value={i}>
                {c.name} ({c.detail})
              </option>
            ))}
          </Select>
        </Field>
        <Field label="Topic">
          <Select value={f.topic} onChange={(v) => setF({ ...f, topic: v as ConversationTopic })}>
            {Object.entries(TOPIC_LABEL).map(([k, label]) => (
              <option key={k} value={k}>
                {label}
              </option>
            ))}
          </Select>
        </Field>
        <Field label="Subject" required>
          <Input maxLength={160} value={f.subject} onChange={(e) => setF({ ...f, subject: e.target.value })} />
        </Field>
      </div>
      <Field label="Message" required>
        <Textarea rows={5} maxLength={4000} value={f.body} onChange={(e) => setF({ ...f, body: e.target.value })} />
      </Field>
      <ActionError error={error} />
      <Button
        type="submit"
        className="justify-self-end"
        loading={!!busy}
        disabled={!contact || f.subject.trim().length < 2 || !f.body.trim()}
      >
        Send
      </Button>
    </form>
  );
}
