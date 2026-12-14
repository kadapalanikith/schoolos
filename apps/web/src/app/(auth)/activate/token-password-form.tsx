"use client";

import { errorMessage } from "@schoolos/api-client";
import { Button, Callout } from "@schoolos/ui";
import Link from "next/link";
import { useEffect, useState } from "react";
import { AuthLayout } from "@/components/auth/auth-layout";
import { PASSWORD_HINT, PasswordField } from "@/components/auth/fields";
import { takeFragmentToken } from "@/lib/api";

/** Shared by account activation and password reset (one-time token from the URL fragment). */
export function TokenPasswordForm({
  title,
  description,
  submitLabel,
  action,
}: {
  title: string;
  description: string;
  submitLabel: string;
  action: (token: string, password: string) => Promise<unknown>;
}) {
  const [token, setToken] = useState<string | null | undefined>(undefined);
  const [password, setPassword] = useState("");
  const [confirm, setConfirm] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [done, setDone] = useState(false);
  useEffect(() => setToken(takeFragmentToken()), []);

  if (done) {
    return (
      <AuthLayout title="Password saved" description="You can now sign in.">
        <Button asChild size="lg" className="w-full">
          <Link href="/login">Continue to sign in</Link>
        </Button>
      </AuthLayout>
    );
  }
  const mismatch = confirm.length > 0 && confirm !== password;
  return (
    <AuthLayout title={title} description={description}>
      {token === null ? (
        <Callout tone="danger" title="Link incomplete">
          Open the full link you received. Links work once and expire.
        </Callout>
      ) : (
        <form
          className="grid gap-5"
          onSubmit={(e) => {
            e.preventDefault();
            if (!token || mismatch) return;
            setBusy(true);
            setError(null);
            action(token, password)
              .then(() => setDone(true))
              .catch((err: unknown) => setError(errorMessage(err)))
              .finally(() => setBusy(false));
          }}
        >
          <PasswordField label="New password" value={password} onChange={setPassword} autoComplete="new-password" hint={PASSWORD_HINT} />
          <PasswordField
            label="Confirm password"
            value={confirm}
            onChange={setConfirm}
            autoComplete="new-password"
            error={mismatch ? "Passwords don't match." : undefined}
          />
          {error ? <Callout tone="danger">{error}</Callout> : null}
          <Button type="submit" size="lg" loading={busy} disabled={!token || !password || confirm !== password}>
            {submitLabel}
          </Button>
        </form>
      )}
    </AuthLayout>
  );
}
