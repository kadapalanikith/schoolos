import * as Linking from "expo-linking";

/** A payment page opens only over HTTPS; a local simulator is allowed in development builds. */
export function isCheckoutUrl(url: string, development: boolean): boolean {
  return /^https:\/\/[^/\s@]+(\/|$)/i.test(url) || (development && /^http:\/\/[^/\s@]+(\/|$)/i.test(url));
}

/**
 * Opens the provider's page in the phone's own browser: SchoolOS never sees card, bank or UPI
 * details. Coming back proves nothing, so the app asks the server what happened.
 */
export async function openCheckout(url: string): Promise<void> {
  if (!isCheckoutUrl(url, __DEV__)) throw new Error("The payment page has an unexpected address, so it wasn't opened.");
  try {
    await Linking.openURL(url);
  } catch {
    throw new Error("The payment page couldn't be opened. You can open it again from this screen.");
  }
}
