"use client";

import { useSyncExternalStore } from "react";

/** The width from which a list and the chosen item sit side by side (Tailwind "lg"). */
const WIDE = "(min-width: 1024px)";

function subscribe(changed: () => void): () => void {
  const media = window.matchMedia(WIDE);
  media.addEventListener("change", changed);
  return () => media.removeEventListener("change", changed);
}

/** True on a desktop-sized window. Use it to avoid loading what a phone never shows. */
export function useWide(): boolean {
  return useSyncExternalStore(
    subscribe,
    () => window.matchMedia(WIDE).matches,
    () => false,
  );
}
