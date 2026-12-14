import * as SecureStore from "expo-secure-store";

/**
 * Secure persistence for the mobile session. Tokens live only in the OS keystore
 * (Android Keystore / iOS Keychain, this device only) — never in AsyncStorage,
 * plain files or logs. See docs/SECURITY_REQUIREMENTS.md §Sessions.
 */
const KEY = "schoolos.session.v2";
const LEGACY_KEYS = ["schoolos.session.v1"];

export interface StoredSession {
  /** Short-lived (15 min) bearer token. */
  accessToken: string;
  accessExpiresAt: string;
  /** Rotating refresh token: single use; reusing an old one revokes the session server-side. */
  refreshToken: string;
}

export const sessionStore = {
  async read(): Promise<StoredSession | null> {
    for (const k of LEGACY_KEYS) await SecureStore.deleteItemAsync(k).catch(() => {});
    const raw = await SecureStore.getItemAsync(KEY);
    if (!raw) return null;
    try {
      const parsed = JSON.parse(raw) as Partial<StoredSession>;
      if (parsed.accessToken && parsed.refreshToken && parsed.accessExpiresAt) return parsed as StoredSession;
    } catch {
      // fall through: corrupt entry
    }
    await SecureStore.deleteItemAsync(KEY);
    return null;
  },
  async write(session: StoredSession): Promise<void> {
    await SecureStore.setItemAsync(KEY, JSON.stringify(session), {
      keychainAccessible: SecureStore.WHEN_UNLOCKED_THIS_DEVICE_ONLY,
    });
  },
  async clear(): Promise<void> {
    await SecureStore.deleteItemAsync(KEY);
  },
};
