import { ApiError } from "@schoolos/api-client";
import type { AuthResult, SessionInfo } from "@schoolos/types";
import { createContext, useCallback, useContext, useEffect, useMemo, useState } from "react";
import { api } from "../api";
import { clearTokens, forceRefresh, loadTokens, onSignedOut, saveTokens } from "./tokens";

type AuthState = { status: "loading" } | { status: "signed_out" } | { status: "offline" } | { status: "signed_in"; session: SessionInfo };

interface AuthContextValue {
  state: AuthState;
  /** Store tokens from a completed sign-in and load the session. */
  completeSignIn: (result: AuthResult) => Promise<void>;
  setSession: (session: SessionInfo) => void;
  reload: () => Promise<void>;
  signOut: () => Promise<void>;
  can: (permission: string) => boolean;
}

const AuthContext = createContext<AuthContextValue | null>(null);

async function fetchSession(): Promise<SessionInfo | null> {
  try {
    return await api.auth.session();
  } catch (e) {
    if (e instanceof ApiError && e.status === 401 && (await forceRefresh())) return api.auth.session();
    throw e;
  }
}

export function AuthProvider({ children }: { children: React.ReactNode }) {
  const [state, setState] = useState<AuthState>({ status: "loading" });

  const reload = useCallback(async () => {
    if (!(await loadTokens())) {
      setState({ status: "signed_out" });
      return;
    }
    try {
      const session = await fetchSession();
      setState(session ? { status: "signed_in", session } : { status: "signed_out" });
    } catch (e) {
      if (e instanceof ApiError && (e.status === 401 || e.status === 403)) {
        await clearTokens();
        setState({ status: "signed_out" });
      } else {
        setState({ status: "offline" });
      }
    }
  }, []);

  useEffect(() => {
    void reload();
    return onSignedOut(() => setState({ status: "signed_out" }));
  }, [reload]);

  const value = useMemo<AuthContextValue>(() => {
    const permissions = new Set(state.status === "signed_in" ? state.session.permissions : []);
    return {
      state,
      reload,
      setSession: (session) => setState({ status: "signed_in", session }),
      completeSignIn: async (result) => {
        if (result.status !== "authenticated" || !result.tokens || !result.session) throw new Error("Sign-in is not complete.");
        await saveTokens(result.tokens);
        setState({ status: "signed_in", session: result.session });
      },
      signOut: async () => {
        try {
          await api.auth.logout();
        } catch {
          // Signing out locally must never fail; the server session expires on its own.
        }
        await clearTokens();
        setState({ status: "signed_out" });
      },
      can: (p) => permissions.has(p as never),
    };
  }, [state, reload]);

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useAuth(): AuthContextValue {
  const ctx = useContext(AuthContext);
  if (!ctx) throw new Error("useAuth must be used inside <AuthProvider>");
  return ctx;
}

/** Session for screens under the protected layout (which guarantees signed_in). */
export function useSession(): SessionInfo {
  const { state } = useAuth();
  if (state.status !== "signed_in") throw new Error("useSession used outside a signed-in screen");
  return state.session;
}
