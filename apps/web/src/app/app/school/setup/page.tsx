"use client";

import { errorMessage, fieldErrors } from "@schoolos/api-client";
import { BOARDS, INDIAN_STATES, type SchoolProfile, type SetupRequest } from "@schoolos/types";
import { Button, Callout, Card, CardContent, Field, Input, inputClasses } from "@schoolos/ui";
import { useEffect, useState } from "react";
import { PageHeader } from "@/components/workspace/page-header";
import { LoadError, LoadingRows, RequirePermission } from "@/components/workspace/states";
import { api } from "@/lib/api";
import { useSession } from "@/lib/session";
import { useAsync } from "@/lib/use-async";

function toForm(p: SchoolProfile): SetupRequest {
  return {
    name: p.name,
    board: (p.board as SetupRequest["board"]) ?? null,
    timezone: "Asia/Kolkata",
    address_line1: p.address_line1 ?? "",
    address_line2: p.address_line2 ?? "",
    city: p.city ?? "",
    state: p.state ?? "",
    postal_code: p.postal_code ?? "",
    contact_email: p.contact_email ?? "",
    contact_phone: p.contact_phone ?? "",
  };
}

function SetupForm({ profile, onSaved }: { profile: SchoolProfile; onSaved: () => Promise<void> }) {
  const [form, setForm] = useState<SetupRequest>(() => toForm(profile));
  const [errors, setErrors] = useState<Record<string, string>>({});
  const [error, setError] = useState<string | null>(null);
  const [saved, setSaved] = useState<"activated" | "updated" | null>(null);
  const [busy, setBusy] = useState(false);
  useEffect(() => setForm(toForm(profile)), [profile]);
  const first = profile.status === "approved";
  const set = (k: keyof SetupRequest) => (e: React.ChangeEvent<HTMLInputElement | HTMLSelectElement>) =>
    setForm((f) => ({ ...f, [k]: e.target.value }));

  return (
    <form
      className="grid gap-5"
      noValidate
      onSubmit={(e) => {
        e.preventDefault();
        setBusy(true);
        setError(null);
        setErrors({});
        setSaved(null);
        api.school
          .completeSetup({ ...form, board: form.board || null, address_line2: form.address_line2 || null })
          .then(async () => {
            setSaved(first ? "activated" : "updated");
            await onSaved();
          })
          .catch((err: unknown) => {
            setErrors(fieldErrors(err));
            setError(errorMessage(err));
          })
          .finally(() => setBusy(false));
      }}
    >
      <Field label="School name" required error={errors.name}>
        <Input value={form.name} onChange={set("name")} maxLength={200} />
      </Field>
      <div className="grid gap-5 sm:grid-cols-2">
        <Field label="Board" error={errors.board}>
          <select className={inputClasses} value={form.board ?? ""} onChange={set("board")}>
            <option value="">Not specified</option>
            {BOARDS.map((b) => (
              <option key={b} value={b}>
                {b === "STATE" ? "State board" : b}
              </option>
            ))}
          </select>
        </Field>
        <Field label="Time zone" hint="Indian Standard Time">
          <Input value="Asia/Kolkata" readOnly />
        </Field>
      </div>
      <Field label="Address line 1" required error={errors.address_line1}>
        <Input value={form.address_line1} onChange={set("address_line1")} autoComplete="address-line1" maxLength={200} />
      </Field>
      <Field label="Address line 2" error={errors.address_line2}>
        <Input value={form.address_line2 ?? ""} onChange={set("address_line2")} autoComplete="address-line2" maxLength={200} />
      </Field>
      <div className="grid gap-5 sm:grid-cols-3">
        <Field label="City / town" required error={errors.city}>
          <Input value={form.city} onChange={set("city")} autoComplete="address-level2" maxLength={100} />
        </Field>
        <Field label="State / UT" required error={errors.state}>
          <select className={inputClasses} value={form.state} onChange={set("state")}>
            <option value="">Select…</option>
            {INDIAN_STATES.map((s) => (
              <option key={s}>{s}</option>
            ))}
          </select>
        </Field>
        <Field label="PIN code" required error={errors.postal_code}>
          <Input value={form.postal_code} onChange={set("postal_code")} inputMode="numeric" autoComplete="postal-code" maxLength={6} />
        </Field>
      </div>
      <div className="grid gap-5 sm:grid-cols-2">
        <Field label="School email" required error={errors.contact_email}>
          <Input type="email" value={form.contact_email} onChange={set("contact_email")} maxLength={254} />
        </Field>
        <Field label="School phone" required hint="A 10-digit mobile number the school answers." error={errors.contact_phone}>
          <Input type="tel" value={form.contact_phone} onChange={set("contact_phone")} maxLength={16} />
        </Field>
      </div>
      {error ? <Callout tone="danger">{error}</Callout> : null}
      {saved ? (
        <Callout tone="success" title={saved === "activated" ? "Your school is active" : "Saved"}>
          {saved === "activated" ? "Staff and parents you add can now sign in." : "School details updated."}
        </Callout>
      ) : null}
      <Button type="submit" size="lg" loading={busy} className="justify-self-start">
        {first ? "Complete setup and activate" : "Save changes"}
      </Button>
    </form>
  );
}

export default function SetupPage() {
  const { refresh } = useSession();
  const { data, error, loading, reload } = useAsync(() => api.school.profile(), []);
  return (
    <RequirePermission permission="school.settings.manage">
      <PageHeader
        title={data?.status === "approved" ? "Set up your school" : "School profile"}
        description={
          data?.status === "approved"
            ? "Confirm your school's details. Saving activates the workspace for your staff and families."
            : "Details shown to your staff and families."
        }
      />
      {error ? <LoadError error={error} onRetry={reload} /> : null}
      {loading && !data ? <LoadingRows rows={5} /> : null}
      {data ? (
        <Card>
          <CardContent className="pt-6">
            <SetupForm
              profile={data}
              onSaved={async () => {
                reload();
                await refresh();
              }}
            />
          </CardContent>
        </Card>
      ) : null}
    </RequirePermission>
  );
}
