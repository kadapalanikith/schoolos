"use client";

import { Spinner } from "@schoolos/ui";
import { WorkspaceShell } from "@/components/workspace/workspace-shell";
import { SessionProvider } from "@/lib/session";

export default function WorkspaceLayout({ children }: { children: React.ReactNode }) {
  return (
    <SessionProvider
      fallback={
        <div className="grid min-h-dvh place-items-center">
          <Spinner label="Loading your workspace" />
        </div>
      }
    >
      <WorkspaceShell>{children}</WorkspaceShell>
    </SessionProvider>
  );
}
