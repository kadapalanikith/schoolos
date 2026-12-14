import type { Metadata } from "next";
import Link from "next/link";
import { RegistrationForm } from "@/components/registration-form";

export const metadata: Metadata = {
  title: "Register your school",
  description: "Register your school on SchoolOS. Every school is reviewed before activation.",
  alternates: { canonical: "/register" },
};

const steps = [
  ["Register", "Tell us about your school and who is authorised to act for it."],
  ["Review", "The SchoolOS team verifies every school before activation. Submitting grants no access."],
  [
    "Set up",
    "Once approved, your administrator gets a one-time link, sets a password and two-step verification, and confirms the school's details.",
  ],
  ["Invite", "Teachers join by email invitation; parents sign in with a one-time code after the school verifies them."],
];

export default function RegisterPage() {
  return (
    <div className="mx-auto grid max-w-6xl gap-12 px-5 py-16 lg:grid-cols-[1fr_1.4fr]">
      <div>
        <p className="text-sm font-semibold text-primary">Open registration</p>
        <h1 className="mt-2 font-display text-4xl font-bold tracking-tight">Register your school</h1>
        <p className="mt-4 text-muted-foreground">SchoolOS is open to every school, and every school is reviewed before activation.</p>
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
        <p className="mt-8 text-sm text-muted-foreground">
          Already applied?{" "}
          <Link href="/register/status" className="font-semibold text-primary hover:underline">
            Check your application status
          </Link>
        </p>
      </div>
      <div className="rounded-xl border border-border bg-surface p-6 sm:p-8">
        <RegistrationForm />
      </div>
    </div>
  );
}
