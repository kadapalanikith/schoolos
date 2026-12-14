import type { Metadata } from "next";
import { StatusCheck } from "@/components/status-check";

export const metadata: Metadata = {
  title: "Application status",
  description: "Check the review status of your school's SchoolOS application.",
  alternates: { canonical: "/register/status" },
};

export default function StatusPage() {
  return (
    <div className="mx-auto max-w-xl px-5 py-16">
      <h1 className="font-display text-4xl font-bold tracking-tight">Application status</h1>
      <p className="mt-3 text-muted-foreground">Enter the reference code you received and the email you registered with.</p>
      <div className="mt-8 rounded-xl border border-border bg-surface p-6 sm:p-8">
        <StatusCheck />
      </div>
    </div>
  );
}
