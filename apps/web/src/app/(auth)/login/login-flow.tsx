"use client";

import { ApiError, errorMessage } from "@schoolos/api-client";
import type { AuthResult, MfaEnrollment } from "@schoolos/types";
import { Button, Callout, Field, Input, Segmented } from "@schoolos/ui";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import QRCode from "qrcode";
import { useEffect, useState } from "react";
import { AuthLayout } from "@/components/auth/auth-layout";
import { CodeField, PasswordField } from "@/components/auth/fields";
import { api, safeNext } from "@/lib/api";

type Mode = "password" | "otp";
type Step =
  | { kind: "credentials" }
  | { kind: "mfa"; token: string }
  | { kind: "enroll"; token: string; enrollment: MfaEnrollment | null; qr: string | null }
  | { kind: "otp-code"; phone: string; retryAfter: number };

function retryAfter(error: unknown): number | null {
  if (error instanceof ApiError && error.status === 429) {
    const d = error.details as { retry_after?: number } | undefined;
    return d?.retry_after ?? 60;
  }
  return null;
}

export function LoginFlow() {
  const router = useRouter();
  const params = useSearchParams();
  const next = safeNext(params.get("next"));
  const [mode, setMode] = useState<Mode>("password");
  const [step, setStep] = useState<Step>({ kind: "credentials" });
  const [identifier, setIdentifier] = useState("");
  const [password, setPassword] = useState("");
  const [phone, setPhone] = useState("");
  const [code, setCode] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [cooldown, setCooldown] = useState(0);

  useEffect(() => {
    if (cooldown <= 0) return;
    const t = setTimeout(() => setCooldown((c) => c - 1), 1000);
    return () => clearTimeout(t);
  }, [cooldown]);

  function finish(result: AuthResult) {
    if (result.status === "mfa_required" && result.mfa_token) {
      setCode("");
      setStep({ kind: "mfa", token: result.mfa_token });
      return;
    }
    if (result.status === "mfa_enrollment_required" && result.mfa_token) {
      setCode("");
      setStep({ kind: "enroll", token: result.mfa_token, enrollment: null, qr: null });
      return;
    }
    router.replace(result.session?.context ? next : `/select-workspace?next=${encodeURIComponent(next)}`);
  }

  async function run(action: () => Promise<void>) {
    setBusy(true);
    setError(null);
    try {
      await action();
    } catch (e) {
      const wait = retryAfter(e);
      if (wait) setCooldown(wait);
      setError(errorMessage(e));
    } finally {
      setBusy(false);
    }
  }

  async function startEnrollment(token: string) {
    await run(async () => {
      const enrollment = await api.auth.mfaEnrollStart(token);
      const qr = await QRCode.toDataURL(enrollment.otpauth_uri, { margin: 1, width: 192 });
      setStep({ kind: "enroll", token, enrollment, qr });
    });
  }

  const header = (
    <Segmented
      aria-label="How do you sign in?"
      value={mode}
      onValueChange={(m) => {
        setMode(m);
        setStep({ kind: "credentials" });
        setError(null);
      }}
      options={[
        { value: "password", label: "Staff & students" },
        { value: "otp", label: "Parents" },
      ]}
      className="mb-6 w-full"
    />
  );

  if (step.kind === "mfa") {
    return (
      <AuthLayout title="Two-step verification" description="Enter the 6-digit code from your authenticator app.">
        <form
          className="grid gap-5"
          onSubmit={(e) => {
            e.preventDefault();
            void run(async () => finish(await api.auth.mfaVerify(step.token, code)));
          }}
        >
          <CodeField label="Authenticator code" value={code} onChange={setCode} focusOnMount />
          {error ? <Callout tone="danger">{error}</Callout> : null}
          <Button type="submit" size="lg" loading={busy} disabled={code.length !== 6}>
            Verify and sign in
          </Button>
          <Button type="button" variant="link" onClick={() => setStep({ kind: "credentials" })}>
            Start over
          </Button>
        </form>
      </AuthLayout>
    );
  }

  if (step.kind === "enroll") {
    return (
      <AuthLayout
        title="Set up two-step verification"
        description="Administrators protect their accounts with an authenticator app (such as Google Authenticator or Microsoft Authenticator)."
      >
        {!step.enrollment ? (
          <div className="grid gap-4">
            <ol className="list-decimal space-y-1 pl-5 text-sm text-muted-foreground">
              <li>Install an authenticator app on your phone.</li>
              <li>Scan the code we show you, or type the setup key.</li>
              <li>Enter the 6-digit code the app displays.</li>
            </ol>
            {error ? <Callout tone="danger">{error}</Callout> : null}
            <Button size="lg" loading={busy} onClick={() => void startEnrollment(step.token)}>
              Show my setup code
            </Button>
          </div>
        ) : (
          <form
            className="grid gap-5"
            onSubmit={(e) => {
              e.preventDefault();
              void run(async () => finish(await api.auth.mfaEnrollConfirm(step.token, code)));
            }}
          >
            {step.qr ? (
              // eslint-disable-next-line @next/next/no-img-element -- generated data URL, no optimisation needed
              <img
                src={step.qr}
                width={192}
                height={192}
                alt="QR code to add SchoolOS to your authenticator app"
                className="mx-auto rounded-md bg-white p-2"
              />
            ) : null}
            <div className="rounded-md bg-surface-sunken p-3 text-center">
              <p className="text-xs text-muted-foreground">Setup key (if you can&apos;t scan)</p>
              <p className="mt-1 break-all font-mono text-sm font-semibold tracking-wider">
                {step.enrollment.secret.match(/.{1,4}/g)?.join(" ")}
              </p>
            </div>
            <CodeField label="Code from the app" value={code} onChange={setCode} focusOnMount />
            {error ? <Callout tone="danger">{error}</Callout> : null}
            <Button type="submit" size="lg" loading={busy} disabled={code.length !== 6}>
              Turn on and sign in
            </Button>
          </form>
        )}
      </AuthLayout>
    );
  }

  if (step.kind === "otp-code") {
    return (
      <AuthLayout
        title="Enter your code"
        description={<>If {step.phone} is registered with your school, we&apos;ve sent a 6-digit code. It expires in 5 minutes.</>}
      >
        <form
          className="grid gap-5"
          onSubmit={(e) => {
            e.preventDefault();
            void run(async () => finish(await api.auth.otpVerify(phone, code, "web")));
          }}
        >
          <CodeField label="One-time code" value={code} onChange={setCode} focusOnMount />
          {error ? <Callout tone="danger">{error}</Callout> : null}
          <Button type="submit" size="lg" loading={busy} disabled={code.length !== 6}>
            Sign in
          </Button>
          <div className="flex items-center justify-between text-sm">
            <Button type="button" variant="link" onClick={() => setStep({ kind: "credentials" })}>
              Change number
            </Button>
            <Button
              type="button"
              variant="link"
              disabled={cooldown > 0 || busy}
              onClick={() =>
                void run(async () => {
                  const r = await api.auth.otpRequest(phone);
                  setCooldown(r.retry_after);
                  setCode("");
                })
              }
            >
              {cooldown > 0 ? `Resend in ${cooldown}s` : "Resend code"}
            </Button>
          </div>
        </form>
      </AuthLayout>
    );
  }

  return (
    <AuthLayout
      title="Sign in to SchoolOS"
      footer={
        <>
          New school?{" "}
          <Link
            className="font-semibold text-primary hover:underline"
            href={process.env.NEXT_PUBLIC_MARKETING_URL ? `${process.env.NEXT_PUBLIC_MARKETING_URL}/register` : "/"}
          >
            Register your school
          </Link>
        </>
      }
    >
      {header}
      {mode === "password" ? (
        <form
          className="grid gap-5"
          onSubmit={(e) => {
            e.preventDefault();
            void run(async () => finish(await api.auth.login(identifier, password, "web")));
          }}
        >
          <Field label="Email or login ID" hint="Students use the login ID from their school." required>
            <Input value={identifier} onChange={(e) => setIdentifier(e.target.value)} autoComplete="username" maxLength={254} />
          </Field>
          <PasswordField value={password} onChange={setPassword} autoComplete="current-password" />
          {error ? <Callout tone="danger">{error}</Callout> : null}
          <Button type="submit" size="lg" loading={busy} disabled={!identifier || !password || cooldown > 0}>
            {cooldown > 0 ? `Try again in ${cooldown}s` : "Sign in"}
          </Button>
          <Link href="/forgot-password" className="text-center text-sm font-medium text-primary hover:underline">
            Forgot your password?
          </Link>
        </form>
      ) : (
        <form
          className="grid gap-5"
          onSubmit={(e) => {
            e.preventDefault();
            void run(async () => {
              const r = await api.auth.otpRequest(phone);
              setCooldown(r.retry_after);
              setCode("");
              setStep({ kind: "otp-code", phone, retryAfter: r.retry_after });
            });
          }}
        >
          <Field label="Mobile number" hint="The number your school has on record for you." required>
            <Input
              type="tel"
              inputMode="tel"
              autoComplete="tel-national"
              value={phone}
              onChange={(e) => setPhone(e.target.value)}
              maxLength={16}
              placeholder="98765 43210"
            />
          </Field>
          {error ? <Callout tone="danger">{error}</Callout> : null}
          <Button type="submit" size="lg" loading={busy} disabled={phone.replace(/\D/g, "").length < 10 || cooldown > 0}>
            {cooldown > 0 ? `Send again in ${cooldown}s` : "Send code"}
          </Button>
          <p className="text-center text-xs text-muted-foreground">
            You&apos;ll see your children only after your school confirms you as their guardian.
          </p>
        </form>
      )}
    </AuthLayout>
  );
}
