"use client";

import { Button, Callout, Field, Input, Textarea } from "@schoolos/ui";
import { Mail } from "lucide-react";
import { type FormEvent, useState } from "react";

const BOARDS = ["State Board", "CBSE", "ICSE", "Other"] as const;

/**
 * Registration-interest form. P0 has no backend for this: on submit it opens the
 * visitor's email app with a pre-filled message. Self-service registration with
 * platform approval is implemented in P1.
 */
export function InterestForm({ email, kind }: { email: string; kind: "register" | "contact" }) {
  const [errors, setErrors] = useState<Record<string, string>>({});
  const [opened, setOpened] = useState(false);

  function onSubmit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const data = Object.fromEntries(new FormData(e.currentTarget)) as Record<string, string>;
    const next: Record<string, string> = {};
    if (!data.name?.trim()) next.name = "Please enter your name.";
    if (!/^\S+@\S+\.\S+$/.test(data.email ?? "")) next.email = "Enter an email address like name@school.in.";
    if (kind === "register" && !data.school?.trim()) next.school = "Please enter the school's name.";
    if (kind === "contact" && !data.message?.trim()) next.message = "Please tell us how we can help.";
    setErrors(next);
    if (Object.keys(next).length) return;

    const subject = kind === "register" ? `School registration interest: ${data.school}` : `SchoolOS enquiry from ${data.name}`;
    const body = Object.entries(data)
      .filter(([, v]) => v)
      .map(([k, v]) => `${k}: ${v}`)
      .join("\n");
    window.location.href = `mailto:${email}?subject=${encodeURIComponent(subject)}&body=${encodeURIComponent(body)}`;
    setOpened(true);
  }

  return (
    <form noValidate onSubmit={onSubmit} className="grid gap-5">
      <div className="grid gap-5 sm:grid-cols-2">
        <Field label="Your name" required error={errors.name}>
          <Input name="name" autoComplete="name" />
        </Field>
        <Field label="Email" required error={errors.email}>
          <Input name="email" type="email" autoComplete="email" inputMode="email" />
        </Field>
      </div>
      {kind === "register" ? (
        <>
          <div className="grid gap-5 sm:grid-cols-2">
            <Field label="School name" required error={errors.school}>
              <Input name="school" autoComplete="organization" />
            </Field>
            <Field label="Your role" hint="For example: Principal, Correspondent, Administrator">
              <Input name="role" autoComplete="organization-title" />
            </Field>
          </div>
          <div className="grid gap-5 sm:grid-cols-3">
            <Field label="Town / city">
              <Input name="city" autoComplete="address-level2" />
            </Field>
            <Field label="Board">
              <select
                name="board"
                defaultValue=""
                className="h-10 rounded-md border border-input bg-surface px-3 text-base shadow-sm sm:text-sm"
              >
                <option value="">Choose…</option>
                {BOARDS.map((b) => (
                  <option key={b}>{b}</option>
                ))}
              </select>
            </Field>
            <Field label="Approx. students" hint="A rough number is fine">
              <Input name="students" inputMode="numeric" />
            </Field>
          </div>
        </>
      ) : null}
      <Field label={kind === "register" ? "Anything we should know?" : "Message"} required={kind === "contact"} error={errors.message}>
        <Textarea name="message" rows={4} />
      </Field>
      <Callout tone="info" title="How this works today">
        Submitting opens your email app with this message filled in, addressed to {email}. Online registration with approval by the SchoolOS
        team is coming in the next phase. Please don't include student details.
      </Callout>
      {opened ? (
        <Callout tone="success" title="Your email app should now be open">
          If nothing happened, write to us directly at {email}.
        </Callout>
      ) : null}
      <div>
        <Button type="submit" size="lg">
          <Mail aria-hidden /> {kind === "register" ? "Send registration interest" : "Send message"}
        </Button>
      </div>
    </form>
  );
}
