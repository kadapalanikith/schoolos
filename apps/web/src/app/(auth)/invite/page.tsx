"use client";

import { errorMessage } from "@schoolos/api-client";
import type { InvitationPreview } from "@schoolos/types";
import { Button, Callout, Skeleton } from "@schoolos/ui";
import Link from "next/link";
import { useEffect, useState } from "react";
import { AuthLayout } from "@/components/auth/auth-layout";
import { PASSWORD_HINT, PasswordField } from "@/components/auth/fields";
import { api, takeFragmentToken } from "@/lib/api";
import { formatDateTime, roleLabel } from "@/lib/format";

export default function InvitePage() {
  const [token, setToken] = useState<string | null>(null);
  const [preview, setPreview] = useState<InvitationPreview | null>(null);
  const [password, setPassword] = useState("");
  const [confirm, setConfirm] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [done, setDone] = useState(false);

  useEffect(() => {
    const t = takeFragmentToken();
    setToken(t);
    if (!t) {
      setLoading(false);
      setError("This invitation link is incomplete. Open the full link from your invitation.");
      return;
    }
    api.auth
      .invitation(t)
      .then(setPreview)
      .catch((e: unknown) => setError(errorMessage(e)))
      .finally(() => setLoading(false));
  }, []);

  const mismatch = preview?.requires_new_password && confirm.length > 0 && confirm !== password;

  if (done) {
    return (
      <AuthLayout title="You're all set" description="Your account is active.">
        <Callout tone="success" title="Invitation accepted">
          Sign in with your email and password.
          {preview?.role === "school_admin" || preview?.role === "accountant" ? " You'll set up two-step verification next." : null}
        </Callout>
        <Button asChild size="lg" className="mt-6 w-full">
          <Link href="/login">Continue to sign in</Link>
        </Button>
      </AuthLayout>
    );
  }

  return (
    <AuthLayout
      title="Accept your invitation"
      description={
        preview ? (
          <>
            Join <strong className="text-foreground">{preview.school_name}</strong> as {roleLabel(preview.role)}.
          </>
        ) : undefined
      }
    >
      {loading ? (
        <div className="grid gap-3" aria-busy>
          <Skeleton className="h-10" />
          <Skeleton className="h-10" />
        </div>
      ) : !preview ? (
        <Callout tone="danger" title="Invitation unavailable">
          {error}
        </Callout>
      ) : (
        <form
          className="grid gap-5"
          onSubmit={(e) => {
            e.preventDefault();
            if (!token || mismatch) return;
            setBusy(true);
            setError(null);
            api.auth
              .acceptInvitation(token, password)
              .then(() => setDone(true))
              .catch((err: unknown) => setError(errorMessage(err)))
              .finally(() => setBusy(false));
          }}
        >
          <dl className="grid gap-1 rounded-md bg-surface-sunken p-3 text-sm">
            <div className="flex justify-between gap-4">
              <dt className="text-muted-foreground">Name</dt>
              <dd className="font-medium">{preview.full_name}</dd>
            </div>
            {preview.email_masked ? (
              <div className="flex justify-between gap-4">
                <dt className="text-muted-foreground">Email</dt>
                <dd className="font-medium">{preview.email_masked}</dd>
              </div>
            ) : null}
            <div className="flex justify-between gap-4">
              <dt className="text-muted-foreground">Link expires</dt>
              <dd className="font-medium">{formatDateTime(preview.expires_at)}</dd>
            </div>
          </dl>
          {preview.requires_new_password ? (
            <>
              <PasswordField
                label="Create a password"
                value={password}
                onChange={setPassword}
                autoComplete="new-password"
                hint={PASSWORD_HINT}
              />
              <PasswordField
                label="Confirm password"
                value={confirm}
                onChange={setConfirm}
                autoComplete="new-password"
                error={mismatch ? "Passwords don't match." : undefined}
              />
            </>
          ) : (
            <PasswordField
              label="Your existing SchoolOS password"
              value={password}
              onChange={setPassword}
              autoComplete="current-password"
              hint="You already have a SchoolOS account. Confirm it's you."
            />
          )}
          {error ? <Callout tone="danger">{error}</Callout> : null}
          <Button type="submit" size="lg" loading={busy} disabled={!password || (preview.requires_new_password && confirm !== password)}>
            Accept invitation
          </Button>
        </form>
      )}
    </AuthLayout>
  );
}
