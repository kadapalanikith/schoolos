"use client";

import { Suspense } from "react";
import { FamilyFees } from "@/components/fees/family";
import { OfficeOverview } from "@/components/fees/overview";
import { OwnFees } from "@/components/fees/own";
import { PageHeader } from "@/components/workspace/page-header";
import { LoadingRows, RequirePermission } from "@/components/workspace/states";
import { useSession } from "@/lib/session";

/** One address, three readers: the office, a guardian, or a student (if the school allows it). */
export default function FeesPage() {
  const { can } = useSession();
  return (
    <RequirePermission permission={["fees.manage", "fees.read.linked_children", "fees.read.self"]}>
      {can("fees.manage") ? (
        <>
          <PageHeader title="Fees" description="This financial year's billing and collections, and what needs attention now." />
          <OfficeOverview />
        </>
      ) : can("fees.read.linked_children") ? (
        <>
          <PageHeader title="Fees" description="What is due, what you have paid, and your receipts." />
          <Suspense fallback={<LoadingRows />}>
            <FamilyFees />
          </Suspense>
        </>
      ) : (
        <>
          <PageHeader title="Fees" description="What is due and when." />
          <OwnFees />
        </>
      )}
    </RequirePermission>
  );
}
