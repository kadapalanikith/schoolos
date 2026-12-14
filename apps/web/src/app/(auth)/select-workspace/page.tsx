"use client";

import { ApiError, errorMessage } from "@schoolos/api-client";
import type { ContextOption } from "@schoolos/types";
import { Badge, Button, Callout, Skeleton } from "@schoolos/ui";
import { Building2, ChevronRight, ShieldCheck } from "lucide-react";
import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import { AuthLayout } from "@/components/auth/auth-layout";
import { api } from "@/lib/api";
import { REASON_TEXT, roleLabel } from "@/lib/format";

export default function SelectWorkspacePage() {
  const router = useRouter();
  const [options, setOptions] = useState<ContextOption[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState<string | null>(null);

  useEffect(() => {
    api.auth
      .session()
      .then((s) => setOptions(s.contexts))
      .catch((e: unknown) => {
        if (e instanceof ApiError && e.status === 401) router.replace("/login");
        else setError(errorMessage(e));
      });
  }, [router]);

  async function choose(o: ContextOption) {
    const key = o.membership_id ?? "platform";
    setBusy(key);
    setError(null);
    try {
      await api.auth.selectContext(o.kind, o.membership_id ?? undefined);
      router.replace("/app");
    } catch (e) {
      setError(errorMessage(e));
      setBusy(null);
    }
  }

  return (
    <AuthLayout title="Choose a workspace" description="You have access to more than one workspace. You can switch later from the menu.">
      {error ? (
        <Callout tone="danger" className="mb-4">
          {error}
        </Callout>
      ) : null}
      {!options ? (
        <div className="grid gap-3" aria-busy>
          <Skeleton className="h-16" />
          <Skeleton className="h-16" />
        </div>
      ) : options.length === 0 ? (
        <Callout tone="info" title="No workspace yet">
          Your account isn&apos;t linked to an active school. Ask your school administrator for an invitation.
        </Callout>
      ) : (
        <ul className="grid gap-3">
          {options.map((o) => {
            const key = o.membership_id ?? "platform";
            return (
              <li key={key}>
                <button
                  type="button"
                  disabled={!o.available || busy !== null}
                  onClick={() => void choose(o)}
                  className="flex w-full items-center gap-3 rounded-lg border border-border bg-surface p-4 text-left transition-colors hover:bg-muted disabled:cursor-not-allowed disabled:opacity-60"
                >
                  <span className="grid size-10 shrink-0 place-items-center rounded-md bg-primary-soft text-primary-soft-foreground">
                    {o.kind === "platform" ? <ShieldCheck aria-hidden className="size-5" /> : <Building2 aria-hidden className="size-5" />}
                  </span>
                  <span className="min-w-0 flex-1">
                    <span className="block truncate font-semibold">{o.kind === "platform" ? "SchoolOS platform" : o.school_name}</span>
                    <span className="mt-0.5 flex flex-wrap items-center gap-2 text-sm text-muted-foreground">
                      <Badge tone="primary">{roleLabel(o.role)}</Badge>
                      {!o.available && o.unavailable_reason ? <span>{REASON_TEXT[o.unavailable_reason]}</span> : null}
                    </span>
                  </span>
                  {busy === key ? (
                    <span className="text-sm">Opening…</span>
                  ) : (
                    <ChevronRight aria-hidden className="size-5 text-muted-foreground" />
                  )}
                </button>
              </li>
            );
          })}
        </ul>
      )}
      <Button variant="link" className="mt-6" onClick={() => void api.auth.logout().finally(() => router.replace("/login"))}>
        Sign out
      </Button>
    </AuthLayout>
  );
}
