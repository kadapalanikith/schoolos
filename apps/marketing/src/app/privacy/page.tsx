import { Callout } from "@schoolos/ui";
import type { Metadata } from "next";

export const metadata: Metadata = { title: "Privacy commitments", alternates: { canonical: "/privacy" } };

const commitments = [
  ["Schools control their data", "Each school decides what is collected about its students. SchoolOS processes it on the school's behalf."],
  ["Minimum necessary", "We collect only what a feature needs. Sensitive identifiers such as Aadhaar are never required."],
  ["Parental consent", "Children's data will be processed with verifiable parental consent, as India's DPDP Act requires."],
  [
    "No advertising, no selling",
    "We will never show ads to students or parents, sell personal data, or build behavioural profiles of children.",
  ],
  ["Isolation and audit", "Every school's data is isolated at the database level and sensitive actions are recorded."],
  ["Retention and deletion", "Data is kept only as long as the school needs it and the law requires, then deleted."],
];

export default function PrivacyPage() {
  return (
    <div className="mx-auto max-w-3xl px-5 py-16">
      <h1 className="font-display text-4xl font-bold tracking-tight">Privacy commitments</h1>
      <Callout tone="warning" title="Draft" className="mt-6">
        These are the principles SchoolOS is being built to. A formal privacy policy and data processing agreement will be published before
        any school stores real student data.
      </Callout>
      <ul className="mt-10 grid gap-6">
        {commitments.map(([t, b]) => (
          <li key={t} className="border-l-2 border-primary pl-5">
            <h2 className="font-semibold">{t}</h2>
            <p className="mt-1 text-muted-foreground">{b}</p>
          </li>
        ))}
      </ul>
    </div>
  );
}
