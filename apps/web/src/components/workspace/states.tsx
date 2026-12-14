"use client";

import { ApiError, errorMessage } from "@schoolos/api-client";
import { Button, Callout, Skeleton } from "@schoolos/ui";
import { useSession } from "@/lib/session";

export function LoadingRows({ rows = 4 }: { rows?: number }) {
  return (
    <div className="grid gap-2" aria-busy aria-label="Loading">
      {Array.from({ length: rows }, (_, i) => (
        <Skeleton key={i} className="h-14" />
      ))}
    </div>
  );
}

export function LoadError({ error, onRetry }: { error: unknown; onRetry?: () => void }) {
  return (
    <Callout
      tone="danger"
      title={error instanceof ApiError && error.status === 403 ? "You don't have access to this" : "Couldn't load this"}
    >
      <p>{errorMessage(error)}</p>
      {onRetry ? (
        <Button variant="link" onClick={onRetry} className="mt-1">
          Try again
        </Button>
      ) : null}
    </Callout>
  );
}

/** Renders children only when the session holds the permission (UX only; the API enforces it). */
/** Renders children only if the session has the permission (or any of a list). Navigation aid only: the API enforces. */
export function RequirePermission({ permission, children }: { permission: string | readonly string[]; children: React.ReactNode }) {
  const { can } = useSession();
  const allowed = typeof permission === "string" ? can(permission) : permission.some((p) => can(p));
  if (!allowed) {
    return (
      <Callout tone="warning" title="Not available in this workspace">
        Your role here doesn&apos;t include this page. If you think it should, ask your school administrator.
      </Callout>
    );
  }
  return <>{children}</>;
}

/** One-time link handover panel (shown once; never stored by the browser). */
export function HandoverLink({ url, label }: { url: string; label: string }) {
  return (
    <Callout tone="warning" title={label}>
      <p>
        No email channel is configured, so share this one-time link with the person directly (in person or a trusted channel). It works once
        and expires.
      </p>
      <div className="mt-2 flex flex-wrap items-center gap-2">
        <code className="max-w-full break-all rounded bg-surface px-2 py-1 font-mono text-xs text-foreground">{url}</code>
        <Button size="sm" variant="secondary" onClick={() => void navigator.clipboard?.writeText(url)}>
          Copy link
        </Button>
      </div>
    </Callout>
  );
}
