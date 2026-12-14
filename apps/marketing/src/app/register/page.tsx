import type { Metadata } from "next";
import { InterestForm } from "@/components/interest-form";
import { site } from "@/lib/site";

export const metadata: Metadata = {
  title: "Register your school",
  description: "Register your school's interest in SchoolOS. Every school is reviewed before activation.",
  alternates: { canonical: "/register" },
};

const steps = [
  ["Register", "Tell us about your school."],
  ["Review", "The SchoolOS team verifies every school before activation."],
  ["Set up", "Add your academic year, classes and staff with guided onboarding."],
  ["Invite", "Teachers, parents and students join with their own logins."],
];

export default function RegisterPage() {
  return (
    <div className="mx-auto grid max-w-6xl gap-12 px-5 py-16 lg:grid-cols-[1fr_1.4fr]">
      <div>
        <p className="text-sm font-semibold text-primary">Open registration</p>
        <h1 className="mt-2 font-display text-4xl font-bold tracking-tight">Register your school</h1>
        <p className="mt-4 text-muted-foreground">
          SchoolOS is open to every school, and every school is reviewed before activation. We are currently registering interest for early
          access.
        </p>
        <ol className="mt-8 grid gap-4">
          {steps.map(([t, b], i) => (
            <li key={t} className="flex gap-4">
              <span className="flex size-8 shrink-0 items-center justify-center rounded-full border border-border-strong font-mono text-sm">
                {i + 1}
              </span>
              <div>
                <p className="font-semibold">{t}</p>
                <p className="text-sm text-muted-foreground">{b}</p>
              </div>
            </li>
          ))}
        </ol>
      </div>
      <div className="rounded-xl border border-border bg-surface p-6 sm:p-8">
        <InterestForm email={site.contactEmail} kind="register" />
      </div>
    </div>
  );
}
