/**
 * API origin. Set EXPO_PUBLIC_API_URL per environment (Android emulator: http://10.0.2.2:8000;
 * a phone on the LAN: http://<computer-ip>:8000). Production builds must use HTTPS.
 */
export const API_URL = (process.env.EXPO_PUBLIC_API_URL ?? "http://localhost:8000").replace(/\/+$/, "");
