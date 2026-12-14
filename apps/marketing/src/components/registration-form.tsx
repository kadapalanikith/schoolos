"use client";

import { ApiError, createApiClient, errorMessage, fieldErrors } from "@schoolos/api-client";
import { type ApplicationCreate, type ApplicationReceipt, BOARDS, INDIAN_STATES } from "@schoolos/types";
import { Button, Callout, Field, Input } from "@schoolos/ui";
import { CircleCheck } from "lucide-react";
import Link from "next/link";
import { type FormEvent, useRef, useState } from "react";

const api = createApiClient({ baseUrl: "", timeoutMs: 20_000 });
const selectClass =
  "h-10 w-full rounded-md border border-input bg-surface px-3 text-base shadow-sm sm:text-sm aria-[invalid=true]:border-danger";

type Values = Record<keyof ApplicationCreate, string> & { authorised: string };

const EMPTY: Values = {
  school_name: "",
  address_line1: "",
  address_line2: "",
  city: "",
  district: "",
  state: "",
  postal_code: "",
  board: "",
  udise_code: "",
  estimated_students: "",
  contact_name: "",
  contact_role: "",
  contact_email: "",
  contact_phone: "",
  authorised: "",
};

/** Mirrors the server's validation for fast feedback; the server remains the authority. */
function validate(v: Values): Record<string, string> {
  const e: Record<string, string> = {};
  if (v.school_name.trim().length < 3) e.school_name = "Enter the school's full name.";
  if (v.address_line1.trim().length < 3) e.address_line1 = "Enter the street address.";
  if (v.city.trim().length < 2) e.city = "Enter the city or town.";
  if (!v.state) e.state = "Choose the state or union territory.";
  if (!/^[1-9][0-9]{5}$/.test(v.postal_code.trim())) e.postal_code = "Enter a 6-digit PIN code.";
  if (v.udise_code.trim() && !/^[0-9]{11}$/.test(v.udise_code.trim())) e.udise_code = "UDISE+ codes have 11 digits.";
  if (v.estimated_students.trim() && !/^[0-9]{1,6}$/.test(v.estimated_students.trim())) e.estimated_students = "Enter a number.";
  if (v.contact_name.trim().length < 2) e.contact_name = "Enter your name.";
  if (v.contact_role.trim().length < 2) e.contact_role = "Enter your role at the school.";
  if (!/^\S+@\S+\.\S+$/.test(v.contact_email.trim())) e.contact_email = "Enter an email like name@school.in.";
  if (v.contact_phone.replace(/\D/g, "").length < 10) e.contact_phone = "Enter a 10-digit mobile number.";
  if (v.authorised !== "on") e.authorised = "Please confirm you're authorised to register this school.";
  return e;
}

export function RegistrationForm() {
  const [values, setValues] = useState<Values>(EMPTY);
  const [errors, setErrors] = useState<Record<string, string>>({});
  const [formError, setFormError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [receipt, setReceipt] = useState<ApplicationReceipt | null>(null);
  const errorSummary = useRef<HTMLDivElement>(null);

  const bind = (name: keyof Values) => ({
    name,
    value: values[name],
    onChange: (e: React.ChangeEvent<HTMLInputElement | HTMLSelectElement>) => setValues((v) => ({ ...v, [name]: e.target.value })),
  });

  async function onSubmit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const local = validate(values);
    setErrors(local);
    setFormError(null);
    if (Object.keys(local).length) {
      requestAnimationFrame(() => errorSummary.current?.focus());
      return;
    }
    setBusy(true);
    try {
      const body: ApplicationCreate = {
        school_name: values.school_name.trim(),
        address_line1: values.address_line1.trim(),
        address_line2: values.address_line2.trim() || null,
        city: values.city.trim(),
        district: values.district.trim() || null,
        state: values.state,
        postal_code: values.postal_code.trim(),
        board: (values.board || null) as ApplicationCreate["board"],
        udise_code: values.udise_code.trim() || null,
        estimated_students: values.estimated_students.trim() ? Number(values.estimated_students) : null,
        contact_name: values.contact_name.trim(),
        contact_role: values.contact_role.trim(),
        contact_email: values.contact_email.trim(),
        contact_phone: values.contact_phone.trim(),
        authorised: true,
      };
      setReceipt(await api.public.submitApplication(body));
      window.scrollTo({ top: 0, behavior: "smooth" });
    } catch (err) {
      const fields = fieldErrors(err);
      setErrors(fields);
      setFormError(
        err instanceof ApiError && err.status === 0
          ? "We couldn't reach SchoolOS. Check your connection and try again."
          : errorMessage(err),
      );
      requestAnimationFrame(() => errorSummary.current?.focus());
    } finally {
      setBusy(false);
    }
  }

  if (receipt) {
    return (
      <div className="grid gap-5" role="status">
        <CircleCheck aria-hidden className="size-10 text-success" />
        <h2 className="font-display text-2xl font-semibold">Application received</h2>
        <p className="text-muted-foreground">{receipt.message}</p>
        <div className="rounded-lg border border-border bg-surface-sunken p-4">
          <p className="text-sm text-muted-foreground">Your reference code</p>
          <p className="mt-1 font-mono text-2xl font-semibold tracking-wider">{receipt.reference_code}</p>
        </div>
        <ul className="list-disc space-y-1 pl-5 text-sm text-muted-foreground">
          <li>Our team verifies every school before activation — usually within a few working days.</li>
          <li>Once approved, we&apos;ll email {values.contact_email} a one-time link to set up your administrator account.</li>
          <li>Submitting this form doesn&apos;t create an account or grant access to anything.</li>
        </ul>
        <Link href="/register/status" className="font-semibold text-primary hover:underline">
          Check application status
        </Link>
      </div>
    );
  }

  const count = Object.keys(errors).length;
  return (
    <form noValidate onSubmit={onSubmit} className="grid gap-6" aria-describedby="form-note">
      <div ref={errorSummary} tabIndex={-1} className="outline-none">
        {count > 0 || formError ? (
          <Callout
            tone="danger"
            title={count > 0 ? `Please fix ${count} ${count === 1 ? "field" : "fields"}` : "We couldn't submit your application"}
          >
            {formError && count === 0 ? formError : null}
          </Callout>
        ) : null}
      </div>
      <fieldset className="grid gap-5">
        <legend className="mb-1 font-display text-lg font-semibold">School</legend>
        <Field label="School name" required error={errors.school_name}>
          <Input {...bind("school_name")} autoComplete="organization" maxLength={200} />
        </Field>
        <Field label="Address" required error={errors.address_line1}>
          <Input {...bind("address_line1")} autoComplete="address-line1" maxLength={200} />
        </Field>
        <Field label="Address line 2" error={errors.address_line2}>
          <Input {...bind("address_line2")} autoComplete="address-line2" maxLength={200} />
        </Field>
        <div className="grid gap-5 sm:grid-cols-2">
          <Field label="City / town" required error={errors.city}>
            <Input {...bind("city")} autoComplete="address-level2" maxLength={100} />
          </Field>
          <Field label="District" error={errors.district}>
            <Input {...bind("district")} maxLength={100} />
          </Field>
        </div>
        <div className="grid gap-5 sm:grid-cols-2">
          <Field label="State / UT" required error={errors.state}>
            <select {...bind("state")} className={selectClass} autoComplete="address-level1">
              <option value="">Choose…</option>
              {INDIAN_STATES.map((s) => (
                <option key={s}>{s}</option>
              ))}
            </select>
          </Field>
          <Field label="PIN code" required error={errors.postal_code}>
            <Input {...bind("postal_code")} inputMode="numeric" autoComplete="postal-code" maxLength={6} />
          </Field>
        </div>
        <div className="grid gap-5 sm:grid-cols-3">
          <Field label="Board" error={errors.board}>
            <select {...bind("board")} className={selectClass}>
              <option value="">Choose…</option>
              {BOARDS.map((b) => (
                <option key={b} value={b}>
                  {b === "STATE" ? "State board" : b === "OTHER" ? "Other" : b}
                </option>
              ))}
            </select>
          </Field>
          <Field label="UDISE+ code" hint="Helps us verify faster" error={errors.udise_code}>
            <Input {...bind("udise_code")} inputMode="numeric" maxLength={11} />
          </Field>
          <Field label="Approx. students" error={errors.estimated_students}>
            <Input {...bind("estimated_students")} inputMode="numeric" maxLength={6} />
          </Field>
        </div>
      </fieldset>
      <fieldset className="grid gap-5">
        <legend className="mb-1 font-display text-lg font-semibold">Authorised representative</legend>
        <div className="grid gap-5 sm:grid-cols-2">
          <Field label="Your name" required error={errors.contact_name}>
            <Input {...bind("contact_name")} autoComplete="name" maxLength={120} />
          </Field>
          <Field label="Your role" required hint="Principal, Correspondent, Trustee…" error={errors.contact_role}>
            <Input {...bind("contact_role")} autoComplete="organization-title" maxLength={80} />
          </Field>
        </div>
        <div className="grid gap-5 sm:grid-cols-2">
          <Field label="Email" required hint="We'll send the approval and setup link here." error={errors.contact_email}>
            <Input {...bind("contact_email")} type="email" inputMode="email" autoComplete="email" maxLength={254} />
          </Field>
          <Field label="Mobile number" required error={errors.contact_phone}>
            <Input {...bind("contact_phone")} type="tel" inputMode="tel" autoComplete="tel-national" maxLength={16} />
          </Field>
        </div>
        <div className="grid gap-1.5">
          <label className="flex items-start gap-3 text-sm">
            <input
              type="checkbox"
              name="authorised"
              checked={values.authorised === "on"}
              onChange={(e) => setValues((v) => ({ ...v, authorised: e.target.checked ? "on" : "" }))}
              aria-invalid={errors.authorised ? true : undefined}
              aria-describedby={errors.authorised ? "authorised-error" : undefined}
              className="mt-0.5 size-5 shrink-0 accent-[var(--color-primary)]"
            />
            <span>
              I am authorised to register this school, and the details above are accurate. SchoolOS may contact me to verify them.
            </span>
          </label>
          {errors.authorised ? (
            <p id="authorised-error" role="alert" className="text-sm font-medium text-danger">
              {errors.authorised}
            </p>
          ) : null}
        </div>
      </fieldset>
      <p id="form-note" className="text-sm text-muted-foreground">
        We use these details only to verify and set up your school. See our{" "}
        <Link href="/privacy" className="text-primary underline">
          privacy notice
        </Link>
        .
      </p>
      <Button type="submit" size="lg" loading={busy} className="justify-self-start">
        Submit for review
      </Button>
    </form>
  );
}
