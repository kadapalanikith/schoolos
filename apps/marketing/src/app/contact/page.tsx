import type { Metadata } from "next";
import { InterestForm } from "@/components/interest-form";
import { site } from "@/lib/site";

export const metadata: Metadata = { title: "Contact", description: "Talk to the SchoolOS team.", alternates: { canonical: "/contact" } };

export default function ContactPage() {
  return (
    <div className="mx-auto grid max-w-6xl gap-12 px-5 py-16 lg:grid-cols-[1fr_1.4fr]">
      <div>
        <h1 className="font-display text-4xl font-bold tracking-tight">Talk to us</h1>
        <p className="mt-4 text-muted-foreground">
          Questions about SchoolOS, groups of schools, or helping shape the product as an early-access school — we read every message.
        </p>
        <p className="mt-6 text-sm">
          Email:{" "}
          <a className="font-semibold text-primary underline-offset-4 hover:underline" href={`mailto:${site.contactEmail}`}>
            {site.contactEmail}
          </a>
        </p>
      </div>
      <div className="rounded-xl border border-border bg-surface p-6 sm:p-8">
        <InterestForm email={site.contactEmail} kind="contact" />
      </div>
    </div>
  );
}
