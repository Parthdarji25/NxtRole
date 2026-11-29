"use client";

import { useEffect } from "react";

/** Installs the service worker, so that a lost connection shows NxtRole's offline page and
 * not the browser's error. Draws nothing. */
export function OfflineSupport() {
  useEffect(() => {
    if (!("serviceWorker" in navigator)) return;
    // Without it everything still works, only without the offline page.
    navigator.serviceWorker.register("/sw.js", { scope: "/" }).catch(() => undefined);
  }, []);
  return null;
}
