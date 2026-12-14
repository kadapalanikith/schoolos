"use client";

import { api } from "@/lib/api";
import { TokenPasswordForm } from "../activate/token-password-form";

export default function ResetPasswordPage() {
  return (
    <TokenPasswordForm
      title="Choose a new password"
      description="All your devices will be signed out."
      submitLabel="Save new password"
      action={(token, password) => api.auth.resetPassword(token, password)}
    />
  );
}
