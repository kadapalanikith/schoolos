"use client";

import { errorMessage } from "@schoolos/api-client";
import { Badge, Button, Callout, Card, CardContent, CardHeader, CardTitle } from "@schoolos/ui";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { PASSWORD_HINT, PasswordField } from "@/components/auth/fields";
import { ContactPreferences } from "@/components/communication/preferences";
import { PageHeader } from "@/components/workspace/page-header";
import { LoadError, LoadingRows } from "@/components/workspace/states";
import { api } from "@/lib/api";
import { formatDateTime } from "@/lib/format";
import { useSession } from "@/lib/session";
import { useAsync } from "@/lib/use-async";

function describeAgent(ua: string | null): string {
  if (!ua) return "Unknown device";
  if (/okhttp|Expo|ReactNative/i.test(ua)) return "SchoolOS mobile app";
  const browser = /Edg\//.test(ua)
    ? "Edge"
    : /Chrome\//.test(ua)
      ? "Chrome"
      : /Firefox\//.test(ua)
        ? "Firefox"
        : /Safari\//.test(ua)
          ? "Safari"
          : "Browser";
  const os = /Windows/.test(ua)
    ? "Windows"
    : /Android/.test(ua)
      ? "Android"
      : /iPhone|iPad/.test(ua)
        ? "iOS"
        : /Mac OS X/.test(ua)
          ? "macOS"
          : /Linux/.test(ua)
            ? "Linux"
            : "";
  return [browser, os].filter(Boolean).join(" on ");
}

function ChangePassword() {
  const [current, setCurrent] = useState("");
  const [next, setNext] = useState("");
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState<{ tone: "success" | "danger"; text: string } | null>(null);
  return (
    <form
      className="grid gap-4"
      onSubmit={(e) => {
        e.preventDefault();
        setBusy(true);
        setMsg(null);
        api.auth
          .changePassword(current, next)
          .then((r) => {
            setMsg({ tone: "success", text: r.message ?? "Password updated." });
            setCurrent("");
            setNext("");
          })
          .catch((err: unknown) => setMsg({ tone: "danger", text: errorMessage(err) }))
          .finally(() => setBusy(false));
      }}
    >
      <PasswordField label="Current password" value={current} onChange={setCurrent} autoComplete="current-password" />
      <PasswordField label="New password" value={next} onChange={setNext} autoComplete="new-password" hint={PASSWORD_HINT} />
      {msg ? <Callout tone={msg.tone}>{msg.text}</Callout> : null}
      <Button type="submit" loading={busy} disabled={!current || !next} className="justify-self-start">
        Change password
      </Button>
    </form>
  );
}

export default function AccountPage() {
  const router = useRouter();
  const { session } = useSession();
  const sessions = useAsync(() => api.auth.sessions(), []);
  const [error, setError] = useState<string | null>(null);
  return (
    <>
      <PageHeader
        title="Account & security"
        description={`${session.user.full_name} · ${session.user.email_masked ?? session.user.phone_masked ?? ""}`}
      />
      <div className="grid gap-6 lg:grid-cols-2">
        {session.permissions.includes("notices.read") ? <ContactPreferences /> : null}
        <Card>
          <CardHeader>
            <CardTitle>Signed-in devices</CardTitle>
          </CardHeader>
          <CardContent className="grid gap-3">
            {sessions.error ? <LoadError error={sessions.error} onRetry={sessions.reload} /> : null}
            {!sessions.data ? <LoadingRows rows={2} /> : null}
            <ul className="grid gap-2">
              {sessions.data?.map((s) => (
                <li key={s.id} className="flex flex-wrap items-center gap-3 rounded-md border border-border p-3">
                  <span className="min-w-0 flex-1 text-sm">
                    <span className="block font-medium">{describeAgent(s.user_agent)}</span>
                    <span className="text-muted-foreground">Last active {formatDateTime(s.last_seen_at)}</span>
                  </span>
                  {s.current ? (
                    <Badge tone="success">This device</Badge>
                  ) : (
                    <Button
                      size="sm"
                      variant="secondary"
                      onClick={() =>
                        void api.auth
                          .revokeSession(s.id)
                          .then(sessions.reload)
                          .catch((e: unknown) => setError(errorMessage(e)))
                      }
                    >
                      Sign out
                    </Button>
                  )}
                </li>
              ))}
            </ul>
            {error ? <Callout tone="danger">{error}</Callout> : null}
            <Button
              variant="secondary"
              className="justify-self-start"
              onClick={() => void api.auth.logoutAll().finally(() => router.replace("/login"))}
            >
              Sign out everywhere
            </Button>
          </CardContent>
        </Card>
        {session.auth_method === "password" ? (
          <Card>
            <CardHeader>
              <CardTitle>Password</CardTitle>
            </CardHeader>
            <CardContent>
              <ChangePassword />
              <p className="mt-4 text-sm text-muted-foreground">Two-step verification: {session.user.mfa_enabled ? "on" : "off"}.</p>
            </CardContent>
          </Card>
        ) : (
          <Card>
            <CardHeader>
              <CardTitle>How you sign in</CardTitle>
            </CardHeader>
            <CardContent className="text-sm text-muted-foreground">
              You sign in with a one-time code sent to {session.user.phone_masked}. To change your number, contact your school.
            </CardContent>
          </Card>
        )}
      </div>
    </>
  );
}
