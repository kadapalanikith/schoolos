"use client";

import { Avatar, Button, Callout, Card, CardContent, CardDescription, CardHeader, CardTitle } from "@schoolos/ui";
import Link from "next/link";
import { PageHeader } from "@/components/workspace/page-header";
import { LoadError, LoadingRows, RequirePermission } from "@/components/workspace/states";
import { api } from "@/lib/api";
import { formatDate } from "@/lib/format";
import { useAsync } from "@/lib/use-async";

export default function ChildrenPage() {
  const { data, error, loading, reload } = useAsync(() => api.me.children(), []);
  return (
    <RequirePermission permission="students.read.linked_children">
      <PageHeader title="My children" description="Students your school has verified you as a guardian of." />
      {error ? <LoadError error={error} onRetry={reload} /> : null}
      {loading && !data ? <LoadingRows rows={2} /> : null}
      {data && data.length === 0 ? (
        <Callout tone="info" title="No children linked yet">
          Your school links parents to students and verifies each relationship. If you expected to see your child here, contact the school
          office.
        </Callout>
      ) : null}
      {data && data.length > 0 ? (
        <div className="grid gap-4 sm:grid-cols-2">
          {data.map((c) => (
            <Card key={c.student_id}>
              <CardHeader className="flex-row items-center gap-3">
                <Avatar name={c.full_name} size={44} />
                <div>
                  <CardTitle>{c.full_name}</CardTitle>
                  <CardDescription>
                    Admission <span className="font-mono">{c.admission_number}</span> · you are their {c.relationship}
                  </CardDescription>
                </div>
              </CardHeader>
              <CardContent className="text-sm text-muted-foreground">
                {c.school_name} · verified {formatDate(c.verified_at)}
                <div className="mt-3 flex flex-wrap gap-2">
                  {(
                    [
                      ["Assignments", "assignments"],
                      ["Exams", "exams"],
                      ["Results", "results"],
                      ["Attendance", "attendance"],
                    ] as const
                  ).map(([label, path]) => (
                    <Button key={path} asChild size="sm" variant="secondary">
                      <Link href={`/app/${path}?student=${c.student_id}`} aria-label={`${label}, ${c.full_name}`}>
                        {label}
                      </Link>
                    </Button>
                  ))}
                </div>
              </CardContent>
            </Card>
          ))}
        </div>
      ) : null}
    </RequirePermission>
  );
}
