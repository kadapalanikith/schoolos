"use client";

import { useParams } from "next/navigation";
import { ProgressView } from "@/components/academics/progress";
import { PageHeader } from "@/components/workspace/page-header";
import { LoadError, LoadingRows, RequirePermission } from "@/components/workspace/states";
import { api } from "@/lib/api";
import { useAsync } from "@/lib/use-async";

/** For administrators, and the student's class teacher. */
export default function StudentAnalyticsPage() {
  const { id } = useParams<{ id: string }>();
  const { data, error, reload } = useAsync(() => api.analytics.student(id), [id]);
  return (
    <RequirePermission permission={["exams.manage", "marks.enter"]}>
      {error ? (
        <LoadError error={error} onRetry={reload} />
      ) : !data ? (
        <LoadingRows />
      ) : (
        <>
          <PageHeader title={data.student_name} description={`${data.section_label ?? "Not in a class"} · published results only`} />
          <ProgressView p={data} />
        </>
      )}
    </RequirePermission>
  );
}
