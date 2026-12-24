"use client";

import type { JobsHealth, NotificationOut } from "@schoolos/types";
import { Badge, Button, Callout, Card, CardContent, CardHeader, CardTitle, EmptyState } from "@schoolos/ui";
import { Bell } from "lucide-react";
import Link from "next/link";
import { useState } from "react";
import { ActionError, useAction } from "@/components/academics/common";
import { PageHeader } from "@/components/workspace/page-header";
import { LoadError, LoadingRows, RequirePermission } from "@/components/workspace/states";
import { api } from "@/lib/api";
import { formatDateTime } from "@/lib/format";
import { announceRead } from "@/lib/notices";
import { useSession } from "@/lib/session";
import { useAsync } from "@/lib/use-async";

export default function NoticesPage() {
  const { can } = useSession();
  const { data, error, loading, reload } = useAsync(() => api.notices.list({ limit: 50 }), []);
  const [older, setOlder] = useState<NotificationOut[]>([]);
  const [ended, setEnded] = useState(false);
  const items = data ? [...data.items, ...older] : [];
  const { busy, error: failed, run } = useAction();
  const changed = () => {
    announceRead();
    reload();
  };
  return (
    <RequirePermission permission="notices.read">
      <PageHeader
        title="Notifications"
        description="Everything new for you in one place. Kept for 180 days. Choose emails and messages under Account & security."
        actions={
          data?.unread ? (
            <Button variant="secondary" loading={busy === "all"} onClick={() => void run("all", () => api.notices.readAll().then(changed))}>
              Mark all as read
            </Button>
          ) : null
        }
      />
      <div className="grid gap-6">
        {error ? <LoadError error={error} onRetry={reload} /> : null}
        <ActionError error={failed} />
        {loading && !data ? <LoadingRows /> : null}
        {data?.items.length === 0 ? (
          <EmptyState icon={<Bell />} title="No notices" description="You'll be told here when something new is published." />
        ) : null}
        <ul className="grid gap-2">
          {items.map((n) => (
            <li key={n.id} className="flex flex-wrap items-start justify-between gap-3 rounded-lg border border-border bg-surface p-4">
              <div className="min-w-0">
                <p className="flex flex-wrap items-center gap-2 font-semibold">
                  {n.title} {n.read ? null : <Badge tone="primary">New</Badge>}
                </p>
                <p className="text-sm">{n.body}</p>
                <p className="text-xs text-muted-foreground">{formatDateTime(n.created_at)}</p>
              </div>
              <div className="flex gap-2">
                {n.link ? (
                  <Button asChild size="sm" variant="secondary">
                    <Link
                      href={n.link}
                      aria-label={`Open: ${n.title}`}
                      onClick={() => {
                        if (!n.read)
                          void api.notices
                            .read(n.id)
                            .then(announceRead)
                            .catch(() => undefined);
                      }}
                    >
                      Open
                    </Link>
                  </Button>
                ) : null}
                {!n.read ? (
                  <Button
                    size="sm"
                    variant="ghost"
                    aria-label={`Mark as read: ${n.title}`}
                    onClick={() => void run(n.id, () => api.notices.read(n.id).then(changed))}
                  >
                    Mark as read
                  </Button>
                ) : null}
              </div>
            </li>
          ))}
        </ul>
        {data && items.length >= 50 && !ended ? (
          <Button
            variant="secondary"
            className="justify-self-center"
            loading={busy === "older"}
            onClick={() =>
              void run("older", () =>
                api.notices.list({ limit: 50, before: items[items.length - 1]?.created_at }).then((more) => {
                  setOlder([...older, ...more.items]);
                  setEnded(more.items.length < 50);
                }),
              )
            }
          >
            Show older
          </Button>
        ) : null}
        {can("school.settings.manage") ? <Delivery /> : null}
      </div>
    </RequirePermission>
  );
}

/** Whether notices are going out: waiting, failed, and whether the worker is running at all. */
function Delivery() {
  const loaded = useAsync(() => api.notices.jobs(), []);
  const [changed, setChanged] = useState<JobsHealth | null>(null);
  const { busy, error, run } = useAction();
  const h = changed ?? loaded.data;
  if (loaded.error) return <LoadError error={loaded.error} onRetry={loaded.reload} />;
  if (!h) return null;
  return (
    <Card>
      <CardHeader>
        <CardTitle>Sending notices</CardTitle>
      </CardHeader>
      <CardContent className="grid gap-3 text-sm">
        {h.overdue_minutes >= 10 ? (
          <Callout tone="warning" title="Notices are not being sent">
            The oldest has waited {h.overdue_minutes} minutes. The SchoolOS background worker may not be running. Ask whoever runs your
            server to start it.
          </Callout>
        ) : (
          <p>
            {h.waiting ? `${h.waiting} being sent now.` : "Everything due has been sent."}
            {h.scheduled ? ` ${h.scheduled} scheduled for later.` : ""}
          </p>
        )}
        <p className="text-muted-foreground">
          {h.worker_seen_at
            ? `The background worker was last active ${formatDateTime(h.worker_seen_at)}.`
            : "The background worker hasn't been seen yet."}
        </p>
        {h.failed ? <p className="font-medium text-danger">{h.failed} could not be sent after several tries.</p> : null}
        <ActionError error={error} />
        <ul className="grid gap-2">
          {h.problems.map((j) => (
            <li key={j.id} className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-border p-3">
              <span>
                {j.kind.replace(/[._]/g, " ")} · {j.attempts} tries · {j.last_error ?? "no error recorded"}
              </span>
              {j.status === "failed" ? (
                <Button
                  size="sm"
                  variant="secondary"
                  loading={busy === j.id}
                  onClick={() => void run(j.id, () => api.notices.retryJob(j.id).then(setChanged))}
                >
                  Try again
                </Button>
              ) : null}
            </li>
          ))}
        </ul>
      </CardContent>
    </Card>
  );
}
