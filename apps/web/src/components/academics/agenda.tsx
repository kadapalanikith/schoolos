"use client";

import type { AgendaItem, AgendaKind } from "@schoolos/types";
import { Badge, type BadgeProps, Button, Card, CardContent, CardHeader, CardTitle } from "@schoolos/ui";
import Link from "next/link";
import { formatRange, hhmm } from "@/components/ops/common";
import { LoadError, LoadingRows } from "@/components/workspace/states";
import { api } from "@/lib/api";
import { useAsync } from "@/lib/use-async";

const KIND: Record<AgendaKind, [string, BadgeProps["tone"]]> = {
  assignment: ["Assignment due", "primary"],
  exam: ["Exam", "info"],
  invigilation: ["You supervise", "info"],
  holiday: ["School closed", "warning"],
  vacation: ["School closed", "warning"],
  event: ["Event", "neutral"],
};

/**
 * The school calendar and the viewer's own academic dates in one list. Guardians pass a child.
 * `academicOnly` leaves out calendar entries that the page already shows.
 */
export function Agenda({
  studentId,
  title = "Coming up",
  limit,
  academicOnly,
}: {
  studentId?: string;
  title?: string;
  limit?: number;
  academicOnly?: boolean;
}) {
  const { data, error, reload } = useAsync(() => api.notices.agenda({ student_id: studentId }), [studentId]);
  const items = (data ?? []).filter((i) => !academicOnly || ["assignment", "exam", "invigilation"].includes(i.kind));
  return (
    <Card>
      <CardHeader>
        <CardTitle>{title}</CardTitle>
      </CardHeader>
      <CardContent className="grid gap-3">
        {error ? <LoadError error={error} onRetry={reload} /> : null}
        {!data && !error ? <LoadingRows rows={3} /> : null}
        {data && items.length === 0 ? <p className="text-sm text-muted-foreground">Nothing in the next 30 days.</p> : null}
        {items.length ? (
          <ul className="grid gap-3">
            {items.slice(0, limit).map((i, n) => (
              <Line key={n} item={i} />
            ))}
          </ul>
        ) : null}
        {limit && items.length > limit ? (
          <Button asChild variant="link" className="justify-self-start">
            <Link href={studentId ? `/app/calendar?student=${studentId}` : "/app/calendar"}>See all {items.length}</Link>
          </Button>
        ) : null}
      </CardContent>
    </Card>
  );
}

function Line({ item: i }: { item: AgendaItem }) {
  const time = i.starts_at ? ` · ${hhmm(i.starts_at)}${i.ends_at ? ` to ${hhmm(i.ends_at)}` : ""}` : "";
  return (
    <li className="flex flex-wrap items-start justify-between gap-2 text-sm">
      <span className="grid min-w-0">
        {i.link ? (
          <Link className="font-medium hover:underline" href={i.link}>
            {i.title}
          </Link>
        ) : (
          <span className="font-medium">{i.title}</span>
        )}
        <span className="text-muted-foreground">
          {formatRange(i.starts_on, i.ends_on)}
          {time}
          {i.detail ? ` · ${i.detail}` : ""}
        </span>
      </span>
      <Badge tone={KIND[i.kind][1]}>{KIND[i.kind][0]}</Badge>
    </li>
  );
}
