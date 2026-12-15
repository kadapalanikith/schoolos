/**
 * API origin. Set EXPO_PUBLIC_API_URL per environment (Android emulator: http://10.0.2.2:8000;
 * a phone on the LAN: http://<computer-ip>:8000). Production builds must use HTTPS.
 */
export const API_URL = (process.env.EXPO_PUBLIC_API_URL ?? "http://localhost:8000").replace(/\/+$/, "");

// Sign-in tokens and children's records travel over this connection.
if (!__DEV__ && !API_URL.startsWith("https://")) {
  throw new Error("This build has no HTTPS API address. Set EXPO_PUBLIC_API_URL to an https:// URL and rebuild.");
}
