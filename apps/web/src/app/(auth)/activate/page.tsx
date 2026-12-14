"use client";

import { api } from "@/lib/api";
import { TokenPasswordForm } from "./token-password-form";

export default function ActivatePage() {
  return (
    <TokenPasswordForm
      title="Activate your account"
      description="Choose a password. You'll set up two-step verification when you first sign in."
      submitLabel="Activate account"
      action={(token, password) => api.auth.activate(token, password)}
    />
  );
}
