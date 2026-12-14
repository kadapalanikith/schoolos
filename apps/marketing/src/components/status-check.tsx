"use client";

import { createApiClient, errorMessage } from "@schoolos/api-client";
import type { ApplicationPublicStatus } from "@schoolos/types";
import { Button, Callout, Field, Input } from "@schoolos/ui";
import { useState } from "react";

const api = createApiClient({ baseUrl: "", timeoutMs: 20_000 });
const TEXT = {
  pending: "Your application is waiting for review. We'll email you when there's a decision.",
  approved: "Approved! Check your email for a one-time link to set up your administrator account.",
  rejected: "We couldn't approve this application. Check your email for details, or contact us.",
} as const;

export function StatusCheck() {
  const [reference, setReference] = useState("");
  const [email, setEmail] = useState("");
  const [result, setResult] = useState<ApplicationPublicStatus | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  return (
    <form
      className="grid gap-5"
      onSubmit={(e) => {
        e.preventDefault();
        setBusy(true);
        setError(null);
        setResult(null);
        api.public
          .applicationStatus(reference.trim(), email.trim())
          .then(setResult)
          .catch((err: unknown) => setError(errorMessage(err)))
          .finally(() => setBusy(false));
      }}
    >
      <Field label="Reference code" required hint="Looks like SOS-AB12CD34">
        <Input
          value={reference}
          onChange={(e) => setReference(e.target.value.toUpperCase())}
          maxLength={20}
          className="font-mono"
          autoComplete="off"
        />
      </Field>
      <Field label="Contact email" required>
        <Input type="email" value={email} onChange={(e) => setEmail(e.target.value)} autoComplete="email" maxLength={254} />
      </Field>
      {error ? <Callout tone="danger">{error}</Callout> : null}
      {result ? (
        <Callout
          tone={result.status === "approved" ? "success" : result.status === "rejected" ? "warning" : "info"}
          title={`Status: ${result.status}`}
        >
          {TEXT[result.status]}
        </Callout>
      ) : null}
      <Button type="submit" loading={busy} disabled={!reference || !email}>
        Check status
      </Button>
    </form>
  );
}
