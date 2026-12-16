"use client";

import { useEffect, useState } from "react";
import { api } from "./api";

const EVENT = "schoolos:notices";

/** Tells the bell in the header that something was read. */
export const announceRead = () => window.dispatchEvent(new Event(EVENT));

/** Unread notices, refreshed every two minutes and whenever the tab comes back into view. */
export function useUnread(enabled: boolean, path: string): number {
  const [unread, setUnread] = useState(0);
  useEffect(() => {
    if (!enabled) return;
    let live = true;
    const load = () => {
      if (document.visibilityState !== "visible") return;
      // The bell is a convenience: if it can't load, the page says so where it matters.
      void api.notices
        .list({ limit: 1 })
        .then((n) => live && setUnread(n.unread))
        .catch(() => undefined);
    };
    load();
    const timer = setInterval(load, 120_000);
    window.addEventListener(EVENT, load);
    document.addEventListener("visibilitychange", load);
    return () => {
      live = false;
      clearInterval(timer);
      window.removeEventListener(EVENT, load);
      document.removeEventListener("visibilitychange", load);
    };
  }, [enabled, path]);
  return unread;
}
