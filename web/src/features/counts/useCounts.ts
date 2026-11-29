"use client";

import { usePathname } from "next/navigation";
import { useEffect, useState } from "react";

import type { NavCounts } from "@/components/layout/nav";
import { api } from "@/lib/api";
import { useSession } from "@/lib/useSession";

export type Counts = {
  today: number;
  jobs: number;
  follow_ups: number;
  prepare: number;
  studio: number;
  network: number;
};

/** What each menu item shows. Red (urgent) where something is due, as in the mocks. */
export function toNavCounts(found: Counts): NavCounts {
  return {
    today: { count: found.today, urgent: true },
    jobs: { count: found.jobs },
    followUps: { count: found.follow_ups, urgent: true },
    prepare: { count: found.prepare },
    studio: { count: found.studio },
    network: { count: found.network },
  };
}

/** Read again on each screen change. A failure just shows no numbers. */
export function useCounts(): NavCounts {
  const signedIn = useSession().status === "signedIn";
  const screen = usePathname();
  const [counts, setCounts] = useState<NavCounts>({});

  useEffect(() => {
    if (!signedIn) return;
    let current = true;
    api<Counts>("/api/counts")
      .then((found) => current && setCounts(toNavCounts(found)))
      .catch(() => undefined);
    return () => {
      current = false;
    };
  }, [signedIn, screen]);

  return signedIn ? counts : {};
}
