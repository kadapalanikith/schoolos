"use client";

import { errorMessage } from "@schoolos/api-client";
import { Button, Callout, Field, Input } from "@schoolos/ui";
import Link from "next/link";
import { useState } from "react";
import { AuthLayout } from "@/components/auth/auth-layout";
import { api } from "@/lib/api";

export default function ForgotPasswordPage() {
  const [email, setEmail] = useState("");
  const [sent, setSent] = useState<{ message: string; available: boolean } | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  return (
    <AuthLayout
      title="Reset your password"
      description="Parents don't need a password — sign in with your mobile number instead."
      footer={
        <Link href="/login" className="font-semibold text-primary hover:underline">
          Back to sign in
        </Link>
      }
    >
      {sent && !sent.available ? (
        <Callout tone="warning" title="No email was sent">
          {sent.message}
        </Callout>
      ) : sent ? (
        <Callout tone="success" title="Check your email">
          {sent.message} The link expires in 30 minutes. Students without email: ask your school to reset your access.
        </Callout>
      ) : (
        <form
          className="grid gap-5"
          onSubmit={(e) => {
            e.preventDefault();
            setBusy(true);
            setError(null);
            api.auth
              .forgotPassword(email)
              .then((r) =>
                setSent({
                  message: r.message ?? "If an account uses this email, we've sent a reset link.",
                  available: r.status !== "unavailable",
                }),
              )
              .catch((err: unknown) => setError(errorMessage(err)))
              .finally(() => setBusy(false));
          }}
        >
          <Field label="Email" required>
            <Input type="email" autoComplete="email" value={email} onChange={(e) => setEmail(e.target.value)} maxLength={254} />
          </Field>
          {error ? <Callout tone="danger">{error}</Callout> : null}
          <Button type="submit" size="lg" loading={busy} disabled={!email.includes("@")}>
            Send reset link
          </Button>
        </form>
      )}
    </AuthLayout>
  );
}
