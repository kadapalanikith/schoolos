"use client";

import { type MyAnnouncement, PRIORITY } from "@schoolos/types";
import { Badge, Button, Callout, EmptyState, Segmented } from "@schoolos/ui";
import { Check, Megaphone } from "lucide-react";
import { useRouter, useSearchParams } from "next/navigation";
import { Suspense, useEffect, useRef, useState } from "react";
import { ActionError, useAction } from "@/components/academics/common";
import { Attachments } from "@/components/communication/common";
import { ManageAnnouncements } from "@/components/communication/manage";
import { PageHeader } from "@/components/workspace/page-header";
import { LoadError, LoadingRows, RequirePermission } from "@/components/workspace/states";
import { api } from "@/lib/api";
import { formatDateTime } from "@/lib/format";
import { useSession } from "@/lib/session";
import { useAsync } from "@/lib/use-async";

export default function AnnouncementsPage() {
  return (
    <RequirePermission permission="notices.read">
      <Suspense fallback={<LoadingRows />}>
        <Announcements />
      </Suspense>
    </RequirePermission>
  );
}

function Announcements() {
  const { can } = useSession();
  const params = useSearchParams();
  const router = useRouter();
  const author = can("notices.publish");
  const view =
    author && (params.get("view") ?? (can("notices.manage") && !params.get("id") ? "manage" : "mine")) === "manage" ? "manage" : "mine";
  return (
    <>
      <PageHeader
        title="Announcements"
        description={
          view === "manage" ? "Write to the people you choose, now or later, and see who has read it." : "From your school, for you."
        }
      />
      {author ? (
        <Segmented
          aria-label="Which announcements"
          className="mb-6"
          value={view}
          onValueChange={(v) => router.replace(`/app/announcements?view=${v}`)}
          options={[
            { value: "mine", label: "For me" },
            { value: "manage", label: can("notices.manage") ? "All announcements" : "Sent by me" },
          ]}
        />
      ) : null}
      {view === "manage" ? <ManageAnnouncements /> : <Mine open={params.get("id")} />}
    </>
  );
}

function Mine({ open }: { open: string | null }) {
  const { data, error, reload } = useAsync(() => api.announcements.mine(), []);
  if (error) return <LoadError error={error} onRetry={reload} />;
  if (!data) return <LoadingRows />;
  return (
    <div className="grid gap-4">
      {open && !data.some((a) => a.id === open) ? (
        <Callout tone="info">That announcement has ended or is no longer available to you.</Callout>
      ) : null}
      {data.length === 0 ? (
        <EmptyState icon={<Megaphone />} title="No announcements" description="New announcements from your school appear here." />
      ) : null}
      {data.map((a) => (
        <Item key={a.id} a={a} opened={a.id === open} onChanged={reload} />
      ))}
    </div>
  );
}

function Item({ a, opened, onChanged }: { a: MyAnnouncement; opened: boolean; onChanged: () => void }) {
  const ref = useRef<HTMLElement>(null);
  const [read, setRead] = useState(a.read);
  const { busy, error, run } = useAction();
  useEffect(() => {
    if (opened) ref.current?.scrollIntoView({ block: "start" });
  }, [opened]);
  // It counts as read once its text has been on the screen, not just because the page was opened.
  useEffect(() => {
    const el = ref.current;
    if (read || !el) return;
    let timer: ReturnType<typeof setTimeout> | undefined;
    const seen = new IntersectionObserver(([entry]) => {
      clearTimeout(timer);
      if (entry?.isIntersecting) {
        timer = setTimeout(() => {
          setRead(true);
          void api.announcements.read(a.id).catch(() => setRead(false));
        }, 1500);
      }
    });
    seen.observe(el);
    return () => {
      clearTimeout(timer);
      seen.disconnect();
    };
  }, [a.id, read]);
  return (
    <article ref={ref} className="scroll-mt-20 rounded-xl border border-border bg-surface p-5" aria-label={a.title}>
      <div className="flex flex-wrap items-center gap-2">
        <h2 className="font-display text-lg font-semibold">{a.title}</h2>
        {a.priority !== "normal" ? <Badge tone={PRIORITY[a.priority][1]}>{PRIORITY[a.priority][0]}</Badge> : null}
        {a.read ? null : <Badge tone="primary">New</Badge>}
      </div>
      <p className="text-sm text-muted-foreground">
        {a.author_name ?? "Your school"} · {formatDateTime(a.published_at)}
      </p>
      <p className="my-3 max-w-prose whitespace-pre-wrap break-words">{a.body}</p>
      <Attachments files={a.files} />
      {a.requires_ack ? (
        a.acknowledged ? (
          <p className="mt-3 flex items-center gap-1.5 text-sm font-medium text-success">
            <Check className="size-4" aria-hidden /> You confirmed that you have read this
          </p>
        ) : (
          <div className="mt-3 grid gap-2">
            <ActionError error={error} />
            <Button
              className="justify-self-start"
              loading={!!busy}
              onClick={() => void run("ack", () => api.announcements.acknowledge(a.id).then(onChanged))}
            >
              I have read this
            </Button>
          </div>
        )
      ) : null}
    </article>
  );
}
