import * as SecureStore from "expo-secure-store";

/**
 * Secure persistence for the auth session (P1). Tokens live in the OS keystore
 * (Android Keystore / iOS Keychain) — never in AsyncStorage or plain files.
 * The token format and refresh flow are defined in P1 (docs/SECURITY_REQUIREMENTS.md).
 */
const KEY = "schoolos.session.v1";

export interface StoredSession {
  refreshToken: string;
  /** Active membership (school + role) chosen by the user; validated by the server on every request. */
  activeMembershipId: string | null;
}

export const sessionStore = {
  async read(): Promise<StoredSession | null> {
    const raw = await SecureStore.getItemAsync(KEY);
    if (!raw) return null;
    try {
      return JSON.parse(raw) as StoredSession;
    } catch {
      await SecureStore.deleteItemAsync(KEY);
      return null;
    }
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
