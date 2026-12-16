"use client";

import { useRouter } from "next/navigation";
import { HomeworkForm } from "@/components/academics/homework-form";
import { PageHeader } from "@/components/workspace/page-header";
import { RequirePermission } from "@/components/workspace/states";

export default function NewAssignmentPage() {
  const router = useRouter();
  return (
    <RequirePermission permission="assignments.manage.assigned">
      <PageHeader title="New assignment" description="It's saved as a draft first, so you can attach files before students see it." />
      <HomeworkForm onSaved={(h) => router.replace(`/app/assignments/${h.id}`)} onCancel={() => router.push("/app/assignments")} />
    </RequirePermission>
  );
}
