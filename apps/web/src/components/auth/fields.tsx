"use client";

import { Button, Field, Input } from "@schoolos/ui";
import { Eye, EyeOff } from "lucide-react";
import { useState } from "react";

export function PasswordField({
  label = "Password",
  value,
  onChange,
  autoComplete,
  error,
  hint,
}: {
  label?: string;
  value: string;
  onChange: (v: string) => void;
  autoComplete: "current-password" | "new-password";
  error?: string;
  hint?: string;
}) {
  const [shown, setShown] = useState(false);
  return (
    <div className="relative">
      <Field label={label} error={error} hint={hint} required>
        <Input
          type={shown ? "text" : "password"}
          value={value}
          onChange={(e) => onChange(e.target.value)}
          autoComplete={autoComplete}
          maxLength={128}
          className="pr-12"
        />
      </Field>
      <Button
        type="button"
        variant="ghost"
        size="icon"
        className="absolute right-0.5 top-[1.85rem] size-9"
        aria-label={shown ? "Hide password" : "Show password"}
        aria-pressed={shown}
        onClick={() => setShown((s) => !s)}
      >
        {shown ? <EyeOff aria-hidden /> : <Eye aria-hidden />}
      </Button>
    </div>
  );
}

/** Six-digit one-time code input (SMS OTP or authenticator app). */
export function CodeField({
  label,
  value,
  onChange,
  error,
  hint,
  focusOnMount,
}: {
  label: string;
  value: string;
  onChange: (v: string) => void;
  error?: string;
  hint?: string;
  focusOnMount?: boolean;
}) {
  return (
    <Field label={label} error={error} hint={hint} required>
      <Input
        inputMode="numeric"
        autoComplete="one-time-code"
        pattern="[0-9]{6}"
        maxLength={6}
        value={value}
        // eslint-disable-next-line jsx-a11y/no-autofocus -- single-purpose step; focus moves to the only input
        autoFocus={focusOnMount}
        onChange={(e) => onChange(e.target.value.replace(/\D/g, "").slice(0, 6))}
        className="font-mono text-lg tracking-[0.4em]"
      />
    </Field>
  );
}

export const PASSWORD_HINT = "At least 10 characters. A short phrase of a few words works well.";
