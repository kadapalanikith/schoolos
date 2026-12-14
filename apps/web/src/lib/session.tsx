"use client";

import { ApiError } from "@schoolos/api-client";
import type { SessionInfo } from "@schoolos/types";
import { usePathname, useRouter } from "next/navigation";
import { createContext, useCallback, useContext, useEffect, useMemo, useState } from "react";
import { api } from "./api";

interface SessionContextValue {
  session: SessionInfo;
  /** Re-read the session from the server (after context switches or permission changes). */
  refresh: () => Promise<void>;
  setSession: (s: SessionInfo) => void;
  can: (permission: string) => boolean;
  signOut: () => Promise<void>;
}

const SessionContext = createContext<SessionContextValue | null>(null);

export function useSession(): SessionContextValue {
  const value = useContext(SessionContext);
  if (!value) throw new Error("useSession must be used inside <SessionProvider>");
  return value;
}

type Gate = { state: "loading" } | { state: "ready"; session: SessionInfo } | { state: "error"; error: unknown };

/**
 * Client-side gate for the workspace. It only decides what to render; every API call
 * is authorised on the server, so hiding UI here is never a security boundary.
 */
export function SessionProvider({ children, fallback }: { children: React.ReactNode; fallback: React.ReactNode }) {
  const router = useRouter();
  const pathname = usePathname();
  const [gate, setGate] = useState<Gate>({ state: "loading" });

  const load = useCallback(async () => {
    try {
      const session = await api.auth.session();
      if (!session.context) {
        router.replace("/select-workspace");
        return;
      }
      setGate({ state: "ready", session });
    } catch (error) {
      if (error instanceof ApiError && error.status === 401) {
        router.replace(`/login?next=${encodeURIComponent(pathname)}`);
        return;
      }
      setGate({ state: "error", error });
    }
  }, [router, pathname]);

  useEffect(() => {
    void load();
    // Only on mount: navigation inside the workspace keeps the session.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const value = useMemo<SessionContextValue | null>(() => {
    if (gate.state !== "ready") return null;
    const granted = new Set<string>(gate.session.permissions);
    return {
      session: gate.session,
      refresh: load,
      setSession: (session) => setGate({ state: "ready", session }),
      can: (p) => granted.has(p),
      signOut: async () => {
        try {
          await api.auth.logout();
        } finally {
          router.replace("/login");
        }
      },
    };
  }, [gate, load, router]);

  if (gate.state === "error") {
    return (
      <div role="alert" className="mx-auto max-w-md p-8 text-center">
        <p className="font-semibold">We couldn&apos;t load your workspace.</p>
        <p className="mt-1 text-sm text-muted-foreground">
          {gate.error instanceof ApiError ? gate.error.message : "Check your connection and try again."}
        </p>
        <button type="button" className="mt-4 text-sm font-semibold text-primary underline" onClick={() => void load()}>
          Try again
        </button>
      </div>
    );
  }
  if (!value) return <>{fallback}</>;
  return <SessionContext.Provider value={value}>{children}</SessionContext.Provider>;
}
